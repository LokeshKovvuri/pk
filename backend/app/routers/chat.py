import json
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..deps import blocked_between, current_user, membership
from ..models import ChatAttachment, Friendship, Message, User
from ..schemas import ChatAttachmentOut, LocationIn, MessageIn, MessageOut
from ..security import decode_token, decode_token_version
from ..uploads import MAX_CHAT_UPLOAD_BYTES, read_bounded_upload, safe_filename, validated_content_type
from ..ws import manager

router = APIRouter(tags=["chat"])
_calls: dict[int, tuple[int, int, str, float, bool]] = {}


def _reject_json_constant(_: str) -> None:
    raise ValueError("Non-finite numbers are not valid location coordinates.")


def _message_payload(db: Session, message: Message) -> dict:
    payload = MessageOut.model_validate(message).model_dump(mode="json")
    if message.kind == "attachment":
        attachment = db.scalar(select(ChatAttachment).where(ChatAttachment.message_id == message.id))
        if attachment:
            payload["attachment"] = ChatAttachmentOut(
                id=attachment.id,
                filename=attachment.filename,
                content_type=attachment.content_type,
                size=len(attachment.data),
                created_at=attachment.created_at,
            ).model_dump(mode="json")
    return payload


@router.get("/chats/{fid}/messages", response_model=list[MessageOut])
def messages(fid: int, after: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db)):
    friendship = membership(db, user, fid)
    peer_id = friendship.user_b_id if friendship.user_a_id == user.id else friendship.user_a_id
    if blocked_between(db, user.id, peer_id):
        raise HTTPException(404, "Conversation not found.")
    rows = db.scalars(select(Message).where(Message.friendship_id == fid, Message.id > after)
                      .order_by(Message.id.desc()).limit(200)).all()
    return [_message_payload(db, row) for row in reversed(rows)]


