import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings

GOOD = {
    "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
    "ADMIN_API_KEY": "a" * 40,
    "SITE_KEY": "site-key-0123456789",
}


@pytest.mark.parametrize(
    "change",
    [
        {"ADMIN_API_KEY": "short"},
        {"ADMIN_API_KEY": "change_me"},
        {"SITE_KEY": "short"},
        {"SITE_KEY": "a" * 40},  # same as the admin key: the public key would open the admin API
        {"ALLOWED_ORIGINS": "*"},
    ],
)
def test_unsafe_settings_are_refused(change):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{**GOOD, **change})


def test_origins_are_split_and_trimmed():
    settings = Settings(_env_file=None, **{**GOOD, "ALLOWED_ORIGINS": " https://a.example/ , https://b.example "})
    assert settings.origins == ["https://a.example", "https://b.example"]


async def test_health_has_security_headers(client):
    response = await client.get("/api/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


async def test_large_body_is_refused_on_ordinary_routes(client):
    response = await client.post("/api/chat", content=b"x" * (64 * 1024))
    assert response.status_code == 413


async def test_chunked_body_is_counted():
    from app.middleware import BodySizeLimit

    async def app(scope, receive, send):
        while (await receive()).get("more_body"):
            pass

    async def body():
        for _ in range(3):
            yield b"x" * 50

    transport = httpx.ASGITransport(app=BodySizeLimit(app, max_bytes=100, upload_max_bytes=1000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        with pytest.raises(Exception, match="larger than"):
            await client.post("/x", content=body())
