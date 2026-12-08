import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from .config import get_settings


def _derive(secret: str, salt: bytes, iterations: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, iterations).hex()


def hash_secret(secret: str) -> str:
    iterations = get_settings().pbkdf2_iterations
    salt = os.urandom(16)
    return f"pbkdf2${iterations}${salt.hex()}${_derive(secret, salt, iterations)}"


def verify_secret(secret: str, stored: str) -> bool:
    try:
        _, iterations, salt, digest = stored.split("$")
        return hmac.compare_digest(_derive(secret, bytes.fromhex(salt), int(iterations)), digest)
    except (ValueError, TypeError):
        return False


def make_token(user_id: int, token_version: int = 0) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(hours=s.token_hours)
    return jwt.encode({"sub": str(user_id), "ver": token_version, "exp": exp}, s.secret_key, algorithm="HS256")


def _decode_payload(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def decode_token(token: str) -> int | None:
    payload = _decode_payload(token)
    if not payload:
        return None
    try:
        return int(payload["sub"])
    except (KeyError, ValueError):
        return None


def decode_token_version(token: str) -> int | None:
    payload = _decode_payload(token)
    if not payload:
        return None
    version = payload.get("ver", 0)
    return version if isinstance(version, int) and version >= 0 else None


def new_recovery_key() -> str:
    raw = secrets.token_hex(8).upper()
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def normalize_recovery_key(key: str) -> str:
    return key.replace("-", "").replace(" ", "").upper()
