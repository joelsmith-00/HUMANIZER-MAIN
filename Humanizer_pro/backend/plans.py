"""Free and Pro plans.

Pro users have no hourly tool limit. A user gets Pro in one of two ways:
- an admin gives it in the Admin tab (no end date), or
- the user pays with Razorpay (Pro until a date: PRO_PLAN_DAYS after payment, added on top of any time left).

Where the plan is kept:
- With Supabase configured (SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY), in the user's `app_metadata`
  (`plan`, and `pro_until` as an ISO date for paid Pro). Users cannot edit app_metadata themselves, and it comes back
  with every token check, so it survives restarts and redeploys.
- A copy is also kept on disk under JOB_STORE_DIR, which is the only store when Supabase is not configured
  (local development and tests).
"""

from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timezone
from typing import Any

from job_store import RecordStore

FREE = "free"
PRO = "pro"
PLANS = (FREE, PRO)
_USER_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def valid_user_id(user_id: str) -> bool:
    return bool(_USER_ID.match(user_id or ""))


def to_timestamp(value: Any) -> float | None:
    """ISO date string or number -> seconds since 1970, or None."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def to_iso(timestamp: float | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def effective_plan(plan: str | None, until: float | None, now: float | None = None) -> str:
    """Pro with an end date in the past counts as Free."""
    if plan != PRO:
        return FREE
    if until is not None and until <= (now or time.time()):
        return FREE
    return PRO


def plan_from_metadata(app_metadata: Any) -> str | None:
    """The plan in Supabase app_metadata (expired Pro counts as Free), or None when it was never set."""
    if isinstance(app_metadata, dict) and app_metadata.get("plan") in PLANS:
        return effective_plan(app_metadata["plan"], to_timestamp(app_metadata.get("pro_until")))
    return None


def until_from_metadata(app_metadata: Any) -> float | None:
    if isinstance(app_metadata, dict):
        return to_timestamp(app_metadata.get("pro_until"))
    return None


class PlanStore:
    def __init__(self, store: RecordStore | None = None) -> None:
        self._store = store or RecordStore("plans")
        self._lock = threading.Lock()
        self._cache: dict[str, dict[str, Any]] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        for record in self._store.load_all().values():
            if record and record.get("id"):
                self._cache[str(record["id"])] = record

    def get(self, user_id: str) -> str:
        with self._lock:
            self._load()
            record = self._cache.get(user_id)
            if not record:
                return FREE
            return effective_plan(record.get("plan"), record.get("until"))

    def until(self, user_id: str) -> float | None:
        """When paid Pro ends (None for Free or for Pro given by an admin)."""
        with self._lock:
            self._load()
            record = self._cache.get(user_id)
            if not record or effective_plan(record.get("plan"), record.get("until")) != PRO:
                return None
            return record.get("until")

    def record(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._load()
            record = self._cache.get(user_id)
            return dict(record) if record else None

    def set(self, user_id: str, plan: str, by: str | None = None, until: float | None = None) -> dict[str, Any]:
        if plan not in PLANS:
            raise ValueError(f"Unknown plan: {plan}")
        record = {"id": user_id, "plan": plan, "until": until if plan == PRO else None, "changed_at": time.time(), "changed_by": by or ""}
        with self._lock:
            self._load()
            self._cache[user_id] = record
            self._store.save(user_id, dict(record))
        return record

    def remember(self, user_id: str, plan: str, until: float | None = None) -> None:
        """Keep the local copy in step with what Supabase says, without a disk write when nothing changed."""
        if plan not in PLANS:
            return
        with self._lock:
            self._load()
            record = self._cache.get(user_id)
            if record and record.get("plan") == plan and record.get("until") == until:
                return
            record = {"id": user_id, "plan": plan, "until": until, "changed_at": time.time(), "changed_by": "supabase"}
            self._cache[user_id] = record
            self._store.save(user_id, dict(record))

    def all(self) -> dict[str, dict[str, Any]]:
        """{user_id: {"plan": effective plan, "until": end time or None}}."""
        with self._lock:
            self._load()
            return {
                user_id: {"plan": effective_plan(record.get("plan"), record.get("until")), "until": record.get("until")}
                for user_id, record in self._cache.items()
            }

    def reset(self) -> None:
        with self._lock:
            self._cache.clear()
            self._loaded = True


plans = PlanStore()
