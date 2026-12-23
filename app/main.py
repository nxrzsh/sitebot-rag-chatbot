from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.middleware import BodySizeLimit, SecurityHeaders

SMALL_BODY_BYTES = 32 * 1024


def create_app() -> FastAPI:
    app = FastAPI(title="SiteBot", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")

    app.add_middleware(BodySizeLimit, max_bytes=SMALL_BODY_BYTES, upload_max_bytes=settings.MAX_UPLOAD_REQUEST_BYTES)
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

    return app


app = create_app()
