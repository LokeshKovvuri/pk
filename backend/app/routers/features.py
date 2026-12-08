import hashlib
import json
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import blocked_between, current_user, friend_ids
from ..models import (
    AccountabilityGroup,
    GroupMembership,
    Like,
    Message,
    Post,
    Promise,
    PromiseAttachment,
    PushSubscription,
    Report,
    StoryView,
    User,
    utcnow,
)
from ..schemas import (
    AdminReportOut,
    GroupDetailOut,
    GroupIn,
    GroupInviteIn,
    GroupMemberOut,
    GroupOut,
    PushSubscriptionIn,
    UserOut,
)

router = APIRouter(tags=["features"])
log = logging.getLogger(__name__)


def _admin(user: User) -> None:
    if user.email.lower() not in get_settings().admin_emails:
        raise HTTPException(403, "Administrator access required.")


def _group_membership(db: Session, user: User, group_id: int) -> GroupMembership:
    row = db.scalar(select(GroupMembership).where(
        GroupMembership.group_id == group_id,
        GroupMembership.user_id == user.id,
        GroupMembership.status == "accepted",
    ))
    if not row:
        raise HTTPException(404, "Accountability group not found.")
    return row


def _group_out(db: Session, group: AccountabilityGroup) -> GroupOut:
    count = db.scalar(select(func.count()).select_from(GroupMembership).where(
        GroupMembership.group_id == group.id, GroupMembership.status == "accepted"
    )) or 0
    return GroupOut(id=group.id, name=group.name, owner_id=group.owner_id,
                    member_count=count, created_at=group.created_at)


