"""Citation helpers backed by the free Crossref REST API (https://api.crossref.org).

- lookup_doi(doi)            -> reference fields (authors, title, venue, year, volume, number, pages, doi)
- verify_references(entries) -> for each reference string, whether a matching published work exists

Set CROSSREF_MAILTO to a contact address to use Crossref's faster "polite" pool.
"""

from __future__ import annotations

import logging
import os
import re
import time
from difflib import SequenceMatcher
from typing import Any

import httpx

logger = logging.getLogger(__name__)

CROSSREF_URL = "https://api.crossref.org/works"
_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)


class CitationLookupError(Exception):
    pass


def _headers() -> dict[str, str]:
    mailto = os.getenv("CROSSREF_MAILTO", "").strip()
    agent = "HumanizerPro/1.0 (academic writing tool)" + (f"; mailto:{mailto}" if mailto else "")
    return {"User-Agent": agent}


def _get(client: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
    """GET with one retry on rate limiting (429) or a server error, honouring Retry-After up to 5 s."""
    response = client.get(url, **kwargs)
    if response.status_code == 429 or response.status_code >= 500:
        try:
            delay = min(5.0, float(response.headers.get("retry-after", "1.5")))
        except ValueError:
            delay = 1.5
        time.sleep(delay)
        response = client.get(url, **kwargs)
    return response


def extract_doi(text: str) -> str | None:
    match = _DOI.search(text or "")
    return match.group(0).rstrip(".,;)") if match else None


def _initials(given: str) -> str:
    parts = [part for part in re.split(r"[\s.]+", given) if part]
    return " ".join(f"{part[0]}." for part in parts)


def _authors(items: list[dict[str, Any]]) -> str:
    names = []
    for author in items:
        family = author.get("family") or author.get("name") or ""
        given = author.get("given", "")
        names.append(f"{_initials(given)} {family}".strip() if given else family)
    names = [name for name in names if name]
    if len(names) > 6:
        return f"{names[0]} et al."
    if len(names) > 2:
        return ", ".join(names[:-1]) + ", and " + names[-1]
    return " and ".join(names)


def _year(message: dict[str, Any]) -> str:
    for key in ("published-print", "published-online", "issued", "created"):
        parts = (message.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            return str(parts[0][0])
    return ""


def work_to_reference(message: dict[str, Any]) -> dict[str, str]:
    title = " ".join(message.get("title") or []).strip()
    venue = " ".join(message.get("container-title") or []).strip()
    if message.get("type") in {"proceedings-article"} and venue and not venue.lower().startswith("in "):
        venue = f"in {venue}"
    return {
        "authors": _authors(message.get("author") or []),
        "title": re.sub(r"\s+", " ", title),
        "venue": venue or message.get("publisher", ""),
        "year": _year(message),
        "volume": str(message.get("volume", "") or ""),
        "number": str(message.get("issue", "") or ""),
        "pages": str(message.get("page", "") or ""),
        "doi": str(message.get("DOI", "") or ""),
    }


def lookup_doi(doi: str, client: httpx.Client | None = None) -> dict[str, str]:
    clean = extract_doi(doi) or doi.strip()
    if not _DOI.fullmatch(clean):
        raise CitationLookupError("That doesn't look like a DOI (it should start with 10.).")
    owns = client is None
    client = client or httpx.Client(timeout=15, headers=_headers())
    try:
        response = _get(client, f"{CROSSREF_URL}/{clean}")
        if response.status_code == 404:
            raise CitationLookupError("No published work was found for this DOI.")
        response.raise_for_status()
        return work_to_reference(response.json().get("message", {}))
    except httpx.HTTPError as exc:
        raise CitationLookupError("Crossref could not be reached. Please try again later.") from exc
    finally:
        if owns:
            client.close()


def _title_from_reference(text: str) -> str:
    quoted = re.search(r"[“\"](.+?)[,.]?[”\"]", text)
    if quoted:
        return quoted.group(1)
    cleaned = re.sub(r"^\[\d+\]\s*", "", text)
    parts = [part.strip() for part in re.split(r"\.\s+", cleaned) if part.strip()]
    return max(parts[1:3] or parts or [cleaned], key=len)


def _similar(a: str, b: str) -> float:
    norm = lambda value: re.sub(r"[^a-z0-9 ]", "", value.lower())
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def verify_references(entries: list[str], client: httpx.Client | None = None, limit: int = 40) -> list[dict[str, Any]]:
    """Look each reference up on Crossref. Status: verified, likely, not_found or error."""
    owns = client is None
    client = client or httpx.Client(timeout=15, headers=_headers())
    results = []
    try:
        for entry in entries[:limit]:
            entry = entry.strip()
            title = _title_from_reference(entry)
            doi = extract_doi(entry)
            result: dict[str, Any] = {"reference": entry, "title_guess": title, "status": "not_found", "match": None, "confidence": 0}
            try:
                if doi:
                    response = _get(client, f"{CROSSREF_URL}/{doi}")
                    if response.status_code == 200:
                        match = work_to_reference(response.json().get("message", {}))
                        confidence = round(100 * _similar(title, match["title"])) if title else 100
                        result.update(match=match, confidence=max(confidence, 90), status="verified")
                        results.append(result)
                        continue
                response = _get(client, CROSSREF_URL, params={"query.bibliographic": entry[:300], "rows": 3, "select": "DOI,title,author,container-title,issued,published-print,published-online,volume,issue,page,type,publisher"})
                response.raise_for_status()
                items = response.json().get("message", {}).get("items", [])
                best = max(items, key=lambda item: _similar(title, " ".join(item.get("title") or [])), default=None)
                if best:
                    match = work_to_reference(best)
                    confidence = round(100 * _similar(title, match["title"]))
                    result.update(match=match, confidence=confidence, status="verified" if confidence >= 85 else "likely" if confidence >= 65 else "not_found")
            except httpx.HTTPError as exc:
                logger.warning("Crossref lookup failed: %s %s", type(exc).__name__, getattr(getattr(exc, "response", None), "status_code", ""))
                result["status"] = "error"
            results.append(result)
    finally:
        if owns:
            client.close()
    return results
