import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.admin_auth import AdminAuth
from app.config import settings
from app.crypto import SecretsKeyError, decrypt
from app.db import SessionLocal
from app.limits import ChatLimits
from app.middleware import BodySizeLimit, SecurityHeaders
from app.models import AISettings
from app.rag.ingest import ingest_unfinished
from app.routers import ai_settings, chat, documents, unanswered

SMALL_BODY_BYTES = 32 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    # A stored key that cannot be decrypted would fail on the first visitor. Refuse to start instead.
    async with SessionLocal() as session:
        row = await session.get(AISettings, 1)
    if row is not None:
        try:
            decrypt(row.api_key_encrypted)
        except SecretsKeyError as exc:
            raise RuntimeError(f"A provider key is stored but cannot be read. {exc}") from exc
    # Documents a restart interrupted are read again in the background.
    task = asyncio.create_task(ingest_unfinished())
    yield
    task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(
        title="SiteBot", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan
    )
    app.state.limits = ChatLimits(settings.CHAT_MAX_PER_MINUTE, settings.CHAT_MAX_PER_DAY)

    app.add_middleware(BodySizeLimit, max_bytes=SMALL_BODY_BYTES, upload_max_bytes=settings.MAX_UPLOAD_REQUEST_BYTES)
    app.add_middleware(AdminAuth, admin_key=settings.ADMIN_API_KEY, trusted_proxies=settings.TRUSTED_PROXY_COUNT)
    # Keys travel in headers, never in cookies, so credentials stay off.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )
    app.add_middleware(SecurityHeaders)  # added last = outermost, so refusals carry the headers too

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(SecretsKeyError)
    async def secrets_key_error(request: Request, exc: SecretsKeyError) -> JSONResponse:
        # Only the admin is told what is wrong with the server's configuration.
        admin = request.url.path.startswith("/api/admin")
        detail = str(exc) if admin else "The assistant has not been set up correctly."
        return JSONResponse(status_code=503, content={"detail": detail})

    app.include_router(ai_settings.router)
    app.include_router(documents.router)
    app.include_router(unanswered.router)
    app.include_router(chat.router)
    return app


app = create_app()