@router.get("/groups", response_model=list[GroupOut])
def list_groups(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = db.scalars(select(GroupMembership.group_id).where(
        GroupMembership.user_id == user.id, GroupMembership.status == "accepted"
    )).all()
    groups = db.scalars(select(AccountabilityGroup).where(AccountabilityGroup.id.in_(ids))).all() if ids else []
    return [_group_out(db, group) for group in groups]


@router.post("/groups", response_model=GroupOut, status_code=201)
def create_group(data: GroupIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    group = AccountabilityGroup(owner_id=user.id, name=data.name.strip())
    db.add(group)
    db.flush()
    db.add(GroupMembership(group_id=group.id, user_id=user.id, invited_by_id=user.id, status="accepted"))
    db.commit()
    return _group_out(db, group)


@router.get("/groups/invitations")
def group_invitations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(GroupMembership).where(
        GroupMembership.user_id == user.id, GroupMembership.status == "pending"
    ).order_by(GroupMembership.created_at.desc())).all()
    groups = {g.id: g for g in db.scalars(select(AccountabilityGroup).where(
        AccountabilityGroup.id.in_({r.group_id for r in rows})
    )).all()} if rows else {}
    inviters = {u.id: u for u in db.scalars(select(User).where(
        User.id.in_({r.invited_by_id for r in rows})
    )).all()} if rows else {}
    return [{"id": row.id, "group": _group_out(db, groups[row.group_id]),
             "invited_by": UserOut.model_validate(inviters[row.invited_by_id])} for row in rows]


@router.get("/groups/{group_id}", response_model=GroupDetailOut)
def get_group(group_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _group_membership(db, user, group_id)
    group = db.get(AccountabilityGroup, group_id)
    memberships = db.scalars(select(GroupMembership).where(
        GroupMembership.group_id == group_id, GroupMembership.status == "accepted"
    ).order_by(GroupMembership.created_at)).all()
    users = {u.id: u for u in db.scalars(select(User).where(
        User.id.in_({m.user_id for m in memberships})
    )).all()}
    return GroupDetailOut(**_group_out(db, group).model_dump(),
                          members=[GroupMemberOut(user=UserOut.model_validate(users[m.user_id]),
                                                  status=m.status, invited_by_id=m.invited_by_id)
                                   for m in memberships])


@router.post("/groups/{group_id}/members", status_code=201)
def invite_group_member(group_id: int, data: GroupInviteIn, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    group = db.get(AccountabilityGroup, group_id)
    if not group or group.owner_id != user.id:
        raise HTTPException(404, "Accountability group not found.")
    if data.user_id == user.id or data.user_id not in friend_ids(db, user.id) or blocked_between(db, user.id, data.user_id):
        raise HTTPException(404, "Only an unblocked friend can be invited.")
    existing = db.scalar(select(GroupMembership).where(
        GroupMembership.group_id == group_id, GroupMembership.user_id == data.user_id
    ))
    if existing:
        if existing.status == "accepted":
            raise HTTPException(409, "That friend is already a group member.")
        raise HTTPException(409, "That friend already has a pending invitation.")
    invite_count = db.scalar(select(func.count()).select_from(GroupMembership).where(
        GroupMembership.group_id == group_id
    )) or 0
    if invite_count >= 100:
        raise HTTPException(409, "Accountability groups are limited to 100 members and invitations.")
    db.add(GroupMembership(group_id=group_id, user_id=data.user_id, invited_by_id=user.id))
    db.commit()
    return {"ok": True}


@router.post("/groups/invitations/{membership_id}/accept", status_code=204)
def accept_group_invite(membership_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(GroupMembership, membership_id)
    if not row or row.user_id != user.id or row.status != "pending":
        raise HTTPException(404, "Invitation not found.")
    if blocked_between(db, user.id, row.invited_by_id):
        db.delete(row)
    else:
        row.status = "accepted"
    db.commit()


@router.post("/groups/invitations/{membership_id}/decline", status_code=204)
def decline_group_invite(membership_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(GroupMembership, membership_id)
    if not row or row.user_id != user.id or row.status != "pending":
        raise HTTPException(404, "Invitation not found.")
    db.delete(row)
    db.commit()


@router.delete("/groups/{group_id}/members/{member_id}", status_code=204)
def leave_group(group_id: int, member_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    group = db.get(AccountabilityGroup, group_id)
    if not group or member_id == group.owner_id or user.id not in (group.owner_id, member_id):
        raise HTTPException(404, "Group member not found.")
    row = db.scalar(select(GroupMembership).where(
        GroupMembership.group_id == group_id, GroupMembership.user_id == member_id
    ))
    if not row:
        raise HTTPException(404, "Group member not found.")
    db.delete(row)
    db.commit()


@router.delete("/groups/{group_id}", status_code=204)
def delete_group(group_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    group = db.get(AccountabilityGroup, group_id)
    if not group or group.owner_id != user.id:
        raise HTTPException(404, "Accountability group not found.")
    db.query(Promise).filter(Promise.group_id == group_id).update(
        {Promise.group_id: None}, synchronize_session=False
    )
    db.execute(delete(GroupMembership).where(GroupMembership.group_id == group_id))
    db.delete(group)
    db.commit()


@router.get("/push/config")
def push_config(user: User = Depends(current_user)):
    settings = get_settings()
    complete = settings.vapid_public_key and settings.vapid_private_key and settings.vapid_claim_email
    return {"public_key": settings.vapid_public_key if complete else ""}


@router.post("/push/subscriptions", status_code=201)
def add_push_subscription(data: PushSubscriptionIn, user: User = Depends(current_user),
                          db: Session = Depends(get_db)):
    digest = hashlib.sha256(data.endpoint.encode()).hexdigest()
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == digest))
    if row and row.user_id != user.id:
        raise HTTPException(409, "This notification subscription belongs to another account.")
    if row:
        row.endpoint, row.keys = data.endpoint, data.keys.model_dump_json()
    else:
        count = db.scalar(select(func.count()).select_from(PushSubscription).where(
            PushSubscription.user_id == user.id
        )) or 0
        if count >= 10:
            raise HTTPException(409, "A maximum of 10 notification devices can be registered.")
        db.add(PushSubscription(user_id=user.id, endpoint_hash=digest, endpoint=data.endpoint,
                                keys=data.keys.model_dump_json()))
    db.commit()
    return {"ok": True}


@router.delete("/push/subscriptions", status_code=204)
def remove_push_subscription(endpoint: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    digest = hashlib.sha256(endpoint.encode()).hexdigest()
    db.execute(delete(PushSubscription).where(
        PushSubscription.endpoint_hash == digest, PushSubscription.user_id == user.id
    ))
    db.commit()


def _deliver_due(db: Session, user: User) -> int:
    settings = get_settings()
    if not (settings.vapid_public_key and settings.vapid_private_key and settings.vapid_claim_email):
        raise HTTPException(503, "Push delivery is not configured. Set the VAPID public key, private key, and claim email.")
    subscriptions = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id)).all()
    if not subscriptions:
        return 0
    today, now = date.today(), utcnow()
    due = db.scalars(select(Promise).where(
        Promise.owner_id == user.id, Promise.status == "open",
        or_(Promise.remind_at <= now, Promise.due <= today),
        or_(Promise.last_reminded_on.is_(None), Promise.last_reminded_on < today),
    )).all()
    if not due:
        return 0
    try:
        from pywebpush import WebPushException, webpush
    except ImportError as exc:
        raise HTTPException(503, "The Web Push provider dependency is unavailable.") from exc
    payload = json.dumps({"title": "Promise Keeper", "body": "You have promises that need your attention.", "url": "/"})
    expired: set[int] = set()
    sent = 0
    for subscription in subscriptions:
        try:
            webpush(subscription_info={"endpoint": subscription.endpoint, "keys": json.loads(subscription.keys)},
                    data=payload, vapid_private_key=settings.vapid_private_key,
                    vapid_claims={"sub": settings.vapid_claim_email})
            sent += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                expired.add(subscription.id)
            else:
                raise HTTPException(502, "Push provider rejected a notification.") from exc
    for promise in due:
        promise.last_reminded_on = today
        if promise.remind_at and promise.remind_at <= now:
            promise.remind_at = None
    if expired:
        db.execute(delete(PushSubscription).where(PushSubscription.id.in_(expired)))
    db.commit()
    return sent


@router.post("/notifications/dispatch-due")
def dispatch_due_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == user.id)):
        raise HTTPException(409, "Enable push notifications on this device first.")
    return {"sent": _deliver_due(db, user)}


def dispatch_due_for_all_users() -> None:
    settings = get_settings()
    if not (settings.vapid_public_key and settings.vapid_private_key and settings.vapid_claim_email):
        return
    with SessionLocal() as db:
        user_ids = db.scalars(select(PushSubscription.user_id).distinct()).all()
    for user_id in user_ids:
        with SessionLocal() as db:
            user = db.get(User, user_id)
            if not user or user.is_suspended:
                continue
            try:
                _deliver_due(db, user)
            except HTTPException as exc:
                log.warning("Push dispatch failed for user %s: %s", user_id, exc.detail)


@router.get("/calls/config")
def calls_config(user: User = Depends(current_user)):
    settings = get_settings()
    servers = [{"urls": "stun:stun.l.google.com:19302"}]
    warning = ""
    if settings.turn_urls:
        if not settings.turn_username or not settings.turn_credential:
            warning = "TURN is configured without credentials. Calls will try STUN only; restrictive networks may require TURN credentials."
        else:
            servers.append({"urls": settings.turn_urls, "username": settings.turn_username,
                            "credential": settings.turn_credential})
    return {"ice_servers": servers, "warning": warning}


@router.get("/admin/reports", response_model=list[AdminReportOut])
def admin_reports(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _admin(user)
    return db.scalars(select(Report).where(Report.status == "open").order_by(Report.created_at).limit(500)).all()


@router.post("/admin/reports/{report_id}/resolve", status_code=204)
def resolve_report(report_id: int, action: Literal["dismiss", "remove"] = Body(embed=True),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    _admin(user)
    report = db.get(Report, report_id)
    if not report or report.status != "open":
        raise HTTPException(404, "Open report not found.")
    if action == "remove":
        if report.kind == "post":
            db.execute(delete(Like).where(Like.post_id == report.target_id))
            db.execute(delete(StoryView).where(StoryView.post_id == report.target_id))
            target = db.get(Post, report.target_id)
            if target:
                db.delete(target)
        elif report.kind == "message":
            target = db.get(Message, report.target_id)
            if target:
                db.delete(target)
        elif report.kind == "user":
            target = db.get(User, report.target_id)
            if target:
                target.is_suspended = True
    report.status, report.moderator_id, report.resolved_at = action, user.id, utcnow()
    db.commit()
