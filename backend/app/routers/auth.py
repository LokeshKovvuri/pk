import hashlib
import secrets
import smtplib
import time
from email.message import EmailMessage
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from datetime import timedelta

from ..config import get_settings
from ..models import Block, Follow, PasswordReset, User, utcnow
from ..schemas import (AuthOut, ChangePasswordIn, LoginIn, MeOut, MeUpdate, PasswordResetConfirmIn,
                       PasswordResetRequestIn, RecoveryKeyRotateIn, RegisterIn, ResetIn, UserOut)
from ..security import hash_secret, make_token, new_recovery_key, normalize_recovery_key, verify_secret
from ..uploads import MAX_AVATAR_BYTES, read_bounded_upload, validated_content_type
from ..ws import manager

router = APIRouter(tags=["auth"])
_fails: dict[str, list[float]] = {}


def _throttle(key: str) -> None:
    now = time.time()
    recent = [t for t in _fails.get(key, []) if now - t < 900]
    _fails[key] = recent
    if len(recent) >= 5:
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")


def _fail(key: str) -> None:
    _fails.setdefault(key, []).append(time.time())


@router.post("/auth/register", response_model=AuthOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "That email already has an account.")
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(409, "That username is taken.")
    key = new_recovery_key()
    user = User(email=email, username=data.username, name=data.name.strip(),
                password_hash=hash_secret(data.password), recovery_hash=hash_secret(normalize_recovery_key(key)))
    db.add(user)
    db.commit()
    return AuthOut(token=make_token(user.id), user=UserOut.model_validate(user), recovery_key=key)


@router.post("/auth/login", response_model=AuthOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    _throttle(email)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_secret(data.password, user.password_hash):
        _fail(email)
        raise HTTPException(401, "Wrong email or password.")
    if user.is_suspended:
        raise HTTPException(403, "This account is suspended.")
    return AuthOut(token=make_token(user.id, user.token_version), user=UserOut.model_validate(user))


@router.post("/auth/reset", response_model=AuthOut)
async def reset(data: ResetIn, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    _throttle(email)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_secret(normalize_recovery_key(data.recovery_key), user.recovery_hash):
        _fail(email)
        raise HTTPException(400, "Email or recovery key is not correct.")
    key = new_recovery_key()  # rotate so a used key cannot be replayed
    user.password_hash = hash_secret(data.new_password)
    user.recovery_hash = hash_secret(normalize_recovery_key(key))
    user.token_version += 1
    db.commit()
    await manager.revoke(user.id)
    return AuthOut(token=make_token(user.id, user.token_version), user=UserOut.model_validate(user), recovery_key=key)


@router.post("/auth/password-reset/request", status_code=202)
def request_password_reset(data: PasswordResetRequestIn, db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.smtp_host or not settings.smtp_from or not settings.frontend_url:
        raise HTTPException(503, "Email password reset is not configured. Configure SMTP_HOST, SMTP_FROM, and FRONTEND_URL.")
    if bool(settings.smtp_user) != bool(settings.smtp_password):
        raise HTTPException(503, "Email password reset SMTP credentials are incomplete.")
    email = data.email.strip().lower()
    throttle_key = "password-reset:" + email
    _throttle(throttle_key)
    _fail(throttle_key)
    user = db.scalar(select(User).where(User.email == email))
    if user:
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        db.query(PasswordReset).filter(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)).update(
            {PasswordReset.used_at: utcnow()}, synchronize_session=False
        )
        db.add(PasswordReset(user_id=user.id, token_hash=digest,
                             expires_at=utcnow() + timedelta(minutes=settings.reset_token_minutes)))
        db.commit()
        link = f"{settings.frontend_url}/#reset={quote(token)}"
        message = EmailMessage()
        message["Subject"] = "Reset your Promise Keeper password"
        message["From"] = settings.smtp_from
        message["To"] = user.email
        message.set_content(f"Use this link within {settings.reset_token_minutes} minutes to reset your password:\n\n{link}\n\nIf you did not request this, ignore this email.")
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    return {"message": "If that email has an account, password reset instructions have been sent."}


@router.post("/auth/password-reset/confirm", status_code=204)
async def confirm_password_reset(data: PasswordResetConfirmIn, db: Session = Depends(get_db)):
    digest = hashlib.sha256(data.token.encode()).hexdigest()
    reset_row = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == digest))
    now = utcnow()
    if not reset_row or reset_row.used_at or reset_row.expires_at <= now:
        raise HTTPException(400, "Reset link is invalid or expired.")
    user = db.get(User, reset_row.user_id)
    if not user:
        raise HTTPException(400, "Reset link is invalid or expired.")
    user.password_hash = hash_secret(data.new_password)
    user.token_version += 1
    reset_row.used_at = now
    db.query(PasswordReset).filter(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)).update(
        {PasswordReset.used_at: now}, synchronize_session=False
    )
    db.commit()
    await manager.revoke(user.id)