@router.post("/chats/{fid}/messages", response_model=MessageOut, status_code=201)
async def send(fid: int, data: MessageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = membership(db, user, fid)
    peer_id = f.user_b_id if f.user_a_id == user.id else f.user_a_id
    if blocked_between(db, user.id, peer_id):
        raise HTTPException(404, "Conversation not found.")
    m = Message(friendship_id=fid, sender_id=user.id, text=data.text.strip(), kind="text")
    db.add(m)
    db.commit()
    out = _message_payload(db, m)
    await manager.send([f.user_a_id, f.user_b_id], {"type": "message", "message": out})
    return out


@router.post("/chats/{fid}/location", response_model=MessageOut, status_code=201)
async def share_location(fid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    friendship = membership(db, user, fid)
    peer_id = friendship.user_b_id if friendship.user_a_id == user.id else friendship.user_a_id
    if blocked_between(db, user.id, peer_id):
        raise HTTPException(404, "Conversation not found.")
    try:
        body = json.loads(await request.body(), parse_constant=_reject_json_constant)
    except ValueError as exc:
        raise HTTPException(422, "Invalid location coordinates.") from exc
    try:
        data = LocationIn.model_validate(body)
    except ValidationError as exc:
        details = [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors(include_input=False)
        ]
        raise HTTPException(422, detail=details) from exc
    message = Message(
        friendship_id=fid,
        sender_id=user.id,
        text="Shared a one-time location",
        kind="location",
        latitude=data.latitude,
        longitude=data.longitude,
    )
    db.add(message)
    db.commit()
    payload = _message_payload(db, message)
    await manager.send([friendship.user_a_id, friendship.user_b_id], {"type": "message", "message": payload})
    return payload


@router.post("/chats/{fid}/attachments", response_model=MessageOut, status_code=201)
async def upload_chat_attachment(
    fid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    friendship = membership(db, user, fid)
    peer_id = friendship.user_b_id if friendship.user_a_id == user.id else friendship.user_a_id
    if blocked_between(db, user.id, peer_id):
        raise HTTPException(404, "Conversation not found.")
    data = await read_bounded_upload(request, MAX_CHAT_UPLOAD_BYTES)
    content_type = validated_content_type(data, request.headers.get("content-type", ""))
    filename = safe_filename(request.headers.get("x-file-name"), "shared-file")
    message = Message(friendship_id=fid, sender_id=user.id, text=filename, kind="attachment")
    db.add(message)
    db.flush()
    attachment = ChatAttachment(
        friendship_id=fid, message_id=message.id, filename=filename, content_type=content_type, data=data
    )
    db.add(attachment)
    db.commit()
    payload = _message_payload(db, message)
    await manager.send([friendship.user_a_id, friendship.user_b_id], {"type": "message", "message": payload})
    return payload


@router.get("/chats/{fid}/attachments/{aid}")
def get_chat_attachment(
    fid: int, aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    friendship = membership(db, user, fid)
    peer_id = friendship.user_b_id if friendship.user_a_id == user.id else friendship.user_a_id
    if blocked_between(db, user.id, peer_id):
        raise HTTPException(404, "Attachment not found.")
    attachment = db.get(ChatAttachment, aid)
    if not attachment or attachment.friendship_id != fid:
        raise HTTPException(404, "Attachment not found.")
    disposition = "inline" if attachment.content_type.startswith("image/") else "attachment"
    return Response(
        content=attachment.data,
        media_type=attachment.content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(attachment.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def ws_endpoint(ws: WebSocket, token: str = ""):
    uid = decode_token(token)
    token_version = decode_token_version(token)
    if uid is None or token_version is None:
        await ws.close(code=4401)
        return
    with SessionLocal() as db:
        user = db.get(User, uid)
        if not user or user.is_suspended or user.token_version != token_version:
            await ws.close(code=4401)
            return
    await manager.connect(uid, ws)
    window_start, received = time.monotonic(), 0
    try:
        while True:
            raw = await ws.receive_text()
            now = time.monotonic()
            if now - window_start >= 60:
                window_start, received = now, 0
            received += 1
            if received > 90 or len(raw) > 100_000:
                await ws.close(code=1008)
                return
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict) or event.get("type") not in {
                "call_invite", "call_accept", "call_decline", "call_signal", "call_end"
            }:
                continue
            friendship_id = event.get("friendship_id")
            if not isinstance(friendship_id, int):
                continue
            with SessionLocal() as db:
                friendship = db.get(Friendship, friendship_id)
                if not friendship or uid not in (friendship.user_a_id, friendship.user_b_id):
                    continue
                peer_id = friendship.user_b_id if friendship.user_a_id == uid else friendship.user_a_id
                if blocked_between(db, uid, peer_id):
                    continue
                peer = db.get(User, peer_id)
                if not peer or peer.is_suspended:
                    continue
                if event["type"] == "call_invite" and event.get("mode") not in {"audio", "video"}:
                    continue
                if event["type"] in {"call_accept", "call_decline", "call_end"} and event.get("mode") not in {None, "audio", "video"}:
                    continue
                if event["type"] == "call_signal":
                    signal = event.get("signal")
                    if not isinstance(signal, dict) or signal.get("type") not in {"offer", "answer", "candidate"}:
                        continue
                call = _calls.get(friendship_id)
                if call and call[3] <= now:
                    _calls.pop(friendship_id, None)
                    call = None
                if (event["type"] in {"call_accept", "call_decline", "call_end"} and call
                        and event.get("mode") not in {None, call[2]}):
                    continue
                if event["type"] == "call_invite":
                    if call:
                        await ws.send_json({
                            "type": "call_error", "friendship_id": friendship_id,
                            "message": "A call with this friend is already in progress.",
                        })
                        continue
                    if not manager.conns.get(peer_id):
                        await ws.send_json({
                            "type": "call_error", "friendship_id": friendship_id,
                            "message": "Your friend is offline. They need to be connected to receive a call.",
                        })
                        continue
                    call = (uid, peer_id, event["mode"], now + 120, False)
                    _calls[friendship_id] = call
                elif event["type"] == "call_accept":
                    if not call or call[0] != peer_id or call[1] != uid or call[4]:
                        continue
                    call = (call[0], call[1], call[2], now + 3600, True)
                    _calls[friendship_id] = call
                elif event["type"] == "call_decline":
                    if not call or call[0] != peer_id or call[1] != uid or call[4]:
                        continue
                    _calls.pop(friendship_id, None)
                elif event["type"] == "call_end":
                    if not call or uid not in call[:2]:
                        continue
                    _calls.pop(friendship_id, None)
                elif event["type"] == "call_signal":
                    if not call or not call[4]:
                        continue
                    if signal["type"] == "offer" and uid != call[0]:
                        continue
                    if signal["type"] == "answer" and uid != call[1]:
                        continue
                await manager.send([peer_id], {
                    "type": event["type"],
                    "friendship_id": friendship_id,
                    "from_id": uid,
                    **({"mode": call[2]} if event["type"] in {"call_invite", "call_accept", "call_decline", "call_end"} and call else {}),
                    **({"signal": event["signal"]} if event["type"] == "call_signal" else {}),
                })
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(uid, ws)
        for friendship_id, call in list(_calls.items()):
            if uid in call[:2]:
                _calls.pop(friendship_id, None)
                peer_id = call[1] if call[0] == uid else call[0]
                await manager.send([peer_id], {"type": "call_end", "friendship_id": friendship_id,
                                               "from_id": uid, "mode": call[2]})
