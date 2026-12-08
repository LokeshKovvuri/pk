import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .migrate import bootstrap
from .routers import auth, chat, features, friends, posts, promises, shared

settings = get_settings()
log = logging.getLogger(__name__)
if settings.env == "production" and settings.secret_key == "dev-insecure-change-me-dev-insecure-change-me":
    raise RuntimeError("Set SECRET_KEY before running in production.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_migrate:
        bootstrap()  # creates the Postgres database if missing, then applies pending migrations
    push_task = None
    if settings.vapid_public_key and settings.vapid_private_key and settings.vapid_claim_email:
        async def push_loop():
            while True:
                await asyncio.sleep(900)
                try:
                    await asyncio.to_thread(features.dispatch_due_for_all_users)
                except Exception:
                    log.exception("Scheduled push notification dispatch failed")
        push_task = asyncio.create_task(push_loop())
    try:
        yield
    finally:
        if push_task:
            push_task.cancel()
            with suppress(asyncio.CancelledError):
                await push_task


app = FastAPI(title="Promise Keeper API", lifespan=lifespan)
if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

api = APIRouter(prefix="/api")
for module in (auth, promises, friends, chat, posts, shared, features):
    api.include_router(module.router)


@api.get("/health")
def health():
    return {"ok": True}


app.include_router(api)
app.add_api_websocket_route("/ws", chat.ws_endpoint)

if settings.frontend_dir.is_dir():  # one deployable: the API also serves the built web app
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="web")
