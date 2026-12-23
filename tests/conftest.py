import os

import pytest

# The suite empties tables and rebuilds the schema, so it only ever touches a test database.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5434/sitebot_test"
)
_database_name = TEST_DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]
if not _database_name.endswith("_test"):
    pytest.exit(f"Refusing to run: the test database {_database_name!r} must end with '_test'.", returncode=2)

ADMIN_KEY = "test-admin-key-" + "x" * 32
SITE_KEY = "test-site-key-0123456789"
ORIGIN = "https://shop.example"

# Set before any app module is imported; these override any .env file.
os.environ.update(
    DATABASE_URL=TEST_DATABASE_URL,
    ADMIN_API_KEY=ADMIN_KEY,
    SITE_KEY=SITE_KEY,
    ALLOWED_ORIGINS=ORIGIN,
    SITE_NAME="Maple Street Bikes",
    TRUSTED_PROXY_COUNT="0",
)

import subprocess
import sys

import httpx
import pytest_asyncio
from sqlalchemy import text


@pytest.fixture(scope="session")
def migrated_db():
    """Rebuild the test schema from the migrations, once per run."""
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *args], check=True)


@pytest_asyncio.fixture
async def session(migrated_db):
    from app.db import SessionLocal, engine

    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        tables = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
            )
        ).scalars().all()
        if tables:
            await conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def app(session):
    """A fresh application per test, so limits and overrides never carry over."""
    from app.main import create_app

    return create_app()


@pytest_asyncio.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture(autouse=True)
def _model_free_embeddings():
    """Every test uses the hashing stand-in, so no model is downloaded or loaded."""
    from app.rag.embedder import HashingEmbedder, set_embedder

    set_embedder(HashingEmbedder())
    yield
    set_embedder(None)
