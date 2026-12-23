import pytest
from cryptography.fernet import Fernet

from app.config import settings
from app.crypto import SecretsKeyError, decrypt, encrypt


@pytest.fixture
def secrets_key(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "SECRETS_KEY", key)
    return key


def test_roundtrip(secrets_key):
    token = encrypt("sk-live-abcdef")
    assert isinstance(token, bytes)
    assert b"sk-live-abcdef" not in token
    assert decrypt(token) == "sk-live-abcdef"


def test_wrong_key_raises_secrets_key_error(secrets_key, monkeypatch):
    token = encrypt("sk-live-abcdef")
    monkeypatch.setattr(settings, "SECRETS_KEY", Fernet.generate_key().decode())
    with pytest.raises(SecretsKeyError):
        decrypt(token)


@pytest.mark.parametrize("bad", ["", "not-a-fernet-key"])
def test_missing_or_malformed_key_raises(monkeypatch, bad):
    monkeypatch.setattr(settings, "SECRETS_KEY", bad)
    with pytest.raises(SecretsKeyError) as exc:
        encrypt("x")
    assert "SECRETS_KEY" in str(exc.value)
