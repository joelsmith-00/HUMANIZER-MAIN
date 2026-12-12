"""Version compare and guide review links.

Reviews are stored in Supabase (tables shared_reviews / review_comments, see
sql/features_v2.sql) when SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are set, and
in the local JSON store otherwise (development and tests). The backend always uses
the service-role key, so row-level security on those tables blocks direct browser
access entirely; the API checks ownership and the share token itself.
"""

from __future__ import annotations

import calendar
import difflib
import re
import secrets
import time
from typing import Any, Protocol
from uuid import uuid4

from job_store import RecordStore

MAX_COMMENT_CHARS = 2000
MAX_NAME_CHARS = 80
MAX_REVIEW_PARAGRAPHS = 1500

_WORD = re.compile(r"\s+|[^\s]+")


# ------------------------------------------------------------------ compare

def _word_diff(old: str, new: str) -> list[dict[str, str]]:
    old_tokens, new_tokens = _WORD.findall(old), _WORD.findall(new)
    segments: list[dict[str, str]] = []
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            segments.append({"type": "same", "text": "".join(old_tokens[a1:a2])})
            continue
        if a2 > a1:
            segments.append({"type": "removed", "text": "".join(old_tokens[a1:a2])})
        if b2 > b1:
            segments.append({"type": "added", "text": "".join(new_tokens[b1:b2])})
    return segments


def compare_paragraphs(old: list[str], new: list[str]) -> dict[str, Any]:
    """Paragraph-level diff with word-level detail for changed paragraphs."""
    old = [p.strip() for p in old if p.strip()]
    new = [p.strip() for p in new if p.strip()]
    rows: list[dict[str, Any]] = []
    stats = {"same": 0, "changed": 0, "added": 0, "removed": 0}
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            for offset in range(a2 - a1):
                rows.append({"type": "same", "old": old[a1 + offset], "new": new[b1 + offset]})
                stats["same"] += 1
            continue
        old_block, new_block = old[a1:a2], new[b1:b2]
        # Pair replaced paragraphs one-to-one when they are similar enough; the rest are adds/removes.
        paired = min(len(old_block), len(new_block)) if op == "replace" else 0
        for offset in range(paired):
            before, after = old_block[offset], new_block[offset]
            if difflib.SequenceMatcher(a=before, b=after, autojunk=False).ratio() >= 0.4:
                rows.append({"type": "changed", "old": before, "new": after, "segments": _word_diff(before, after)})
                stats["changed"] += 1
            else:
                rows.append({"type": "removed", "old": before})
                rows.append({"type": "added", "new": after})
                stats["removed"] += 1
                stats["added"] += 1
        for before in old_block[paired:]:
            rows.append({"type": "removed", "old": before})
            stats["removed"] += 1
        for after in new_block[paired:]:
            rows.append({"type": "added", "new": after})
            stats["added"] += 1
    old_words = sum(len(p.split()) for p in old)
    new_words = sum(len(p.split()) for p in new)
    return {"rows": rows, "stats": {**stats, "old_words": old_words, "new_words": new_words}}


# ------------------------------------------------------------------ review store

class ReviewStore(Protocol):
    def create(self, owner_id: str, title: str, paragraphs: list[str], expires_at: float) -> dict[str, Any]: ...
    def list_for_owner(self, owner_id: str) -> list[dict[str, Any]]: ...
    def get_by_token(self, token: str) -> dict[str, Any] | None: ...
    def get_owned(self, review_id: str, owner_id: str) -> dict[str, Any] | None: ...
    def delete(self, review_id: str, owner_id: str) -> bool: ...
    def add_comment(self, review_id: str, paragraph_index: int, author_name: str, body: str) -> dict[str, Any]: ...
    def comments(self, review_id: str) -> list[dict[str, Any]]: ...


def new_token() -> str:
    return secrets.token_urlsafe(24)


def _iso(timestamp: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))


