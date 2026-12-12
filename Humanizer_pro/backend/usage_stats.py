"""In-memory request counters for the admin page.

Counts reset when the server restarts; they show what is being used and what is
failing, without storing anything about the papers themselves.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from typing import Any


class UsageStats:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = time.time()
        self._calls: dict[str, dict[str, Any]] = defaultdict(lambda: {"count": 0, "errors": 0, "total_ms": 0.0})
        self._users: set[str] = set()

    def record(self, route: str, status: int, elapsed_ms: float, user_id: str | None = None) -> None:
        with self._lock:
            entry = self._calls[route]
            entry["count"] += 1
            entry["total_ms"] += elapsed_ms
            if status >= 500:
                entry["errors"] += 1
            if user_id:
                self._users.add(user_id)

    def note_user(self, user_id: str) -> None:
        with self._lock:
            self._users.add(user_id)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            endpoints = [
                {"route": route, "count": e["count"], "errors": e["errors"], "avg_ms": round(e["total_ms"] / e["count"], 1) if e["count"] else 0}
                for route, e in self._calls.items()
            ]
            return {
                "uptime_seconds": int(time.time() - self.started_at),
                "active_users": len(self._users),
                "total_requests": sum(e["count"] for e in endpoints),
                "endpoints": sorted(endpoints, key=lambda e: e["count"], reverse=True),
            }

    def reset(self) -> None:
        with self._lock:
            self._calls.clear()
            self._users.clear()
            self.started_at = time.time()


def admin_emails() -> set[str]:
    return {email.strip().lower() for email in os.getenv("ADMIN_EMAILS", "").split(",") if email.strip()}


def is_admin(email: str | None) -> bool:
    return bool(email) and email.strip().lower() in admin_emails()


usage = UsageStats()
