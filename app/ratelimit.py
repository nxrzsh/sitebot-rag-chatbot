"""In-memory sliding-window limits, and which address a request came from.

State lives in process memory: it resets on restart and is not shared between workers. The shipped
Docker setup runs one worker.
"""
import math
import time
from collections import deque

MAX_TRACKED_KEYS = 10_000


class SlidingWindow:
    def __init__(self, limit: int, seconds: int, clock=time.monotonic):
        self.limit = limit  # 0 turns the limit off
        self.seconds = seconds
        self._clock = clock
        self._events: dict[str, deque] = {}

    def retry_after(self, key: str) -> int:
        """Seconds to wait before another event is allowed for this key, or 0."""
        events = self._prune(key, self._clock())
        if not self.limit or events is None or len(events) < self.limit:
            return 0
        return math.ceil(self.seconds - (self._clock() - events[0]))

    def add(self, key: str) -> None:
        if not self.limit:
            return
        now = self._clock()
        if len(self._events) >= MAX_TRACKED_KEYS:  # bound memory when keys are sprayed
            for known in list(self._events):
                self._prune(known, now)
            while len(self._events) >= MAX_TRACKED_KEYS:
                del self._events[next(iter(self._events))]
        self._events.setdefault(key, deque()).append(now)

    def _prune(self, key: str, now: float):
        events = self._events.get(key)
        if events is None:
            return None
        while events and now - events[0] >= self.seconds:
            events.popleft()
        if not events:
            del self._events[key]
            return None
        return events


def client_ip(scope, trusted_proxies: int) -> str:
    """The socket address, or behind `trusted_proxies` reverse proxies the entry the outermost one added.

    Entries further left in X-Forwarded-For were sent by the caller and can say anything.
    """
    if trusted_proxies > 0:
        values = [v.decode("latin-1") for k, v in scope["headers"] if k == b"x-forwarded-for"]
        hops = [h.strip() for h in ",".join(values).split(",") if h.strip()]
        if len(hops) >= trusted_proxies:
            return hops[-trusted_proxies]
    client = scope.get("client")
    return client[0] if client else "unknown"
