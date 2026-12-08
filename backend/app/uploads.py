from urllib.parse import unquote

from fastapi import HTTPException, Request

MAX_CHAT_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_AVATAR_BYTES = 5 * 1024 * 1024
SUPPORTED_CONTENT_TYPES = {
    "image/jpeg", "image/png", "image/gif", "image/webp",
    "application/pdf", "text/plain",
}


async def read_bounded_upload(request: Request, limit: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > limit:
                raise HTTPException(413, f"Files must be no larger than {limit // (1024 * 1024)} MB.")
        except ValueError as exc:
            raise HTTPException(400, "Invalid content length.") from exc

    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > limit:
            raise HTTPException(413, f"Files must be no larger than {limit // (1024 * 1024)} MB.")
        chunks.extend(chunk)
    if not chunks:
        raise HTTPException(400, "The file is empty.")
    return bytes(chunks)


def validated_content_type(data: bytes, claimed: str) -> str:
    content_type = claimed.split(";", 1)[0].strip().lower()
    if content_type not in SUPPORTED_CONTENT_TYPES:
        raise HTTPException(415, "Use a JPEG, PNG, GIF, WebP, PDF, or plain-text file.")

    if data.startswith(b"\xff\xd8\xff"):
        detected = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        detected = "image/gif"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        detected = "image/webp"
    elif data.startswith(b"%PDF-"):
        detected = "application/pdf"
    else:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(415, "The file contents do not match a supported type.")
        if b"\x00" in data:
            raise HTTPException(415, "The file contents do not match a supported type.")
        detected = "text/plain"

    if detected != content_type:
        raise HTTPException(415, "The file contents do not match the selected file type.")
    return detected


def safe_filename(header: str | None, fallback: str) -> str:
    raw_name = unquote(header or fallback).replace("\\", "/").split("/")[-1].strip()
    filename = "".join(c for c in raw_name if c.isalnum() or c in " ._-")[:180].strip(" .")
    return filename or fallback
