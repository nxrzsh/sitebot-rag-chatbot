"""Throwaway values for the settings the evaluation tools import but never use."""
import os
import secrets

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@localhost/unused")
os.environ.setdefault("ADMIN_API_KEY", secrets.token_urlsafe(48))
os.environ.setdefault("SITE_KEY", secrets.token_urlsafe(24))
