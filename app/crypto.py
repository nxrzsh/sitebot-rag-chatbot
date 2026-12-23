from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


class SecretsKeyError(Exception):
    """SECRETS_KEY is missing, malformed, or not the key the data was encrypted with."""


def _fernet() -> Fernet:
    if not settings.SECRETS_KEY:
        raise SecretsKeyError(
            "SECRETS_KEY is not set. Generate one with: "
            'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )
    try:
        return Fernet(settings.SECRETS_KEY.encode())
    except (ValueError, TypeError):
        raise SecretsKeyError("SECRETS_KEY is not a valid Fernet key.") from None


def encrypt(plain: str) -> bytes:
    return _fernet().encrypt(plain.encode())


def decrypt(token: bytes) -> str:
    try:
        return _fernet().decrypt(token).decode()
    except InvalidToken:
        raise SecretsKeyError(
            "SECRETS_KEY does not match the key this data was encrypted with."
        ) from None
