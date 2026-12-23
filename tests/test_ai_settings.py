import pytest
from cryptography.fernet import Fernet

from app.config import settings
from tests.conftest import ADMIN_KEY

ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}
URL = "/api/admin/ai-provider"
KEY = "sk-secret-key-1234567890"


@pytest.fixture(autouse=True)
def _secrets_key(monkeypatch):
    monkeypatch.setattr(settings, "SECRETS_KEY", Fernet.generate_key().decode())


async def put(client, **body):
    return await client.put(URL, headers=ADMIN, json={"provider": "openai", "model": "m", **body})


async def test_the_key_is_stored_encrypted_and_never_returned(client, session):
    from app.models import AISettings

    response = await put(client, api_key=KEY)
    assert response.json() == {"provider": "openai", "model": "m", "key_set": True}
    assert KEY[-4:] not in (await client.get(URL, headers=ADMIN)).text
    row = await session.get(AISettings, 1)
    assert KEY.encode() not in row.api_key_encrypted


async def test_the_model_can_change_without_sending_the_key_again(client):
    await put(client, api_key=KEY)
    assert (await put(client, model="other")).json()["model"] == "other"


async def test_one_providers_key_is_never_reused_for_another(client):
    await put(client, api_key=KEY)
    response = await put(client, provider="groq")
    assert response.status_code == 422
    assert (await client.get(URL, headers=ADMIN)).json()["provider"] == "openai"


async def test_delete_forgets_the_provider(client):
    await put(client, api_key=KEY)
    assert (await client.delete(URL, headers=ADMIN)).status_code == 204
    assert (await client.get(URL, headers=ADMIN)).json() == {"provider": None, "model": None, "key_set": False}


async def test_without_a_secrets_key_saving_says_what_is_missing(client, monkeypatch):
    monkeypatch.setattr(settings, "SECRETS_KEY", "")
    response = await put(client, api_key=KEY)
    assert response.status_code == 503 and "SECRETS_KEY" in response.json()["detail"]


async def test_startup_refuses_a_stored_key_it_cannot_read(client, monkeypatch):
    from app.main import app, lifespan

    await put(client, api_key=KEY)
    monkeypatch.setattr(settings, "SECRETS_KEY", Fernet.generate_key().decode())
    with pytest.raises(RuntimeError, match="cannot be read"):
        async with lifespan(app):
            pass
