"""Small disk-backed store for humanize jobs and paper drafts.

Jobs and drafts used to live only in process memory, so a Render restart or a
free-plan sleep lost every running job and every draft. This store writes each
record to ``JOB_STORE_DIR`` (default: ``<system temp>/humanizer-store``) as JSON,
with ``bytes`` values base64-encoded, so records survive a process restart on
the same disk.

Note: Render's free plan has an ephemeral disk, so a full redeploy still clears
the store. Point JOB_STORE_DIR at a persistent disk if one is attached.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def _encode(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return {"__b64__": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, dict):
        return {str(key): _encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) == {"__b64__"}:
            return base64.b64decode(value["__b64__"])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


class RecordStore:
    """Persist dict records by id under one namespace directory."""

    def __init__(self, namespace: str, base_dir: str | None = None) -> None:
        root = base_dir or os.getenv("JOB_STORE_DIR") or os.path.join(tempfile.gettempdir(), "humanizer-store")
        self.directory = Path(root) / namespace
        self._lock = threading.Lock()
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.enabled = True
        except OSError:
            logger.exception("Record store directory %s is not writable; records stay in memory only.", self.directory)
            self.enabled = False

    def _path(self, record_id: str) -> Path | None:
        if not _SAFE_ID.match(record_id):
            return None
        return self.directory / f"{record_id}.json"

    def save(self, record_id: str, record: dict[str, Any]) -> None:
        path = self._path(record_id)
        if not self.enabled or path is None:
            return
        temp_path = path.with_suffix(".tmp")
        try:
            with self._lock:
                temp_path.write_text(json.dumps(_encode(record)), encoding="utf-8")
                os.replace(temp_path, path)
        except (OSError, TypeError, ValueError):
            logger.exception("Unable to persist record %s.", record_id)

    def delete(self, record_id: str) -> None:
        path = self._path(record_id)
        if not self.enabled or path is None:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Unable to delete record %s.", record_id)

    def load_one(self, record_id: str) -> dict[str, Any] | None:
        path = self._path(record_id)
        if not self.enabled or path is None or not path.exists():
            return None
        try:
            record = _decode(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            logger.exception("Unreadable record file %s.", path)
            return None
        return record if isinstance(record, dict) else None

    def load_all(self) -> dict[str, dict[str, Any]]:
        records: dict[str, dict[str, Any]] = {}
        if not self.enabled:
            return records
        for path in self.directory.glob("*.json"):
            try:
                record = _decode(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                logger.exception("Skipping unreadable record file %s.", path)
                continue
            if isinstance(record, dict):
                records[path.stem] = record
        return records


def evict_expired(records: dict[str, dict[str, Any]], store: RecordStore, *, now: float | None = None) -> list[str]:
    """Remove records whose ``expires_at`` timestamp has passed. Returns removed ids."""
    now = time.time() if now is None else now
    removed = []
    for record_id, record in list(records.items()):
        expires_at = record.get("expires_at")
        if isinstance(expires_at, (int, float)) and expires_at < now:
            records.pop(record_id, None)
            store.delete(record_id)
            removed.append(record_id)
    return removed
