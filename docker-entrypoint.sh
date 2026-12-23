#!/bin/sh
set -e
# Bring the database schema up to date, then serve. Safe to run on every start.
alembic upgrade head
# One worker: the rate limits live in memory. Proxy headers are handled by TRUSTED_PROXY_COUNT only.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
