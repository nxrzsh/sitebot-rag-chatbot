import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.admin_auth import AdminAuth
from app.config import settings
from app.middleware import BodySizeLimit, SecurityHeaders
from app.rag.ingest import ingest_unfinished
from app.routers import documents

SMALL_BODY_BYTES = 32 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Documents a restart interrupted are read again in the background.
    task = asyncio.create_task(ingest_unfinished())
    yield
    task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(
        title="SiteBot", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan
    )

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

    app.include_router(documents.router)
    return app


app = create_app()
