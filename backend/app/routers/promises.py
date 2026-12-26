import csv
import io
from datetime import date
from urllib.parse import quote, unquote
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import GroupMembership, Promise, PromiseAttachment, User, utcnow
from ..schemas import AttachmentOut, CloseIn, PromiseIn, PromiseOut, PromiseUpdate
from ..stats import compute, next_due

router = APIRouter(tags=["promises"])


def _own(db: Session, user: User, pid: int) -> Promise:
    p = db.get(Promise, pid)
    if not p or p.owner_id != user.id:
        raise HTTPException(404, "Promise not found")
    return p


def _group_ids(db: Session, user: User) -> set[int]:
    return set(db.scalars(select(GroupMembership.group_id).where(
        GroupMembership.user_id == user.id, GroupMembership.status == "accepted"
    )).all())


def _clean_ics(value: str) -> str:
    # RFC 5545 TEXT: literal line breaks must never create calendar properties.
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(c if c in "\t\n" or (ord(c) >= 32 and ord(c) != 127) else "\ufffd" for c in value)
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _fold_ics(line: str) -> str:
    """Fold content lines at 75 UTF-8 octets, without splitting code points."""
    parts: list[str] = []
    fragment = ""
    size = 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        if size + char_size > 75:
            parts.append(fragment)
            fragment, size = " ", 1
        fragment += char
        size += char_size
    parts.append(fragment)
    return "\r\n".join(parts)