def _me(db: Session, user: User) -> MeOut:
    n = db.scalar(select(func.count()).select_from(Block).where(Block.blocker_id == user.id)) or 0
    follower_count = db.scalar(select(func.count()).select_from(Follow).where(Follow.followed_id == user.id)) or 0
    following_count = db.scalar(select(func.count()).select_from(Follow).where(Follow.follower_id == user.id)) or 0
    return MeOut(id=user.id, username=user.username, name=user.name, status=user.status, bio=user.bio,
                 avatar_content_type=user.avatar_content_type, email=user.email,
                 blocked_count=n, status_until=user.status_until, streak_goal=user.streak_goal,
                 follower_count=follower_count, following_count=following_count,
                 is_admin=user.email.lower() in get_settings().admin_emails)


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _me(db, user)


@router.patch("/me", response_model=MeOut)
def update_me(data: MeUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if data.name is not None:
        user.name = data.name.strip()
    if data.status is not None:
        user.status = data.status.strip()
        hours = data.status_hours or 0
        user.status_until = utcnow() + timedelta(hours=hours) if (user.status and hours) else None
    if data.bio is not None:
        user.bio = data.bio.strip()
    if data.streak_goal is not None:
        user.streak_goal = data.streak_goal
    db.commit()
    return _me(db, user)


@router.put("/me/avatar", response_model=MeOut)
async def upload_avatar(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = await read_bounded_upload(request, MAX_AVATAR_BYTES)
    content_type = validated_content_type(data, request.headers.get("content-type", ""))
    if not content_type.startswith("image/"):
        raise HTTPException(415, "Profile pictures must be JPEG, PNG, GIF, or WebP images.")
    user.avatar_data = data
    user.avatar_content_type = content_type
    db.commit()
    return _me(db, user)


@router.delete("/me/avatar", status_code=204)
def delete_avatar(user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.avatar_data = None
    user.avatar_content_type = None
    db.commit()


@router.post("/auth/password/change", response_model=AuthOut)
async def change_password(data: ChangePasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle_key = f"password-change:{user.id}"
    _throttle(throttle_key)
    if not verify_secret(data.current_password, user.password_hash):
        _fail(throttle_key)
        raise HTTPException(400, "Current password is incorrect.")
    if verify_secret(data.new_password, user.password_hash):
        raise HTTPException(400, "Choose a new password different from your current one.")
    _fails.pop(throttle_key, None)
    user.password_hash = hash_secret(data.new_password)
    user.token_version += 1
    db.commit()
    await manager.revoke(user.id)
    return AuthOut(token=make_token(user.id, user.token_version), user=UserOut.model_validate(user))


@router.post("/auth/recovery-key/rotate", response_model=AuthOut)
async def rotate_recovery_key(data: RecoveryKeyRotateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle_key = f"recovery-key-rotate:{user.id}"
    _throttle(throttle_key)
    if not verify_secret(data.current_password, user.password_hash):
        _fail(throttle_key)
        raise HTTPException(400, "Current password is incorrect.")
    _fails.pop(throttle_key, None)
    key = new_recovery_key()
    user.recovery_hash = hash_secret(normalize_recovery_key(key))
    user.token_version += 1
    db.commit()
    await manager.revoke(user.id)
    return AuthOut(token=make_token(user.id, user.token_version), user=UserOut.model_validate(user), recovery_key=key)
