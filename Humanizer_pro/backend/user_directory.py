"""Who has used the app, for the admin page.

Every signed-in request notes the user's id, name and role (from their Supabase
sign-up details) and when they were last active. Records are kept on disk under
JOB_STORE_DIR so the list survives restarts. When the Supabase service-role key is
set, the admin list also includes every account in Supabase Auth (or, failing that,
the `profiles` table), even people who signed up but never used a tool.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from job_store import RecordStore

_WRITE_EVERY_SECONDS = 300


class UserDirectory:
    def __init__(self, store: RecordStore | None = None) -> None:
        self._store = store or RecordStore("users")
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

    def note(self, user_id: str, name: str | None = None, role: str | None = None) -> None:
        now = time.time()
        with self._lock:
            self._load()
            record = self._cache.get(user_id)
            changed = record is None
            if record is None:
                record = {"id": user_id, "name": "", "role": "", "first_seen": now, "last_seen": 0.0, "tool_uses": 0}
                self._cache[user_id] = record
            if name and name != record.get("name"):
                record["name"] = name
                changed = True
            if role and role != record.get("role"):
                record["role"] = role
                changed = True
            stale = now - float(record.get("last_seen") or 0) >= _WRITE_EVERY_SECONDS
            record["last_seen"] = now
            if changed or stale:
                self._store.save(user_id, dict(record))

    def count_use(self, user_id: str) -> None:
        with self._lock:
            self._load()
            record = self._cache.get(user_id)
            if record is None:
                return
            record["tool_uses"] = int(record.get("tool_uses") or 0) + 1
            self._store.save(user_id, dict(record))

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            self._load()
            return [dict(record) for record in self._cache.values()]


def merge_with_profiles(local: list[dict[str, Any]], profiles: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Combine local activity with Supabase accounts or profiles. Only names, roles and plans are kept, never emails or phones."""
    by_id: dict[str, dict[str, Any]] = {}
    for record in local:
        by_id[str(record["id"])] = {
            "id": str(record["id"]),
            "name": record.get("name") or "",
            "role": record.get("role") or "",
            "joined": record.get("first_seen"),
            "last_active": record.get("last_seen") or None,
            "tool_uses": int(record.get("tool_uses") or 0),
            "last_sign_in": None,
            "plan": None,
        }
    for profile in profiles or []:
        user_id = str(profile.get("id") or "")
        if not user_id:
            continue
        entry = by_id.setdefault(user_id, {"id": user_id, "name": "", "role": "", "joined": None, "last_active": None, "tool_uses": 0, "last_sign_in": None, "plan": None})
        entry["name"] = profile.get("full_name") or entry["name"]
        entry["role"] = profile.get("role") or entry["role"]
        if profile.get("created_at"):
            entry["joined"] = profile["created_at"]
        if profile.get("last_sign_in_at"):
            entry["last_sign_in"] = profile["last_sign_in_at"]
        if profile.get("plan"):
            entry["plan"] = profile["plan"]
    users = list(by_id.values())
    for user in users:
        if not user["name"]:
            user["name"] = "Unnamed user"
    users.sort(key=lambda user: (user["name"].lower(), user["id"]))
    return users


directory = UserDirectory()
