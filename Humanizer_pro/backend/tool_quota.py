"""Per-user, per-tool usage limit: by default each tool can be used 3 times an hour.

A use is reserved when the request starts (so parallel requests can't slip past the
limit) and handed back if the request fails, so errors never cost the user a try.
Counts are kept in memory and reset when the server restarts.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


# Route (method + path template) -> (tool key, label shown to the user).
TOOL_ROUTES: dict[str, tuple[str, str]] = {
    "POST /api/analyze": ("analyze", "Analyze"),
    "POST /api/humanize": ("humanize", "Humanize"),
    "POST /api/paper-report": ("paper-report", "Paper Report"),
    "POST /api/check-format": ("format-check", "Format Check"),
    "POST /api/generate-paper": ("generate-paper", "Generate Paper"),
    "POST /api/generate-paper-draft": ("generate-paper", "Generate Paper"),
    "POST /api/writing/check": ("writing", "Writing feedback"),
    "POST /api/writing/abstract": ("writing", "Writing feedback"),
    "POST /api/writing/grammar": ("grammar", "Grammar check"),
    "POST /api/citations/verify": ("reference-check", "Reference check"),
    "POST /api/reformat": ("reformat", "Reformat"),
    "POST /api/compare": ("compare", "Compare versions"),
    "POST /api/reviews": ("review-links", "Review links"),
    "POST /api/slides": ("slides", "Slides"),
    "POST /api/poster": ("poster", "Poster"),
}

PDF_OPERATION_LABELS = {
    "merge": "Merge PDFs",
    "remove": "Remove pages",
    "extract": "Extract pages",
    "split": "Split PDF",
    "insert": "Add pages",
    "rotate": "Rotate pages",
    "reorder": "Reorder pages",
    "images": "Images to PDF",
    "page-numbers": "Page numbers",
    "watermark": "Watermark",
    "compress": "Compress PDF",
}

TOOL_LABELS: dict[str, str] = {key: label for key, label in TOOL_ROUTES.values()}
TOOL_LABELS.update({f"pdf-{operation}": label for operation, label in PDF_OPERATION_LABELS.items()})


class QuotaExceeded(Exception):
    def __init__(self, tool: str, retry_after: int, limit: int) -> None:
        super().__init__(tool)
        self.tool = tool
        self.retry_after = retry_after
        self.limit = limit


class ToolQuota:
    def __init__(self, limit: int | None = None, window_seconds: int | None = None) -> None:
        self.limit = limit if limit is not None else _int_env("TOOL_LIMIT_PER_HOUR", 3)
        self.window = window_seconds if window_seconds is not None else _int_env("TOOL_LIMIT_WINDOW_SECONDS", 3600)
        self._lock = threading.Lock()
        self._uses: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    @property
    def enabled(self) -> bool:
        return self.limit > 0 and self.window > 0

    def _prune(self, uses: deque[float], now: float) -> None:
        while uses and now - uses[0] >= self.window:
            uses.popleft()

    def reserve(self, user_id: str, tool: str) -> float | None:
        """Take one use, or raise QuotaExceeded. Returns the timestamp to pass to release()."""
        if not self.enabled:
            return None
        now = time.time()
        with self._lock:
            uses = self._uses[(user_id, tool)]
            self._prune(uses, now)
            if len(uses) >= self.limit:
                retry_after = max(1, int(uses[0] + self.window - now) + 1)
                raise QuotaExceeded(tool, retry_after, self.limit)
            uses.append(now)
            return now

    def release(self, user_id: str, tool: str, stamp: float | None) -> None:
        """Give back a use taken by reserve(), e.g. because the request failed."""
        if stamp is None:
            return
        with self._lock:
            uses = self._uses.get((user_id, tool))
            if uses is None:
                return
            try:
                uses.remove(stamp)
            except ValueError:
                pass

    def status(self, user_id: str) -> dict[str, dict[str, int | str]]:
        now = time.time()
        result: dict[str, dict[str, int | str]] = {}
        with self._lock:
            for tool, label in TOOL_LABELS.items():
                uses = self._uses.get((user_id, tool))
                if uses is not None:
                    self._prune(uses, now)
                used = len(uses) if uses else 0
                reset_in = int(uses[0] + self.window - now) + 1 if uses and used >= self.limit else 0
                result[tool] = {"label": label, "used": used, "remaining": max(0, self.limit - used), "reset_in": max(0, reset_in)}
        return result

    def reset(self) -> None:
        with self._lock:
            self._uses.clear()


def wait_message(label: str, limit: int, retry_after: int) -> str:
    minutes = max(1, (retry_after + 59) // 60)
    return (
        f"You've used {label} {limit} times in the last hour. "
        f"Please wait {minutes} minute{'s' if minutes != 1 else ''} and try again."
    )


quota = ToolQuota()
