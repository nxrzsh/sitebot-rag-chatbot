from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_ADMIN_KEY_LENGTH = 32
MIN_SITE_KEY_LENGTH = 16
_PLACEHOLDERS = {"changeme", "change_me", "secret", "dummy", "your_key_here"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    # The one admin credential. Sent as "Authorization: Bearer <key>".
    ADMIN_API_KEY: str
    # Sits in the website's JavaScript, so it is public: it identifies the site, it protects nothing
    # on its own. The rate limits and the daily cap are what protect the provider bill.
    SITE_KEY: str
    # Comma-separated web origins allowed to call the chat, e.g. "https://www.example.com".
    ALLOWED_ORIGINS: str = ""

    # Encrypts the model provider key stored in the database (a Fernet key).
    SECRETS_KEY: str = ""

    SITE_NAME: str = "this website"
    NO_ANSWER_REPLY: str = "I do not have that information."

    # Per client IP and per X-Session-Id. 0 turns the limit off.
    CHAT_MAX_PER_MINUTE: int = 10
    # Calls to the model provider per day (UTC), for the whole site. 0 turns the limit off.
    CHAT_MAX_PER_DAY: int = 500
    # Reverse proxies in front of the app. 0 means X-Forwarded-For is ignored.
    TRUSTED_PROXY_COUNT: int = 0

    # Largest upload request (bytes, all files in it together). Other requests are capped far lower.
    MAX_UPLOAD_REQUEST_BYTES: int = 25 * 1024 * 1024

    EMBED_CACHE_DIR: str = ""
    # Chosen from evaluation/ (see the README): 0.5 keeps every answerable question there.
    RAG_MIN_SIMILARITY: float = 0.5
    RAG_TOP_PASSAGES: int = 5

    @field_validator("ADMIN_API_KEY")
    @classmethod
    def _admin_key_must_be_strong(cls, value: str) -> str:
        if value.strip().lower() in _PLACEHOLDERS or len(value) < MIN_ADMIN_KEY_LENGTH:
            raise ValueError(
                f"ADMIN_API_KEY is a placeholder or shorter than {MIN_ADMIN_KEY_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return value

    @field_validator("SITE_KEY")
    @classmethod
    def _site_key_must_be_long_enough(cls, value: str) -> str:
        if len(value) < MIN_SITE_KEY_LENGTH:
            raise ValueError(f"SITE_KEY must be at least {MIN_SITE_KEY_LENGTH} characters.")
        return value

    @field_validator("ALLOWED_ORIGINS")
    @classmethod
    def _no_wildcard_origin(cls, value: str) -> str:
        if "*" in value:
            raise ValueError("ALLOWED_ORIGINS must list each website; a wildcard is not allowed.")
        return value

    @model_validator(mode="after")
    def _keys_must_differ(self):
        if self.ADMIN_API_KEY == self.SITE_KEY:
            raise ValueError("SITE_KEY is public and must not be the same as ADMIN_API_KEY.")
        return self

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]


settings = Settings()