@router.get("/promises/export.csv")
def export_csv(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Promise).where(Promise.owner_id == user.id).order_by(Promise.created_at)).all()
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["id", "direction", "text", "person", "note", "due", "status", "priority", "category", "remind_at", "created_at", "closed_at"])
    for p in rows:
        writer.writerow([p.id, p.direction, p.text, p.person, p.note, p.due or "", p.status, p.priority,
                         p.category, p.remind_at.isoformat() if p.remind_at else "",
                         p.created_at.isoformat(), p.closed_at.isoformat() if p.closed_at else ""])
    return Response(stream.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="promise-keeper.csv"'})


@router.get("/promises/export.ics")
def export_calendar(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Promise).where(Promise.owner_id == user.id, Promise.status == "open",
                                            Promise.due.is_not(None)).order_by(Promise.due)).all()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Promise Keeper//Calendar//EN", "CALSCALE:GREGORIAN"]
    for p in rows:
        lines.extend(["BEGIN:VEVENT", f"UID:promise-{p.id}@promise-keeper", f"DTSTAMP:{utcnow():%Y%m%dT%H%M%SZ}",
                      f"DTSTART;VALUE=DATE:{p.due:%Y%m%d}", f"SUMMARY:{_clean_ics(p.text)}",
                      f"DESCRIPTION:{_clean_ics('With ' + p.person + (': ' + p.note if p.note else ''))}", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return Response("\r\n".join(_fold_ics(line) for line in lines) + "\r\n", media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="promise-keeper.ics"',
                             "Cache-Control": "private, no-store"})


@router.get("/promises", response_model=list[PromiseOut])
def list_promises(status: Literal["open", "closed"] = "open", q: str = Query("", max_length=60),
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    groups = _group_ids(db, user)
    stmt = select(Promise).where(or_(Promise.owner_id == user.id, Promise.group_id.in_(groups))) if groups else select(Promise).where(Promise.owner_id == user.id)
    stmt = stmt.where(Promise.status == "open") if status == "open" else stmt.where(Promise.status != "open")
    rows = db.scalars(stmt).all()
    if q.strip():
        needle = q.strip().lower()
        rows = [p for p in rows if needle in f"{p.text} {p.person} {p.note} {p.category} {p.priority}".lower()]
    if status == "open":
        priority = {"high": 0, "normal": 1, "low": 2}
        rows.sort(key=lambda p: (p.due is None, p.due or date.max, priority.get(p.priority, 1), p.id))
    else:
        rows.sort(key=lambda p: p.closed_at or p.created_at, reverse=True)
        rows = rows[:200]
    return rows


@router.post("/promises", response_model=PromiseOut, status_code=201)
def create_promise(data: PromiseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if data.group_id is not None and not db.scalar(select(GroupMembership.id).where(
        GroupMembership.group_id == data.group_id, GroupMembership.user_id == user.id, GroupMembership.status == "accepted"
    )):
        raise HTTPException(404, "Accountability group not found")
    p = Promise(owner_id=user.id, **data.model_dump())
    p.text, p.person, p.note = p.text.strip(), p.person.strip(), p.note.strip()
    db.add(p)
    db.commit()
    return p


@router.patch("/promises/{pid}", response_model=PromiseOut)
def update_promise(pid: int, data: PromiseUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, user, pid)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("group_id") is not None and not db.scalar(select(GroupMembership.id).where(
        GroupMembership.group_id == changes["group_id"], GroupMembership.user_id == user.id, GroupMembership.status == "accepted"
    )):
        raise HTTPException(404, "Accountability group not found")
    for k, v in changes.items():
        setattr(p, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    return p


@router.post("/promises/{pid}/close", response_model=PromiseOut)
def close_promise(pid: int, data: CloseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, user, pid)
    if p.status != "open":
        raise HTTPException(409, "Already closed")
    p.status, p.closed_at = data.status, utcnow()
    p.late = bool(p.due and p.due < date.today())
    if p.repeat and p.due:  # recurring promises create their next occurrence
        d = next_due(p.due, p.repeat)
        for _ in range(400):
            if d >= date.today():
                break
            d = next_due(d, p.repeat)
        db.add(Promise(owner_id=user.id, direction=p.direction, text=p.text, person=p.person,
                       note=p.note, due=d, repeat=p.repeat, category=p.category,
                       priority=p.priority, group_id=p.group_id))
    db.commit()
    return p


@router.post("/promises/{pid}/reopen", response_model=PromiseOut)
def reopen_promise(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, user, pid)
    p.status, p.closed_at, p.late = "open", None, False
    db.commit()
    return p


@router.delete("/promises/{pid}", status_code=204)
def delete_promise(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    promise = _own(db, user, pid)
    db.execute(delete(PromiseAttachment).where(PromiseAttachment.promise_id == promise.id))
    db.delete(promise)
    db.commit()


@router.get("/promises/{pid}/attachments", response_model=list[AttachmentOut])
def list_attachments(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _own(db, user, pid)
    return db.scalars(select(PromiseAttachment).where(
        PromiseAttachment.promise_id == pid, PromiseAttachment.owner_id == user.id
    ).order_by(PromiseAttachment.created_at)).all()


@router.post("/promises/{pid}/attachments", response_model=AttachmentOut, status_code=201)
async def upload_attachment(pid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, user, pid)
    if p.status == "open":
        raise HTTPException(409, "Completion proof can only be attached to a completed promise.")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    allowed = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
    if content_type not in allowed:
        raise HTTPException(415, "Use a JPEG, PNG, WebP, or PDF proof file.")
    raw_name = unquote(request.headers.get("x-file-name", "proof"))
    filename = raw_name.replace("\\", "/").split("/")[-1].strip()
    filename = "".join(c for c in filename if c.isalnum() or c in " ._-")[:180].strip(" .") or "proof"
    limit = 5 * 1024 * 1024
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > limit:
                raise HTTPException(413, "Proof files must be between 1 byte and 5 MB.")
        except ValueError as exc:
            raise HTTPException(400, "Invalid content length.") from exc
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > limit:
            raise HTTPException(413, "Proof files must be between 1 byte and 5 MB.")
        chunks.extend(chunk)
    data = bytes(chunks)
    if not data:
        raise HTTPException(413, "Proof files must be between 1 byte and 5 MB.")
    signatures = {
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
        "application/pdf": data.startswith(b"%PDF-"),
    }
    if not signatures[content_type]:
        raise HTTPException(415, "The file content does not match its declared type.")
    attachment = PromiseAttachment(promise_id=p.id, owner_id=user.id, filename=filename,
                                   content_type=content_type, data=data)
    db.add(attachment)
    db.commit()
    return attachment


@router.get("/promises/{pid}/attachments/{aid}")
def download_attachment(pid: int, aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _own(db, user, pid)
    attachment = db.scalar(select(PromiseAttachment).where(
        PromiseAttachment.id == aid, PromiseAttachment.promise_id == pid, PromiseAttachment.owner_id == user.id
    ))
    if not attachment:
        raise HTTPException(404, "Attachment not found")
    return Response(attachment.data, media_type=attachment.content_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(attachment.filename)}",
                             "X-Content-Type-Options": "nosniff"})


@router.get("/stats")
def stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    result = compute(db, user)
    result["streak_goal"] = user.streak_goal
    return result
