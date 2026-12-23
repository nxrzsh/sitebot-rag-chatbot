"""Guards everything under /api/admin with the admin key.

This is middleware, not a route dependency, for two reasons: a route added later cannot forget it,
and a stranger is refused before the request body is read.
"""
import hmac

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.ratelimit import SlidingWindow, client_ip

ADMIN_PREFIX = "/api/admin"
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 60


class AdminAuth:
    def __init__(self, app: ASGIApp, admin_key: str, trusted_proxies: int):
        self.app = app
        self._expected = f"Bearer {admin_key}".encode()
        self._trusted_proxies = trusted_proxies
        self._failures = SlidingWindow(MAX_FAILURES, FAILURE_WINDOW_SECONDS)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(ADMIN_PREFIX) or scope["method"] == "OPTIONS":
            await self.app(scope, receive, send)
            return

        ip = client_ip(scope, self._trusted_proxies)
        wait = self._failures.retry_after(ip)
        if wait:
            response = JSONResponse(
                {"detail": "Too many failed attempts"}, status_code=429, headers={"Retry-After": str(wait)}
            )
        elif not hmac.compare_digest(dict(scope["headers"]).get(b"authorization", b""), self._expected):
            self._failures.add(ip)
            response = JSONResponse(
                {"detail": "Admin key required"}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
        else:
            await self.app(scope, receive, send)
            return
        await response(scope, receive, send)
