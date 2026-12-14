"""Per-user rate limiting for the AI-backed endpoints.

Limits are read from the environment on every check so they can be tuned in the
Render dashboard without a code change:

    RATE_LIMIT_PER_MINUTE  (default 20, 0 disables the per-minute limit)
    RATE_LIMIT_PER_DAY     (default 300, 0 disables the per-day limit)

State is kept in process memory. That is enough for the single-instance Render
deployment; a multi-instance deployment would need a shared store such as Redis.
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import defaultdict, deque

MINUTE = 60.0
HOUR = 3600.0
DAY = 86400.0


def _limit(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int, window: str) -> None:
        super().__init__(f"Rate limit exceeded for the {window} window.")
        self.retry_after = max(1, retry_after)
        self.window = window


class RateLimiter:
    def __init__(self, clock=time.time) -> None:
        self._clock = clock
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(
        self,
        key: str,
        per_minute: int | None = None,
        per_hour: int | None = None,
        per_day: int | None = None,
    ) -> None:
        """Record one request for ``key`` or raise RateLimitExceeded without recording it."""
        per_minute = _limit("RATE_LIMIT_PER_MINUTE", 20) if per_minute is None else per_minute
        per_hour = 0 if per_hour is None else per_hour
        per_day = _limit("RATE_LIMIT_PER_DAY", 300) if per_day is None else per_day
        now = self._clock()
        with self._lock:
            events = self._events[key]
            while events and events[0] <= now - DAY:
                events.popleft()
            if per_day and len(events) >= per_day:
                raise RateLimitExceeded(math.ceil(events[0] + DAY - now), "day")
            if per_minute:
                recent = [stamp for stamp in events if stamp > now - MINUTE]
                if len(recent) >= per_minute:
                    raise RateLimitExceeded(math.ceil(recent[0] + MINUTE - now), "minute")
            if per_hour:
                recent = [stamp for stamp in events if stamp > now - HOUR]
                if len(recent) >= per_hour:
                    raise RateLimitExceeded(math.ceil(recent[0] + HOUR - now), "hour")
            events.append(now)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


limiter = RateLimiter()