class LocalReviewStore:
    """JSON files on disk. Fine for development; use Supabase in production (Render disks are ephemeral)."""

    def __init__(self, base_dir: str | None = None) -> None:
        self._reviews = RecordStore("shared-reviews", base_dir)
        self._comments = RecordStore("review-comments", base_dir)

    def create(self, owner_id, title, paragraphs, expires_at):
        review = {"id": str(uuid4()), "token": new_token(), "owner_id": owner_id, "title": title,
                  "paragraphs": paragraphs, "created_at": _iso(time.time()), "expires_at": _iso(expires_at)}
        self._reviews.save(review["id"], review)
        return review

    def list_for_owner(self, owner_id):
        reviews = [r for r in self._reviews.load_all().values() if r.get("owner_id") == owner_id]
        comments = self._comments.load_all().values()
        for review in reviews:
            review["comment_count"] = sum(1 for c in comments if c.get("review_id") == review["id"])
        return sorted(reviews, key=lambda r: r["created_at"], reverse=True)

    def get_by_token(self, token):
        return next((r for r in self._reviews.load_all().values() if secrets.compare_digest(r.get("token", ""), token)), None)

    def get_owned(self, review_id, owner_id):
        review = self._reviews.load_one(review_id)
        return review if review and review.get("owner_id") == owner_id else None

    def delete(self, review_id, owner_id):
        if not self.get_owned(review_id, owner_id):
            return False
        self._reviews.delete(review_id)
        for comment_id, comment in self._comments.load_all().items():
            if comment.get("review_id") == review_id:
                self._comments.delete(comment_id)
        return True

    def add_comment(self, review_id, paragraph_index, author_name, body):
        comment = {"id": str(uuid4()), "review_id": review_id, "paragraph_index": paragraph_index,
                   "author_name": author_name, "body": body, "created_at": _iso(time.time())}
        self._comments.save(comment["id"], comment)
        return comment

    def comments(self, review_id):
        found = [c for c in self._comments.load_all().values() if c.get("review_id") == review_id]
        return sorted(found, key=lambda c: c["created_at"])


class SupabaseReviewStore:
    def __init__(self, client) -> None:
        self._client = client

    def create(self, owner_id, title, paragraphs, expires_at):
        row = {"token": new_token(), "owner_id": owner_id, "title": title, "paragraphs": paragraphs, "expires_at": _iso(expires_at)}
        return self._client.table("shared_reviews").insert(row).execute().data[0]

    def list_for_owner(self, owner_id):
        reviews = (self._client.table("shared_reviews").select("id,token,title,created_at,expires_at")
                   .eq("owner_id", owner_id).order("created_at", desc=True).execute().data)
        if reviews:
            ids = [r["id"] for r in reviews]
            comments = self._client.table("review_comments").select("review_id").in_("review_id", ids).execute().data
            for review in reviews:
                review["comment_count"] = sum(1 for c in comments if c["review_id"] == review["id"])
        return reviews

    def get_by_token(self, token):
        rows = self._client.table("shared_reviews").select("*").eq("token", token).limit(1).execute().data
        return rows[0] if rows else None

    def get_owned(self, review_id, owner_id):
        rows = self._client.table("shared_reviews").select("*").eq("id", review_id).eq("owner_id", owner_id).limit(1).execute().data
        return rows[0] if rows else None

    def delete(self, review_id, owner_id):
        rows = self._client.table("shared_reviews").delete().eq("id", review_id).eq("owner_id", owner_id).execute().data
        return bool(rows)

    def add_comment(self, review_id, paragraph_index, author_name, body):
        row = {"review_id": review_id, "paragraph_index": paragraph_index, "author_name": author_name, "body": body}
        return self._client.table("review_comments").insert(row).execute().data[0]

    def comments(self, review_id):
        return (self._client.table("review_comments").select("id,paragraph_index,author_name,body,created_at")
                .eq("review_id", review_id).order("created_at").execute().data)


def is_expired(review: dict[str, Any]) -> bool:
    expires = review.get("expires_at")
    if not expires:
        return False
    try:
        stamp = calendar.timegm(time.strptime(str(expires)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return False
    return stamp < time.time()


def clean_comment(author_name: str, body: str) -> tuple[str, str]:
    name = re.sub(r"\s+", " ", author_name or "").strip()[:MAX_NAME_CHARS] or "Guide"
    text = (body or "").strip()
    if not text:
        raise ValueError("Write a comment first.")
    if len(text) > MAX_COMMENT_CHARS:
        raise ValueError(f"Comments can be at most {MAX_COMMENT_CHARS} characters.")
    return name, text
