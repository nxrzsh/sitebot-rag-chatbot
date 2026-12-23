"""What protects the provider bill: per-address and per-session limits, and a daily cap.

The site key is public and a script can send any Origin, so these limits are the real protection.
State is in process memory (one worker); it resets on restart.
"""
from datetime import datetime, timezone

from app.ratelimit import SlidingWindow

WINDOW_SECONDS = 60


def _utc_today():
    return datetime.now(timezone.utc).date()


class DailyBudget:
    def __init__(self, limit: int, today=_utc_today):
        self.limit = limit  # 0 turns the cap off
        self._today = today
        self._day = None
        self._used = 0

    def spend(self) -> bool:
        """Counts one paid call; False when today's cap is used up."""
        day = self._today()
        if day != self._day:
            self._day, self._used = day, 0
        if self.limit and self._used >= self.limit:
            return False
        self._used += 1
        return True


class ChatLimits:
    def __init__(self, per_minute: int, per_day: int):
        self.per_ip = SlidingWindow(per_minute, WINDOW_SECONDS)
        # The visitor's page chooses the session id, so this only ever narrows the per-address limit.
        self.per_session = SlidingWindow(per_minute, WINDOW_SECONDS)
        self.budget = DailyBudget(per_day)

    def admit(self, ip: str, session_id: str | None) -> int:
        """Counts the request and returns 0, or returns the seconds to wait."""
        wait = self.per_ip.retry_after(ip)
        if session_id:
            wait = max(wait, self.per_session.retry_after(session_id))
        if wait:
            return wait
        self.per_ip.add(ip)
        if session_id:
            self.per_session.add(session_id)
        return 0
