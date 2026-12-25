import asyncio
import io
import inspect
import json
import logging
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import time
import csv
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from uuid import uuid4
from copy import deepcopy
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import quote

import textstat
from dotenv import load_dotenv
from docx import Document
from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, Response
from google import genai
from google.genai import types
from pydantic import BaseModel
from supabase import Client, create_client
from document_ingest import build_docx, chunk_paragraphs, extract_paragraphs, make_chunk
from pdf_layout import apply_rewrites, extract_blocks, _rewriteable_text
from llm import get_router
from citations import CitationLookupError, lookup_doi, verify_references
from format_checker import check_paper
from paper_report import ai_summary, assign_sections, build_report_pdf, is_heading, next_steps
from similarity import check_similarity
from writing_checks import abstract_check, consistency, figure_table_mentions, grammar_check, missing_citations, readability
from docx_reformat import ReformatError, parse_paper_docx
from collab import LocalReviewStore, SupabaseReviewStore, clean_comment, compare_paragraphs, is_expired, MAX_REVIEW_PARAGRAPHS
from latex_export import build_latex_project
from presentation import PresentationError, build_poster, build_slides, load_paper
from job_store import RecordStore, evict_expired
from paper_builder import (
    ACKNOWLEDGMENT_HEADING,
    CONFERENCE_PRESETS,
    FORMAT_SPECS,
    PaperInputError,
    ReferenceError,
    clean_equations,
    clean_tables,
    add_front_matter_section,
    add_paper_image,
    build_paper_docx,
    format_keywords,
    format_references,
    set_document_columns,
    with_acknowledgment,
)
from rate_limit import RateLimitExceeded, RateLimiter, limiter
import pdf_tools
import pymupdf
from pdf_tools import PdfToolError
from tool_quota import PDF_OPERATION_LABELS, TOOL_LABELS, TOOL_ROUTES, QuotaExceeded, quota, wait_message
from user_directory import directory as user_directory, merge_with_profiles
from plans import FREE, PLANS, PRO, plan_from_metadata, plans as plan_store, to_iso, until_from_metadata, valid_user_id
import billing
from billing import BillingError, payments as payment_log
from usage_stats import is_admin, usage


load_dotenv()

logger = logging.getLogger(__name__)
claim_limiter = RateLimiter()
gemini_api_key = os.environ.get("GEMINI_API_KEY", "")
key_is_placeholder = not gemini_api_key or any(
    marker in gemini_api_key.lower() for marker in ("placeholder", "replace-with", "your-")
)
if key_is_placeholder:
    logger.error("GEMINI_API_KEY is missing or still a placeholder.")

def cors_settings() -> dict[str, Any]:
    configured_origins = os.getenv("ALLOWED_ORIGINS", "")
    allowed_origins = []
    for configured_origin in configured_origins.split(","):
        origin = configured_origin.strip()
        if len(origin) >= 2 and origin[0] == origin[-1] and origin[0] in ("'", '"'):
            origin = origin[1:-1].strip()
        origin = origin.rstrip("/")
        if origin:
            allowed_origins.append(origin)
    if not allowed_origins:
        allowed_origins = ["http://localhost:5173"]

    settings: dict[str, Any] = {"allow_origins": allowed_origins}
    origin_regex = (os.getenv("ALLOWED_ORIGIN_REGEX") or "").strip()
    if origin_regex:
        settings["allow_origin_regex"] = origin_regex
    return settings


_cors_settings = cors_settings()
logger.info(
    "CORS settings: allowed_origins=%s allow_origin_regex_set=%s",
    len(_cors_settings["allow_origins"]),
    bool(_cors_settings.get("allow_origin_regex")),
)

app = FastAPI(title="Humanizer Pro API")
HUMANIZE_JOB_TTL_SECONDS = 30 * 60
_job_store = RecordStore("humanize-jobs")
_draft_store = RecordStore("paper-drafts")
_report_store = RecordStore("paper-reports")
PAPER_REPORT_TTL_SECONDS = 24 * 60 * 60


def _load_persisted_jobs() -> dict[str, dict[str, Any]]:
    """Reload jobs saved before a restart. Jobs that were mid-run cannot resume, so mark them failed."""
    jobs = _job_store.load_all()
    for job_id, job in jobs.items():
        if job.get("status") in {"queued", "running"}:
            job.update(
                status="failed",
                error_code="SERVER_RESTARTED",
                error_message="The server restarted while this job was running. Please start it again.",
                expires_at=time.time() + HUMANIZE_JOB_TTL_SECONDS,
            )
            _job_store.save(job_id, job)
    return jobs


_humanize_jobs: dict[str, dict[str, Any]] = _load_persisted_jobs()
_humanize_jobs_lock = Lock()
_humanize_executor = ThreadPoolExecutor(max_workers=4)


def _persist_job(job_id: str) -> None:
    """Write the current state of one job to disk. Call while holding _humanize_jobs_lock."""
    job = _humanize_jobs.get(job_id)
    if job is not None:
        _job_store.save(job_id, job)


def _evict_expired_jobs() -> None:
    with _humanize_jobs_lock:
        finished = {job_id: job for job_id, job in _humanize_jobs.items() if job.get("status") in {"done", "failed"}}
        for job_id in evict_expired(finished, _job_store):
            _humanize_jobs.pop(job_id, None)


@app.exception_handler(HTTPException)
async def humanize_http_exception_handler(request: Request, exc: HTTPException):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    detail = exc.detail if isinstance(exc.detail, dict) else _error_payload(_failure_code(exc, "request"), str(exc.detail), request_id)
    if "error_code" not in detail:
        detail = _error_payload(_failure_code(exc, "request"), str(exc.detail), request_id)
    logger.error("HTTP failure request_id=%s path=%s status=%s detail=%s", request_id, request.url.path, exc.status_code, exc.detail)
    headers = {**(exc.headers or {}), "X-Request-ID": detail["request_id"]}
    return JSONResponse(status_code=exc.status_code, content=detail, headers=headers)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    logger.exception("Unhandled API failure request_id=%s path=%s", request_id, request.url.path)
    return JSONResponse(
        status_code=500,
        content=        _error_payload("INTERNAL_ERROR", "The server could not complete the request.", request_id),
        headers={"X-Request-ID": request_id},
    )
app.add_middleware(
    CORSMiddleware,
    **_cors_settings,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "Content-Disposition",
        "X-Skipped-Paragraphs",
        "X-Passes-Used",
        "X-Rewritten-Count",
        "X-Skipped-Count",
        "X-Skipped-Reasons",
        "X-Output-Fallback",
        "X-LLM-Provider",
        "X-Request-ID",
        "Retry-After",
        "X-Sections-Found",
        "X-Figures-Found",
        "X-Tables-Found",
    ],
)


@app.middleware("http")
async def count_usage(request: Request, call_next):
    started = time.perf_counter()
    status = 500
    state = request.state  # created here so the endpoint's dependencies share it
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = getattr(route, "path", None)
        if path and path.startswith("/api/") and request.method != "OPTIONS":
            usage.record(f"{request.method} {path}", status, (time.perf_counter() - started) * 1000)
        reservation = getattr(state, "quota_reservation", None)
        if reservation:
            user_id, tool, stamp = reservation
            if status >= 400:
                quota.release(user_id, tool, stamp)
            else:
                user_directory.count_use(user_id)

BATCH_CHAR_LIMIT = 12000
SCORING_BATCH_SIZE = 7
MAX_GEMINI_CALLS_PER_REQUEST = 100
FLAG_THRESHOLD = 40
AI_MIN = 60
HUMAN_MAX = 40
REPORT_DISCLAIMER = "Scores are approximate style-based estimates, not certified AI detection, and are not proof of how a document was written."
MAX_HUMANIZE_UPLOAD_BYTES = 25 * 1024 * 1024


def _failure_code(exc: Exception, step: str) -> str:
    if isinstance(exc, (KeyError, TypeError, AttributeError)):
        return "INTERNAL_ERROR"
    detail = str(getattr(exc, "detail", exc)).lower()
    status = getattr(exc, "status_code", None)
    if "rate" in detail or status == 429:
        return "LLM_RATE_LIMIT"
    if status == 503 or "no configured llm provider" in detail or "gemini" in detail and ("unavailable" in detail or "not configured" in detail):
        return "LLM_UNAVAILABLE"
    if "invalid json" in detail or "unexpected response" in detail or "missing" in detail:
        return "LLM_BAD_OUTPUT"
    if "no document chunks could be rewritten" in detail:
        return "ALL_REWRITES_REJECTED"
    if step == "convert":
        return "CONVERSION_FAILED"
    if step == "write-back":
        return "PDF_EDIT_FAILED"
    if isinstance(exc, TimeoutError) or status == 504:
        return "TIMEOUT"
    return "UNKNOWN"


def _error_payload(code: str, message: str, request_id: str) -> dict[str, str]:
    return {"error_code": code, "message": message, "request_id": request_id}


def _safe_failure_message(code: str, detail: str) -> str:
    messages = {
        "LLM_RATE_LIMIT": "The AI service is busy. Please retry in a minute.",
        "LLM_UNAVAILABLE": "The AI service is unavailable. Please try again later.",
        "LLM_BAD_OUTPUT": "The AI service returned an unusable response.",
        "ALL_REWRITES_REJECTED": "No rewrite passed the quality checks.",
        "PDF_EDIT_FAILED": "The PDF could not be edited in place.",
        "CONVERSION_FAILED": "The requested document conversion failed.",
        "FILE_TOO_LARGE": "The uploaded file is too large.",
        "TIMEOUT": "Humanization timed out.",
    }
    if code == "ALL_REWRITES_REJECTED":
        reasons = re.findall(r"\b(?:NUMBER_MISMATCH|CITATION_MISMATCH|LENGTH_RATIO|SENTENCE_COUNT|DOES_NOT_FIT|EMPTY|SAME_AS_ORIGINAL|LLM_RATE_LIMIT|LLM_UNAVAILABLE)\b", detail)
        suffix = f" Top rejection reasons: {', '.join(dict.fromkeys(reasons))}." if reasons else ""
        return f"No rewrite passed the quality checks.{suffix}"
    return messages.get(code, detail if code == "UNKNOWN" and detail else "Humanization failed. Please try again.")
PAPER_DRAFT_TTL_SECONDS = 30 * 60
PAPER_DRAFTS: dict[str, dict[str, Any]] = _draft_store.load_all()
DOCUMENTS_BUCKET = "user-documents"
DOCUMENT_SIGNED_URL_TTL_SECONDS = 5 * 60
SUPPORTED_DOCUMENT_FORMATS = {".docx", ".pdf", ".txt"}
DOCUMENT_TYPES = {
    "journal_article",
    "conference_paper",
    "thesis",
    "general_academic",
    "business_report",
    "other",
}
DOCUMENT_TYPE_DEFAULT_STYLES = {
    "journal_article": "academic",
    "conference_paper": "academic",
    "thesis": "academic",
    "business_report": "formal",
    "general_academic": "academic",
    "other": "academic",
}
STYLE_PROMPTS = {
    "casual": "Use a clear, natural, conversational style while preserving the original meaning and facts.",
    "formal": "Use polished, professional language while preserving the original meaning and facts.",
    "academic": (
        "Keep terminology, technical nouns, claims, and citation placeholder tokens exact. Only vary "
        "sentence rhythm and structure to reduce uniform AI-typical phrasing; preserve the precise meaning."
    ),
}
CITATION_PATTERN = re.compile(
    r"\([A-Z][A-Za-z]+(?:\s+et al\.|\s+(?:&|and)\s+[A-Z][A-Za-z]+)?[,]?\s+\d{4}[a-z]?\)|\[\d+\]"
)
# Gemini 1.5 Flash is retired; Flash-Lite is current and returned successfully in local API testing.
GEMINI_MODEL = "gemini-3.5-flash-lite"


@lru_cache(maxsize=1)
def _get_supabase_client(supabase_url: str, supabase_anon_key: str) -> Client:
    return create_client(supabase_url, supabase_anon_key)


@lru_cache(maxsize=1)
def _get_supabase_admin_client(supabase_url: str, service_role_key: str) -> Client:
    return create_client(supabase_url, service_role_key)


HISTORY_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "zip": "application/zip",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _record_document_history(
    *,
    user_id: str,
    title: str,
    doc_type: str,
    publisher_format: str | None,
    style: str | None,
    file_format: str,
    file_bytes: bytes,
) -> None:
    supabase_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not service_role_key:
        logger.error("Document history was not saved because Supabase service-role configuration is missing.")
        return

    storage_path = f"{user_id}/{uuid4()}.{file_format}"
    client = None
    try:
        client = _get_supabase_admin_client(supabase_url, service_role_key)
        client.storage.from_(DOCUMENTS_BUCKET).upload(
            storage_path,
            file_bytes,
            {"content-type": HISTORY_CONTENT_TYPES.get(file_format, "application/octet-stream")},
        )
        client.table("documents").insert(
            {
                "user_id": user_id,
                "title": title,
                "doc_type": doc_type,
                "publisher_format": publisher_format,
                "style": style,
                "storage_path": storage_path,
                "file_format": file_format,
            }
        ).execute()
    except Exception:
        logger.exception("Unable to save document history for user %s; continuing without history.", user_id)
        if client is not None:
            try:
                client.storage.from_(DOCUMENTS_BUCKET).remove([storage_path])
            except Exception:
                logger.exception("Unable to clean up untracked history object %s.", storage_path)


@lru_cache(maxsize=1)
def _get_gemini_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def _use_llm_router() -> bool:
    return os.getenv("GEMINI_API_KEY", "") != "test"


def _routed_json(task: str, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048, call_budget: dict[str, int] | None = None) -> str:
    text, provider = get_router(client_factory=_get_gemini_client).generate_json(
        task, prompt, schema=schema, max_output_tokens=max_output_tokens
    )
    if call_budget is not None:
        call_budget["provider"] = provider
    return text


def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, str | None]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="A valid Bearer access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="A valid Bearer access token is required.")

    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_anon_key = os.environ.get("SUPABASE_ANON_KEY")
    if not supabase_url or not supabase_anon_key:
        raise HTTPException(status_code=503, detail="Supabase authentication is not configured.")

    try:
        response = _get_supabase_client(supabase_url, supabase_anon_key).auth.get_user(token)
    except Exception as exc:
        status_code = getattr(exc, "status", None)
        try:
            status_code = int(status_code) if status_code is not None else None
        except (TypeError, ValueError):
            status_code = None
        if status_code is not None and 400 <= status_code < 500:
            raise HTTPException(
                status_code=401,
                detail="The access token is invalid or expired.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        raise HTTPException(status_code=503, detail="Supabase token verification is unavailable.") from exc

    user = response.user if response is not None else None
    if not user or not user.id:
        raise HTTPException(status_code=401, detail="The access token has no valid user.")
    usage.note_user(str(user.id))
    metadata = getattr(user, "user_metadata", None) or {}
    name = str(metadata.get("full_name") or "").strip()[:120] if isinstance(metadata, dict) else ""
    role = str(metadata.get("role") or "").strip()[:40] if isinstance(metadata, dict) else ""
    try:
        user_directory.note(str(user.id), name=name, role=role)
    except Exception:
        logger.exception("Unable to update the user directory.")
    app_metadata = getattr(user, "app_metadata", None)
    remote_plan = plan_from_metadata(app_metadata)
    if remote_plan is not None:
        until = until_from_metadata(app_metadata)
        stored = app_metadata.get("plan") if isinstance(app_metadata, dict) else remote_plan
        try:
            plan_store.remember(str(user.id), stored, until)
        except Exception:
            logger.exception("Unable to cache the user's plan.")
        plan = remote_plan
    else:
        plan = plan_store.get(str(user.id))
    return {"id": str(user.id), "email": user.email, "name": name, "plan": plan}


def _plan_of(current_user: dict[str, str | None]) -> str:
    return current_user.get("plan") or plan_store.get(str(current_user.get("id") or ""))


def _has_unlimited_use(current_user: dict[str, str | None]) -> bool:
    """Admins and Pro users have no hourly tool limit."""
    return is_admin(current_user.get("email")) or _plan_of(current_user) == PRO


def rate_limited_user(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, str | None]:
    """Authenticated user, limited to RATE_LIMIT_PER_MINUTE / RATE_LIMIT_PER_DAY AI-backed requests."""
    try:
        limiter.check(str(current_user["id"]))
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=_error_payload(
                "RATE_LIMITED",
                f"Too many requests. Please wait {exc.retry_after} seconds and try again."
                if exc.window == "minute" else "You have reached today's request limit. Please try again tomorrow.",
                str(uuid4()),
            ),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    return current_user


def _tool_for_request(request: Request) -> tuple[str, str] | None:
    route = request.scope.get("route")
    path = getattr(route, "path", "")
    if path == "/api/pdf/{operation}":
        operation = request.path_params.get("operation", "")
        if operation in PDF_OPERATION_LABELS:
            return f"pdf-{operation}", PDF_OPERATION_LABELS[operation]
        return None
    return TOOL_ROUTES.get(f"{request.method} {path}")


def _free_followup_analysis(request: Request, user_id: str) -> bool:
    """The re-check that runs right after a humanize job finishes doesn't cost an Analyze use."""
    job_id = request.query_params.get("after_job", "")
    if not job_id:
        return False
    with _humanize_jobs_lock:
        job = _humanize_jobs.get(job_id)
        if not job or job.get("user_id") != user_id or job.get("status") != "completed" or job.get("followup_used"):
            return False
        job["followup_used"] = True
    return True


def tool_quota_guard(request: Request, current_user: dict[str, str | None] = Depends(get_current_user)) -> None:
    """Each user can use each tool TOOL_LIMIT_PER_HOUR times an hour (3 by default). Admins and Pro users are not limited."""
    tool = _tool_for_request(request)
    if tool is None or _has_unlimited_use(current_user):
        return
    user_id = str(current_user["id"])
    key, label = tool
    if key == "analyze" and _free_followup_analysis(request, user_id):
        return
    try:
        stamp = quota.reserve(user_id, key)
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=_error_payload("TOOL_LIMIT", wait_message(label, exc.limit, exc.retry_after), str(uuid4())),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    request.state.quota_reservation = (user_id, key, stamp)


def heuristic_score(text: str) -> int:
    """Return a weak style-based signal; it is not a measure of authorship."""
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
    sentence_lengths = [textstat.lexicon_count(sentence, removepunct=True) for sentence in sentences]
    average_length = textstat.words_per_sentence(text) if hasattr(textstat, "words_per_sentence") else textstat.avg_sentence_length(text)

    if len(sentence_lengths) > 1:
        mean_length = statistics.mean(sentence_lengths)
        coefficient_of_variation = statistics.pstdev(sentence_lengths) / mean_length if mean_length else 0
        variability_signal = 1 - min(coefficient_of_variation, 1)
    else:
        variability_signal = 0.5

    length_signal = min(average_length, 40) / 40
    score = 50 + (variability_signal - 0.5) * 40 + (length_signal - 0.5) * 10
    return round(max(0, min(100, score)))


def _build_batches(paragraphs: list[dict[str, str | int]]) -> list[list[dict[str, str | int]]]:
    batches = []
    current_batch = []
    current_length = 0

    for paragraph in paragraphs:
        entry_length = len(f"[{paragraph['index']}] {paragraph['text']}")
        if current_batch and (
            len(current_batch) >= SCORING_BATCH_SIZE
            or current_length + entry_length + 1 > BATCH_CHAR_LIMIT
        ):
            batches.append(current_batch)
            current_batch = []
            current_length = 0
        current_batch.append(paragraph)
        current_length += entry_length + 1

    if current_batch:
        batches.append(current_batch)
    return batches


def _fallback_document_type() -> dict[str, str]:
    return {
        "doc_type": "general_academic",
        "justification": "Automatic classification unavailable",
    }


def _parse_document_type(response_text: str) -> dict[str, str]:
    cleaned = response_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()

    try:
        classification = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        logger.error(
            "Gemini document-type response was not valid JSON (%s): raw response=%r",
            type(exc).__name__,
            response_text,
        )
        return _fallback_document_type()

    if not isinstance(classification, dict):
        logger.error("Gemini document-type response had an unexpected JSON shape: raw response=%r", response_text)
        return _fallback_document_type()
    doc_type = classification.get("doc_type")
    justification = classification.get("justification")
    if (
        not isinstance(doc_type, str)
        or doc_type not in DOCUMENT_TYPES
        or not isinstance(justification, str)
        or not justification.strip()
    ):
        logger.error("Gemini document-type response had invalid fields: raw response=%r", response_text)
        return _fallback_document_type()
    return {"doc_type": doc_type, "justification": justification.strip()}


def _gemini_document_type(paragraphs: list[dict[str, str | int]]) -> dict[str, str]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key and not _use_llm_router():
        logger.error("GEMINI_API_KEY is not configured; using fallback document type.")
        return _fallback_document_type()

    document_sample = "\n".join(
        f"[{paragraph['index']}] {paragraph['text']}" for paragraph in paragraphs[:10]
    )[:BATCH_CHAR_LIMIT]
    prompt = (
        "Classify this document from its opening paragraphs. Choose exactly one label from "
        "journal_article, conference_paper, thesis, general_academic, business_report, or other. "
        "Return only JSON with keys doc_type and justification; justification must be one sentence.\n\n"
        f"Opening paragraphs:\n{document_sample}"
    )
    try:
        if _use_llm_router():
            response_text = _routed_json("classification", prompt)
        else:
            client = _get_gemini_client(api_key)
            response_text = client.models.generate_content(model=GEMINI_MODEL, contents=prompt).text or ""
    except Exception as exc:
        logger.exception("Gemini document-type generate_content failed (%s): %s", type(exc).__name__, exc)
        return _fallback_document_type()
    return _parse_document_type(response_text)


def _split_sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", text.strip()) if sentence.strip()]


def _parse_judgments(
    response_text: str,
    expected_indices: set[int],
    sentences_by_index: dict[int, list[str]],
) -> dict[int, dict[str, Any]]:
    cleaned = response_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)

    try:
        judgments = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="Gemini returned invalid JSON.") from exc

    if isinstance(judgments, dict):
        judgments = judgments.get("paragraphs")
    if not isinstance(judgments, list):
        raise HTTPException(status_code=502, detail="Gemini returned an unexpected response format.")

    parsed = {}
    for judgment in judgments:
        if not isinstance(judgment, dict):
            continue
        try:
            index = int(judgment["index"])
            score = int(judgment["score"])
        except (KeyError, TypeError, ValueError):
            continue
        reason = judgment.get("reason")
        if index in expected_indices and isinstance(reason, str) and reason.strip():
            if index in parsed:
                raise HTTPException(status_code=502, detail="Gemini returned duplicate paragraph judgments.")
            flagged_sentences = []
            raw_flags = judgment.get("flagged_sentences", [])
            if isinstance(raw_flags, list):
                for flag in raw_flags:
                    if not isinstance(flag, dict):
                        continue
                    try:
                        sentence_index = int(flag["sentence_index"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    flag_reason = flag.get("reason")
                    sentences = sentences_by_index[index]
                    if (
                        0 <= sentence_index < len(sentences)
                        and isinstance(flag_reason, str)
                        and flag_reason.strip()
                    ):
                        flagged_sentences.append(
                            {
                                "sentence_index": sentence_index,
                                "text": sentences[sentence_index],
                                "reason": flag_reason.strip(),
                            }
                        )
            parsed[index] = {
                "score": max(0, min(100, score)),
                "reason": reason.strip(),
                "flagged_sentences": flagged_sentences,
            }

    if parsed.keys() != expected_indices:
        raise HTTPException(status_code=502, detail="Gemini did not return a judgment for every paragraph.")
    return parsed


def _gemini_judgments(
    paragraphs: list[dict[str, str | int]],
    call_budget: dict[str, int] | None = None,
    task: str = "scoring",
) -> dict[int, dict[str, Any]]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key and not _use_llm_router():
        logger.error("GEMINI_API_KEY is not configured; using heuristic-only paragraph scores.")
        return _heuristic_judgments(paragraphs)

    judgments = {}

    for batch in _build_batches(paragraphs):
        if call_budget is not None and call_budget["used"] >= MAX_GEMINI_CALLS_PER_REQUEST:
            logger.error("Gemini call limit reached while scoring paragraphs.")
            judgments.update(_heuristic_judgments(batch))
            continue
        sentences_by_index = {
            int(paragraph["index"]): _split_sentences(str(paragraph["text"]))
            for paragraph in batch
        }
        numbered_paragraphs = "\n".join(f"[{paragraph['index']}] {paragraph['text']}" for paragraph in batch)
        prompt = (
            "Score each numbered paragraph from 0 to 100 for how likely its writing style reads as "
            "AI-generated rather than human-written. This is a subjective style judgment, not proof "
            "of authorship. Use this rubric: generic transitions, uniform sentence rhythm, balanced "
            "triads, over-smooth hedging, lack of concrete specifics or personal voice, and formulaic "
            "structure. Give a concise one-sentence reason. Also identify the most AI-typical sentences "
            "using zero-based sentence indices and a brief reason. Preserve every paragraph index. "
            "Return only the JSON array shaped as "
            '{"index": 0, "score": 50, "reason": "One sentence.", "flagged_sentences": '
            '[{"sentence_index": 0, "reason": "Why this sentence stands out."}]}\n\n'
            f"Paragraphs:\n{numbered_paragraphs}"
        )
        response_text = ""
        batch_judgments = None
        for attempt in range(3):
            if call_budget is not None and call_budget["used"] >= MAX_GEMINI_CALLS_PER_REQUEST:
                break
            try:
                if call_budget is not None:
                    call_budget["used"] += 1
                if _use_llm_router():
                    response_text = _routed_json(
                        task,
                        prompt,
                        schema=types.Schema(
                            type="ARRAY",
                            items=types.Schema(
                                type="OBJECT",
                                properties={
                                    "index": types.Schema(type="INTEGER"),
                                    "score": types.Schema(type="INTEGER"),
                                    "reason": types.Schema(type="STRING"),
                                    "flagged_sentences": types.Schema(type="ARRAY"),
                                },
                                required=["index", "score", "reason", "flagged_sentences"],
                            ),
                        ),
                        max_output_tokens=2048,
                        call_budget=call_budget,
                    )
                    batch_judgments = _parse_judgments(
                        response_text,
                        {int(paragraph["index"]) for paragraph in batch},
                        sentences_by_index,
                    )
                    break
                client = _get_gemini_client(api_key)
                response = client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0,
                        response_mime_type="application/json",
                        response_schema=types.Schema(
                            type="ARRAY",
                            items=types.Schema(
                                type="OBJECT",
                                properties={
                                    "index": types.Schema(type="INTEGER"),
                                    "score": types.Schema(type="INTEGER"),
                                    "reason": types.Schema(type="STRING"),
                                    "flagged_sentences": types.Schema(
                                        type="ARRAY",
                                        items=types.Schema(
                                            type="OBJECT",
                                            properties={
                                                "sentence_index": types.Schema(type="INTEGER"),
                                                "reason": types.Schema(type="STRING"),
                                            },
                                            required=["sentence_index", "reason"],
                                        ),
                                    ),
                                },
                                required=["index", "score", "reason", "flagged_sentences"],
                            ),
                        ),
                    ),
                )
                response_text = response.text or ""
                batch_judgments = _parse_judgments(
                    response_text,
                    {int(paragraph["index"]) for paragraph in batch},
                    sentences_by_index,
                )
                break
            except Exception as exc:
                logger.error(
                    "Gemini paragraph judgment failed for batch (attempt %s/3, %s): %s",
                    attempt + 1,
                    type(exc).__name__,
                    exc,
                )
                status = getattr(exc, "status_code", getattr(exc, "status", None))
                if status in (429, 503) and attempt < 2:
                    time.sleep(2 ** attempt)
        if batch_judgments is None:
            logger.error("Gemini scoring failed after retry; using heuristic-only scores for batch.")
            batch_judgments = _heuristic_judgments(batch)
            for judgment in batch_judgments.values():
                judgment["llm_score"] = None
                judgment["source"] = "heuristic_only"
        else:
            for judgment in batch_judgments.values():
                judgment["llm_score"] = judgment["score"]
                judgment["source"] = "llm+heuristic"
        judgments.update(batch_judgments)

    return judgments


def _heuristic_judgments(paragraphs: list[dict[str, str | int]]) -> dict[int, dict[str, Any]]:
    judgments = {}
    for paragraph in paragraphs:
        score = paragraph.get("heuristic_score")
        if score is None:
            score = heuristic_score(str(paragraph["text"]))
        judgments[int(paragraph["index"])] = {
            "score": max(0, min(100, int(score))),
            "llm_score": None,
            "source": "heuristic_only",
            "reason": "Gemini scoring unavailable; using heuristic estimate only.",
            "flagged_sentences": [],
        }
    return judgments


def _parse_rewrites(response_text: str) -> dict[int, str]:
    cleaned = response_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)

    try:
        rewrites = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        logger.error("Gemini rewrite response was invalid JSON: %s", exc)
        return {}

    if isinstance(rewrites, dict):
        rewrites = rewrites.get("paragraphs")
    if not isinstance(rewrites, list):
        logger.error("Gemini rewrite response had an unexpected shape.")
        return {}

    parsed = {}
    for rewrite in rewrites:
        if not isinstance(rewrite, dict):
            continue
        try:
            index = int(rewrite["id"])
        except (KeyError, TypeError, ValueError):
            continue
        text = rewrite.get("text")
        if isinstance(text, str) and text.strip() and index not in parsed:
            parsed[index] = text
    return parsed


def _rewrite_batches(paragraphs: list[dict[str, str | int]]) -> list[list[dict[str, str | int]]]:
    batches = []
    current = []
    word_count = 0
    for paragraph in paragraphs:
        paragraph_words = len(str(paragraph["text"]).split())
        if current and (len(current) >= 5 or word_count + paragraph_words > 1500):
            batches.append(current)
            current = []
            word_count = 0
        current.append(paragraph)
        word_count += paragraph_words
    if current:
        batches.append(current)
    return batches


def _rewrite_matches_original(original: str, rewritten: str) -> tuple[bool, str, str]:
    if not rewritten.strip():
        return False, "EMPTY", ""
    original_length = len(original)
    ratio = len(rewritten) / original_length if original_length else 0
    if original_length and not 0.65 <= ratio <= 1.5:
        return False, "LENGTH_RATIO", f"{ratio:.3f}"
    original_placeholders = re.findall(r"__(?:CITE|FACT)_[A-Z0-9_]+__", original)
    rewritten_placeholders = re.findall(r"__(?:CITE|FACT)_[A-Z0-9_]+__", rewritten)
    if not original_placeholders and _normalized_factual_tokens(original) != _normalized_factual_tokens(rewritten):
        return False, "NUMBER_MISMATCH", "normalized factual tokens"
    if sorted(original_placeholders) != sorted(rewritten_placeholders):
        missing = sorted(set(original_placeholders) - set(rewritten_placeholders))
        extra = sorted(set(rewritten_placeholders) - set(original_placeholders))
        return False, "NUMBER_MISMATCH" if any("FACT" in token for token in missing + extra) else "CITATION_MISMATCH", ", ".join(missing or extra)
    original_sentences = len(re.findall(r"(?<=[.!?])\s+", original))
    rewritten_sentences = len(re.findall(r"(?<=[.!?])\s+", rewritten))
    if abs(original_sentences - rewritten_sentences) > 2:
        return False, "SENTENCE_COUNT", f"{original_sentences}->{rewritten_sentences}"
    if rewritten.strip() == original.strip():
        return False, "SAME_AS_ORIGINAL", ""
    return True, "", ""


_FACT_TOKEN_PATTERNS = (
    re.compile(r"https?://[^\s]+", re.IGNORECASE),
    re.compile(r"\[[0-9]+(?:\s*[-,]\s*[0-9]+)*\]"),
    re.compile(
        r"(?<![\w])\d[\d,]*(?:\.\d+)?(?:\s*(?:%|[A-Za-zµμ]+(?:/[A-Za-zµμ]+)?))?"
        r"(?:\s*(?:to|-|–|—)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:%|[A-Za-zµμ]+(?:/[A-Za-zµμ]+)?))?)?"
    ),
    re.compile(r"(?<![\w])[A-Z]{2,}(?:[-/][A-Z0-9]+)*(?![\w])"),
)


def _normalized_factual_tokens(text: str) -> list[str]:
    tokens = []
    for pattern in _FACT_TOKEN_PATTERNS:
        tokens.extend(pattern.findall(text))
    return sorted(re.sub(r"[\s,]", "", token) for token in tokens)


def _protect_factual_tokens(text: str) -> tuple[str, dict[str, str]]:
    protected = text
    replacements: dict[str, str] = {}
    spans: list[tuple[int, int, str]] = []
    for pattern in _FACT_TOKEN_PATTERNS:
        for match in pattern.finditer(text):
            if any(start < match.end() and match.start() < end for start, end, _ in spans):
                continue
            spans.append((match.start(), match.end(), match.group(0)))
    spans.sort()
    for number, (start, end, value) in enumerate(spans):
        category = "CITE" if value.startswith("[") else "FACT"
        token = f"__{category}_N{number}__"
        replacements[token] = value
    for start, end, value in reversed(spans):
        number = next(index for index, item in enumerate(spans) if item[0] == start and item[1] == end)
        category = "CITE" if value.startswith("[") else "FACT"
        protected = protected[:start] + f"__{category}_N{number}__" + protected[end:]
    return protected, replacements


def _restore_factual_tokens(text: str, replacements: dict[str, str]) -> str | None:
    if any(text.count(token) != 1 for token in replacements):
        return None
    restored = text
    for token, value in replacements.items():
        restored = restored.replace(token, value)
    return restored


def _gemini_rewrites(
    paragraphs: list[dict[str, str | int]],
    style: str,
    call_budget: dict[str, int] | None = None,
    pdf_mode: bool = False,
    rejection_log: list[dict[str, Any]] | None = None,
) -> dict[int, str]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key and not _use_llm_router():
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY is not configured.")

    client = _get_gemini_client(api_key) if api_key else None
    rewrites = {}

    for batch in _rewrite_batches(paragraphs):
        if call_budget is not None and call_budget["used"] >= MAX_GEMINI_CALLS_PER_REQUEST:
            logger.error("Gemini call limit reached while rewriting paragraphs.")
            break
        masked_maps = {}
        masked_text_by_index = {}
        masked_batch = []
        for paragraph in batch:
            masked_text, replacements = _protect_factual_tokens(str(paragraph["text"]))
            masked_maps[int(paragraph["index"])] = replacements
            masked_text_by_index[int(paragraph["index"])] = masked_text
            masked_batch.append({**paragraph, "text": masked_text})
        numbered_paragraphs = "\n".join(f"[id={paragraph['index']}] {paragraph['text']}" for paragraph in masked_batch)
        prompt = (
            f"Rewrite each numbered chunk in a {style} style. {STYLE_PROMPTS[style]} "
            "Preserve the meaning, every number, unit, technical term, proper noun, and citation "
            "placeholder exactly. Vary sentence length and structure, avoid stock AI transition "
            "phrases, and never add claims or facts. Keep each paragraph's original language and factual content. Citation placeholders such as "
            "__CITE_N1__ and fact placeholders such as __FACT_N2__ are protected tokens: preserve every placeholder exactly as provided; do not "
            "translate, reformat, remove, or alter them. Return only a JSON array of objects shaped as "
            '{"id": 0, "text": "Rewritten chunk."}. The id must match the supplied id exactly.\n\n'
            + (
                f"For PDF layout blocks, keep the replacement at most 95% of the original length. "
                "Keep it within plus or minus two sentences of the original. Preserve numbers, "
                "units, citations such as [1], proper nouns, and technical terms exactly.\n\n"
                if pdf_mode else ""
            )
            + f"Paragraphs:\n{numbered_paragraphs}"
        )
        feedback: dict[int, str] = {}
        pending = batch
        for recovery_attempt in range(3):
            if not pending:
                break
            if recovery_attempt == 2 and len(pending) > 1:
                sub_batches = [[paragraph] for paragraph in pending]
            else:
                midpoint = max(1, len(pending) // 2)
                sub_batches = [pending] if recovery_attempt == 0 else [pending[:midpoint], pending[midpoint:]]
            next_pending = []
            for sub_batch in sub_batches:
                if not sub_batch:
                    continue
                sub_prompt = prompt if sub_batch == batch else (
                    prompt.split("Paragraphs:\n", 1)[0]
                    + "".join(f"Previous rejection for id={p['index']}: {feedback.get(int(p['index']), '')}. Keep all protected tokens exactly.\n" for p in sub_batch if feedback.get(int(p['index'])))
                    + "Paragraphs:\n"
                    + "\n".join(f"[id={p['index']}] {masked_text_by_index[int(p['index'])]}" for p in sub_batch)
                )
                response = None
                for attempt in range(3):
                    if call_budget is not None and call_budget["used"] >= MAX_GEMINI_CALLS_PER_REQUEST:
                        break
                    try:
                        if call_budget is not None:
                            call_budget["used"] += 1
                        if _use_llm_router():
                            response_text = _routed_json(
                                "rewrite",
                                sub_prompt,
                                schema=types.Schema(
                                    type="ARRAY",
                                    items=types.Schema(
                                        type="OBJECT",
                                        properties={
                                            "id": types.Schema(type="INTEGER"),
                                            "text": types.Schema(type="STRING"),
                                        },
                                        required=["id", "text"],
                                    ),
                                ),
                                max_output_tokens=max(2048, int(sum(len(str(p["text"]).split()) for p in sub_batch) * 2.5) + 512),
                                call_budget=call_budget,
                            )
                            response = type("RoutedResponse", (), {"text": response_text, "candidates": []})()
                            break
                        response = client.models.generate_content(
                            model=GEMINI_MODEL,
                            contents=sub_prompt,
                            config=types.GenerateContentConfig(
                                temperature=0,
                                max_output_tokens=max(2048, int(sum(len(str(p["text"]).split()) for p in sub_batch) * 2.5) + 512),
                                response_mime_type="application/json",
                                response_schema=types.Schema(
                                    type="ARRAY",
                                    items=types.Schema(
                                        type="OBJECT",
                                        properties={
                                            "id": types.Schema(type="INTEGER"),
                                            "text": types.Schema(type="STRING"),
                                        },
                                        required=["id", "text"],
                                    ),
                                ),
                            ),
                        )
                        break
                    except Exception as exc:
                        status = getattr(exc, "status_code", getattr(exc, "status", None))
                        if status in (429, 503) and attempt < 2:
                            time.sleep(2 ** attempt)
                            continue
                        logger.error("Gemini rewrite batch failed (%s): %s", type(exc).__name__, exc)
                        if rejection_log is not None:
                            reason = "LLM_RATE_LIMIT" if status == 429 else "LLM_UNAVAILABLE" if status == 503 else "LLM_BAD_OUTPUT"
                            rejection_log.extend({"chunk_id": int(item["index"]), "reason": reason, "detail": str(exc)} for item in sub_batch)
                        response = None
                        break
                if response is None:
                    next_pending.extend(sub_batch)
                    continue
                finish_reason = getattr(response.candidates[0], "finish_reason", None) if response.candidates else None
                logger.info("Gemini rewrite batch ids=%s finish_reason=%s", [p["index"] for p in sub_batch], finish_reason)
                returned = _parse_rewrites(response.text or "")
                accepted = {}
                for paragraph in sub_batch:
                    index = int(paragraph["index"])
                    text = returned.get(index)
                    valid = False
                    reason = "EMPTY"
                    detail = ""
                    restored = None
                    if isinstance(text, str):
                        valid, reason, detail = _rewrite_matches_original(
                            next(item["text"] for item in masked_batch if int(item["index"]) == index),
                            text,
                        )
                        if valid:
                            restored = _restore_factual_tokens(text, masked_maps[index])
                            if restored is None:
                                valid, reason, detail = False, "NUMBER_MISMATCH", "protected token count"
                    if valid and restored is not None:
                        accepted[index] = restored
                    else:
                        feedback[index] = f"{reason} {detail}".strip()
                        if rejection_log is not None:
                            rejection_log.append({"chunk_id": index, "reason": reason, "detail": detail})
                        logger.error("Humanize rejected chunk %s reason=%s detail=%s", index, reason, detail)
                        next_pending.append(paragraph)
                is_truncated = str(finish_reason).upper().endswith("MAX_TOKENS")
                if is_truncated and len(sub_batch) > 1:
                    for index in accepted:
                        rewrites.pop(index, None)
                    next_pending.extend(sub_batch)
                else:
                    rewrites.update(accepted)
            pending_ids = {
                int(paragraph["index"])
                for paragraph in next_pending
                if int(paragraph["index"]) not in rewrites
            }
            pending = [
                paragraph for paragraph in batch
                if int(paragraph["index"]) in pending_ids
            ]

    return rewrites


def _parse_paper_plan(response_text: str, spec: dict[str, Any]) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text.strip(), flags=re.IGNORECASE).strip()
    try:
        plan = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        logger.error("Gemini paper plan was not valid JSON: raw response=%r", response_text)
        raise HTTPException(status_code=502, detail="Gemini returned an invalid paper structure.") from exc
    if not isinstance(plan, dict) or not isinstance(plan.get("sections"), list):
        raise HTTPException(status_code=502, detail="Gemini returned an invalid paper structure.")

    sections_by_heading = {
        str(section.get("heading")): str(section.get("content", ""))
        for section in plan["sections"]
        if isinstance(section, dict) and section.get("heading")
    }
    sections = [
        {"heading": heading, "content": sections_by_heading.get(heading, "")}
        for heading in spec["sections"]
    ]
    return {"sections": sections}


def _gemini_paper_plan(raw_content: str, spec: dict[str, Any], target_pages: int) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key and not _use_llm_router():
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY is not configured.")
    target_words = target_pages * spec["words_per_page"]
    # Words per page is an approximation, not an exact page guarantee; actual pagination depends on Word layout.
    prompt = (
        "Structure and format the student's existing project content into a paper draft. Do not invent "
        "research findings, data, results, claims, or citations. Preserve the student's facts and only "
        "reorganize them into the exact requested headings. Use a third-person academic register. "
        f"Aim for approximately {target_words} words across the abstract and body, distributed naturally "
        f"to plausibly fill {target_pages} pages in this format. "
        f"Publisher specification: {json.dumps(spec, ensure_ascii=True)}\n"
        "Do not create, rewrite, or populate References entries; references are supplied separately by the "
        "user and will be inserted exactly as entered. Use citation placeholders only where the student's "
        "content references a source; otherwise use [citation needed]. Do not suggest image placement or "
        "generate figure captions; image placement and captions are supplied directly by the user.\n"
        "Return only JSON shaped as {\"sections\":[{\"heading\":\"exact heading\",\"content\":\"text with paragraphs separated by blank lines\"}]}.\n\n"
        f"Student title/content:\n{raw_content}"
    )
    try:
        if _use_llm_router():
            response_text = _routed_json("paper", prompt)
        else:
            response_text = _get_gemini_client(api_key).models.generate_content(model=GEMINI_MODEL, contents=prompt).text or ""
    except Exception as exc:
        logger.exception("Gemini paper planning failed (%s): %s", type(exc).__name__, exc)
        raise HTTPException(status_code=502, detail="Gemini paper structuring failed.") from exc
    return _parse_paper_plan(response_text, spec)


_set_document_columns = set_document_columns


def _paper_paragraph_is_structural(text: str) -> bool:
    return bool(re.search(r"^(?:Fig(?:ure)?\.?\s*\d+\.|.*\bFig(?:ure)?\.?\s*\d+\b)", text.strip(), re.IGNORECASE))


def _humanize_paper_sections(sections: list[dict[str, str]], style: str) -> None:
    candidates = []
    references = {}
    index = 0
    for section in sections:
        if section["heading"].strip().lower() in {"references", ACKNOWLEDGMENT_HEADING.lower()}:
            section["_blocks"] = [section["content"]] if section["content"] else []
            continue
        content_blocks = [block.strip() for block in re.split(r"\n\s*\n", section["content"]) if block.strip()]
        rewritten_blocks = []
        for block in content_blocks:
            if _paper_paragraph_is_structural(block):
                rewritten_blocks.append(block)
                continue
            protected, citations = _protect_citations(block)
            candidates.append({"index": index, "text": protected})
            references[index] = citations
            rewritten_blocks.append(index)
            index += 1
        section["_blocks"] = rewritten_blocks

    rewrites = _gemini_rewrites(candidates, style) if candidates else {}
    for section in sections:
        rendered = []
        for block in section.pop("_blocks", []):
            if not isinstance(block, int):
                rendered.append(block)
                continue
            text = rewrites.get(block, candidates[block]["text"])
            citations = references[block]
            if any(text.count(token) != 1 for token in citations):
                rendered.append(candidates[block]["text"])
                continue
            for token, citation in citations.items():
                text = text.replace(token, citation)
            rendered.append(text)
        section["content"] = "\n\n".join(rendered)


_add_paper_image = add_paper_image
_add_full_width_paper_section = add_front_matter_section
_build_paper_docx = build_paper_docx


def _plain_prose_paragraph(paragraph) -> bool:
    """Only replace plain text runs that share formatting. Preserve fields, math and drawings."""
    from docx.oxml.ns import qn

    if any(child.tag not in {qn("w:pPr"), qn("w:r")} for child in paragraph._p):
        return False
    formatting = set()
    for run in paragraph.runs:
        if any(child.tag not in {qn("w:rPr"), qn("w:t")} for child in run._r):
            return False
        if run.text:
            properties = run._r.rPr
            formatting.add(str(properties.xml) if properties is not None else "")
    return len(formatting) == 1


def _apply_paragraph_text(paragraph, text: str) -> None:
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return

    runs[0].text = text
    for run in runs[1:]:
        run.text = ""


def _protect_citations(text: str) -> tuple[str, dict[str, str]]:
    citations = {}
    protected_text = text

    for match_number, match in enumerate(CITATION_PATTERN.finditer(text)):
        token = f"__CITE_{match_number}__"
        while token in text:
            token = f"_{token}_"
        citations[token] = match.group(0)

    for token, citation in citations.items():
        protected_text = protected_text.replace(citation, token, 1)
    return protected_text, citations


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


MAX_FORMAT_CHECK_UPLOAD_BYTES = 25 * 1024 * 1024


@app.post("/api/check-format")
def check_format(
    file: UploadFile = File(...),
    publisher_format: Literal["ieee", "acm", "springer"] = Form("ieee"),
    max_pages: int | None = Form(None),
    current_user: dict[str, str | None] = Depends(get_current_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    """Rule-based publisher format check. Uses no AI calls, so it is not rate limited."""
    _upload_extension(file.filename)
    file_bytes = file.file.read()
    if len(file_bytes) > MAX_FORMAT_CHECK_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The uploaded file exceeds the 25 MB limit.")
    if max_pages is not None and not 1 <= max_pages <= 50:
        raise HTTPException(status_code=400, detail="max_pages must be between 1 and 50.")
    paragraphs = _extract_text_document(UploadFile(filename=file.filename, file=io.BytesIO(file_bytes)))
    if not paragraphs:
        raise HTTPException(status_code=400, detail="No text could be extracted from the document.")
    result = check_paper(paragraphs, publisher_format, max_pages)
    result["filename"] = file.filename
    return result


# ------------------------------------------------------------------ paper integrity report

MAX_SOURCE_FILES = 10
MAX_SOURCE_BYTES = 40 * 1024 * 1024


class TextRequest(BaseModel):
    text: str
    language: str = "en-US"


class ReferenceListRequest(BaseModel):
    references: list[str]


def _read_upload(file: UploadFile, limit: int = MAX_FORMAT_CHECK_UPLOAD_BYTES) -> list[dict[str, Any]]:
    _upload_extension(file.filename)
    data = file.file.read()
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"{file.filename} is larger than {limit // (1024 * 1024)} MB.")
    paragraphs = _extract_text_document(UploadFile(filename=file.filename, file=io.BytesIO(data)))
    if not paragraphs:
        raise HTTPException(status_code=400, detail=f"No text could be extracted from {file.filename}.")
    return paragraphs


def _section_text(paragraphs: list[dict[str, Any]], sections: list[str], name: str) -> str:
    parts = [str(p.get("text", "")) for p, section in zip(paragraphs, sections) if section == name]
    text = "\n\n".join(parts)
    return re.sub(r"^\s*(abstract|index terms|keywords)\s*[—–:-]*\s*", "", text, flags=re.IGNORECASE).strip()


def _reference_entries(paragraphs: list[dict[str, Any]], sections: list[str]) -> list[str]:
    blob = "\n".join(str(p.get("text", "")) for p, s in zip(paragraphs, sections) if s.lower() in {"references", "bibliography", "reference"})
    blob = re.sub(r"^\s*(references|bibliography)\s*", "", blob, flags=re.IGNORECASE)
    entries = [entry.strip() for entry in re.split(r"(?=\[\d+\])", blob) if len(entry.strip()) > 15]
    if len(entries) <= 1:
        entries = [line.strip() for line in blob.split("\n") if len(line.strip()) > 15]
    return entries


_NON_BODY_SECTIONS = {"references", "bibliography", "title"}


@app.post("/api/paper-report")
def paper_report(
    file: UploadFile = File(...),
    sources: list[UploadFile] | None = File(None),
    publisher_format: Literal["ieee", "acm", "springer"] = Form("ieee"),
    max_pages: int | None = Form(None),
    verify_refs: bool = Form(False),
    current_user: dict[str, str | None] = Depends(rate_limited_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    """AI-likelihood + similarity + format + writing checks for one paper. Explains problems; never rewrites."""
    if max_pages is not None and not 1 <= max_pages <= 50:
        raise HTTPException(status_code=400, detail="max_pages must be between 1 and 50.")
    source_files = [source for source in (sources or []) if source.filename]
    if len(source_files) > MAX_SOURCE_FILES:
        raise HTTPException(status_code=400, detail=f"Upload at most {MAX_SOURCE_FILES} source documents.")
    paragraphs = _read_upload(file)
    sections = assign_sections(paragraphs)

    call_budget = {"used": 0}
    scored = _score_paragraphs(paragraphs, call_budget, "report_scoring")
    body = [p for p, section in zip(paragraphs, sections) if section.lower() not in _NON_BODY_SECTIONS]
    similarity = None
    if source_files:
        source_docs = [{"name": source.filename, "paragraphs": _read_upload(source, MAX_SOURCE_BYTES)} for source in source_files]
        similarity = check_similarity(body, source_docs)

    full_text = "\n\n".join(str(p.get("text", "")) for p in paragraphs)
    body_text = "\n\n".join(str(p.get("text", "")) for p in body)
    spec = FORMAT_SPECS[publisher_format]
    report = {
        "filename": file.filename,
        "publisher_format": publisher_format,
        "paragraphs": [
            {"index": p.get("index"), "text": p.get("text", ""), "ai_likelihood": int(p.get("ai_likelihood", 0)), "reason": p.get("reason", "")}
            for p in scored
        ],
        "sections": sections,
        "ai": ai_summary(scored, sections),
        "similarity": similarity,
        "format": check_paper(paragraphs, publisher_format, max_pages),
        "writing": {
            "missing_citations": missing_citations([p for p, s in zip(paragraphs, sections) if s.lower() not in _NON_BODY_SECTIONS | {"abstract", "keywords"}]),
            "readability": readability(body_text),
            "consistency": consistency(full_text),
            "abstract": abstract_check(_section_text(paragraphs, sections, "Abstract"), tuple(spec.get("abstract_words", [150, 250]))),
            "figures_tables": figure_table_mentions(paragraphs),
        },
        "references": verify_references(_reference_entries(paragraphs, sections)) if verify_refs else None,
        "llm_provider": call_budget.get("provider", ""),
    }
    report["next_steps"] = next_steps(report)
    report_id = str(uuid4())
    _report_store.save(report_id, {"user_id": str(current_user["id"]), "expires_at": time.time() + PAPER_REPORT_TTL_SECONDS, "report": report})
    return {"report_id": report_id, **report}


def _owned_report(report_id: str, user_id: str) -> dict[str, Any]:
    record = _report_store.load_one(report_id)
    if not record or record.get("user_id") != user_id or record.get("expires_at", 0) < time.time():
        raise HTTPException(status_code=404, detail="Report not found or expired. Please run the check again.")
    return record["report"]


@app.get("/api/paper-report/{report_id}/pdf")
def paper_report_pdf(report_id: str, current_user: dict[str, str | None] = Depends(get_current_user)) -> StreamingResponse:
    report = _owned_report(report_id, str(current_user["id"]))
    pdf_bytes = build_report_pdf(report)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(report.get("filename") or "paper")[0]).strip("._-") or "paper"
    _record_document_history(
        user_id=str(current_user["id"]), title=f"Integrity report: {report.get('filename', 'paper')}", doc_type="integrity_report",
        publisher_format=report.get("publisher_format"), style=None, file_format="pdf", file_bytes=pdf_bytes,
    )
    return StreamingResponse(io.BytesIO(pdf_bytes), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="{base}_integrity_report.pdf"'})


# ------------------------------------------------------------------ citation and writing tools

@app.post("/api/extract-text")
def extract_text(file: UploadFile = File(...), current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    paragraphs = _read_upload(file)
    return {"filename": file.filename, "paragraphs": paragraphs, "text": "\n\n".join(str(p.get("text", "")) for p in paragraphs)}


@app.get("/api/citations/doi")
def citation_from_doi(doi: str, current_user: dict[str, str | None] = Depends(rate_limited_user)) -> dict[str, Any]:
    try:
        reference = lookup_doi(doi)
    except CitationLookupError as exc:
        message = str(exc)
        status = 404 if "No published" in message else 400 if "look like" in message else 502
        raise HTTPException(status_code=status, detail=message) from exc
    return {"reference": reference}


@app.post("/api/citations/verify")
def citations_verify(request: ReferenceListRequest, current_user: dict[str, str | None] = Depends(rate_limited_user), _quota: None = Depends(tool_quota_guard)) -> dict[str, Any]:
    entries = [entry for entry in request.references if entry.strip()]
    if not entries:
        raise HTTPException(status_code=400, detail="Add at least one reference.")
    if len(entries) > 40:
        raise HTTPException(status_code=400, detail="Verify at most 40 references at a time.")
    return {"results": verify_references(entries)}


def _paragraphs_from_text(text: str) -> list[dict[str, Any]]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    return [{"index": index, "text": block} for index, block in enumerate(blocks)]


@app.post("/api/writing/check")
def writing_check(request: TextRequest, current_user: dict[str, str | None] = Depends(get_current_user), _quota: None = Depends(tool_quota_guard)) -> dict[str, Any]:
    text = request.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Paste some text to check.")
    if len(text) > 200_000:
        raise HTTPException(status_code=413, detail="Text is too long; check one section at a time.")
    paragraphs = _paragraphs_from_text(text)
    sections = assign_sections(paragraphs) if len(paragraphs) > 1 else ["Body"]
    abstract = _section_text(paragraphs, sections, "Abstract")
    return {
        "readability": readability(text),
        "consistency": consistency(text),
        "missing_citations": missing_citations(paragraphs),
        "abstract": abstract_check(abstract) if abstract else None,
        "figures_tables": figure_table_mentions(paragraphs),
    }


@app.post("/api/writing/abstract")
def writing_abstract(request: TextRequest, current_user: dict[str, str | None] = Depends(get_current_user), _quota: None = Depends(tool_quota_guard)) -> dict[str, Any]:
    return abstract_check(re.sub(r"^\s*abstract\s*[—–:-]*\s*", "", request.text, flags=re.IGNORECASE))


@app.post("/api/writing/grammar")
def writing_grammar(request: TextRequest, current_user: dict[str, str | None] = Depends(rate_limited_user), _quota: None = Depends(tool_quota_guard)) -> dict[str, Any]:
    if not request.text.strip():
        raise HTTPException(status_code=400, detail="Paste some text to check.")
    if request.language not in {"en-US", "en-GB", "en-IN"}:
        raise HTTPException(status_code=400, detail="Supported languages: en-US, en-GB, en-IN.")
    # LanguageTool has no en-IN variant; Indian English follows British spelling.
    return grammar_check(request.text, "en-GB" if request.language == "en-IN" else request.language)


@app.get("/api/conference-presets")
def conference_presets() -> dict[str, Any]:
    return {
        "presets": CONFERENCE_PRESETS,
        "note": "Typical page limits only. Always check your conference's call for papers for the exact limit.",
    }


MAX_REFORMAT_BYTES = 25 * 1024 * 1024


@app.post("/api/reformat")
def reformat_paper(
    file: UploadFile = File(...),
    publisher_format: Literal["ieee", "acm", "springer"] = Form("ieee"),
    output_format: Literal["docx", "pdf", "latex"] = Form("docx"),
    current_user: dict[str, str | None] = Depends(rate_limited_user),
    _quota: None = Depends(tool_quota_guard),
) -> StreamingResponse:
    """Re-lay out an existing Word paper in a publisher format. The words are copied unchanged."""
    if _upload_extension(file.filename) != ".docx":
        raise HTTPException(status_code=400, detail="Upload the paper as a .docx file (Word). PDF layout cannot be rebuilt reliably.")
    file_bytes = file.file.read(MAX_REFORMAT_BYTES + 1)
    if len(file_bytes) > MAX_REFORMAT_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 25 MB.")
    spec = FORMAT_SPECS[publisher_format]
    try:
        parsed = parse_paper_docx(file_bytes, spec)
    except ReformatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(file.filename or "paper")[0]).strip("._-") or "paper"
    if output_format == "latex":
        output_bytes = build_latex_project(parsed["title"], [], parsed["sections"], spec, parsed["images"],
                                           parsed["tables"], None, parsed["author_lines"])
        name, media_type = f"{base}_{publisher_format}_latex.zip", "application/zip"
    else:
        output_bytes = _build_paper_docx(parsed["title"], [], parsed["sections"], spec, parsed["images"], parsed["tables"],
                                         None, parsed["author_lines"], show_notice=False).getvalue()
        name, media_type = f"{base}_{publisher_format}.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if output_format == "pdf":
            output_bytes = convert_docx_to_pdf(output_bytes)
            name, media_type = f"{base}_{publisher_format}.pdf", "application/pdf"
    _record_document_history(
        user_id=str(current_user["id"]), title=parsed["title"][:200], doc_type="reformatted_paper",
        publisher_format=publisher_format, style=None, file_format="zip" if output_format == "latex" else output_format,
        file_bytes=output_bytes,
    )
    return StreamingResponse(io.BytesIO(output_bytes), media_type=media_type,
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "X-Sections-Found": str(len(parsed["sections"])),
                                      "X-Figures-Found": str(len(parsed["images"])),
                                      "X-Tables-Found": str(len(parsed["tables"]))})


# ------------------------------------------------------------------ version compare

def _paragraph_texts_from_document_id(document_id: str, user_id: str) -> list[str]:
    client = _history_admin_client()
    document = _get_owned_document(document_id, user_id, client)
    if document.get("file_format") not in {"docx", "pdf"}:
        raise HTTPException(status_code=400, detail="Only Word or PDF documents from History can be compared.")
    data = client.storage.from_(DOCUMENTS_BUCKET).download(document["storage_path"])
    try:
        paragraphs = extract_paragraphs(data, f"document.{document['file_format']}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [str(p.get("text", "")) for p in paragraphs]


@app.post("/api/compare")
def compare_versions(
    old_file: UploadFile | None = File(None),
    new_file: UploadFile | None = File(None),
    old_document_id: str = Form(""),
    new_document_id: str = Form(""),
    current_user: dict[str, str | None] = Depends(get_current_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    """Side-by-side comparison of two versions: two uploads, two History documents, or one of each."""
    user_id = str(current_user["id"])

    def load(upload: UploadFile | None, document_id: str, label: str) -> tuple[str, list[str]]:
        if upload is not None and upload.filename:
            return upload.filename, [str(p.get("text", "")) for p in _read_upload(upload)]
        if document_id.strip():
            return "History document", _paragraph_texts_from_document_id(document_id.strip(), user_id)
        raise HTTPException(status_code=400, detail=f"Choose the {label} version (upload a file or pick one from History).")

    old_name, old_paragraphs = load(old_file, old_document_id, "older")
    new_name, new_paragraphs = load(new_file, new_document_id, "newer")
    if len(old_paragraphs) + len(new_paragraphs) > 4000:
        raise HTTPException(status_code=413, detail="These documents are too long to compare in one go.")
    return {"old_name": old_name, "new_name": new_name, **compare_paragraphs(old_paragraphs, new_paragraphs)}


# ------------------------------------------------------------------ guide review links

REVIEW_DEFAULT_DAYS = 14


@lru_cache(maxsize=1)
def _review_store_cached(supabase_url: str, service_role_key: str):
    if supabase_url and service_role_key:
        return SupabaseReviewStore(_get_supabase_admin_client(supabase_url, service_role_key))
    return LocalReviewStore()


def _review_store():
    return _review_store_cached(os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""))


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return (forwarded.split(",")[0].strip() if forwarded else "") or (request.client.host if request.client else "unknown")


def _public_review(review: dict[str, Any], comments: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "title": review["title"],
        "paragraphs": review["paragraphs"],
        "created_at": review.get("created_at"),
        "expires_at": review.get("expires_at"),
        "comments": [
            {key: comment.get(key) for key in ("id", "paragraph_index", "author_name", "body", "created_at")}
            for comment in comments
        ],
    }


class ReviewCommentRequest(BaseModel):
    paragraph_index: int
    author_name: str = ""
    body: str


@app.post("/api/reviews")
def create_review(
    file: UploadFile = File(...),
    title: str = Form(""),
    expires_days: int = Form(REVIEW_DEFAULT_DAYS),
    current_user: dict[str, str | None] = Depends(get_current_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    """Create a read-only share link for a guide/teacher, who can comment on paragraphs without an account."""
    if not 1 <= expires_days <= 60:
        raise HTTPException(status_code=400, detail="expires_days must be between 1 and 60.")
    paragraphs = [str(p.get("text", "")) for p in _read_upload(file)][:MAX_REVIEW_PARAGRAPHS]
    if not paragraphs:
        raise HTTPException(status_code=400, detail="The document has no text to review.")
    review_title = (title.strip() or os.path.splitext(file.filename or "Paper")[0])[:200]
    review = _review_store().create(str(current_user["id"]), review_title, paragraphs, time.time() + expires_days * 86400)
    return {"id": review["id"], "token": review["token"], "title": review_title, "expires_at": review["expires_at"]}


@app.get("/api/reviews")
def list_reviews(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    reviews = _review_store().list_for_owner(str(current_user["id"]))
    return {"reviews": [{key: r.get(key) for key in ("id", "token", "title", "created_at", "expires_at", "comment_count")} for r in reviews]}


@app.get("/api/reviews/{review_id}")
def get_own_review(review_id: str, current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    store = _review_store()
    review = store.get_owned(review_id, str(current_user["id"]))
    if not review:
        raise HTTPException(status_code=404, detail="Review link not found.")
    return {"token": review["token"], **_public_review(review, store.comments(review["id"]))}


@app.delete("/api/reviews/{review_id}")
def delete_review(review_id: str, current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, str]:
    if not _review_store().delete(review_id, str(current_user["id"])):
        raise HTTPException(status_code=404, detail="Review link not found.")
    return {"status": "deleted"}


@app.get("/api/review/{token}")
def public_review(token: str) -> dict[str, Any]:
    """Public, no login: anyone with the link can read the paper and its comments until it expires."""
    store = _review_store()
    review = store.get_by_token(token) if 16 <= len(token) <= 64 else None
    if not review or is_expired(review):
        raise HTTPException(status_code=404, detail="This review link is invalid or has expired.")
    return _public_review(review, store.comments(review["id"]))


@app.post("/api/review/{token}/comments")
def add_review_comment(token: str, payload: ReviewCommentRequest, request: Request) -> dict[str, Any]:
    try:
        limiter.check(f"review-ip:{_client_ip(request)}", per_minute=10, per_day=200)
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many comments. Please wait a minute.", headers={"Retry-After": str(exc.retry_after)}) from exc
    store = _review_store()
    review = store.get_by_token(token) if 16 <= len(token) <= 64 else None
    if not review or is_expired(review):
        raise HTTPException(status_code=404, detail="This review link is invalid or has expired.")
    if not 0 <= payload.paragraph_index < len(review["paragraphs"]):
        raise HTTPException(status_code=400, detail="That paragraph does not exist.")
    try:
        name, body = clean_comment(payload.author_name, payload.body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    comment = store.add_comment(review["id"], payload.paragraph_index, name, body)
    return {key: comment.get(key) for key in ("id", "paragraph_index", "author_name", "body", "created_at")}


# ------------------------------------------------------------------ slides and poster

def _load_presentation_source(file: UploadFile) -> dict[str, Any]:
    extension = os.path.splitext(file.filename or "")[1].lower()
    if extension not in {".docx", ".pdf"}:
        raise HTTPException(status_code=400, detail="Upload the finished paper as .docx (best) or .pdf.")
    file_bytes = file.file.read(MAX_REFORMAT_BYTES + 1)
    if len(file_bytes) > MAX_REFORMAT_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 25 MB.")
    try:
        return load_paper(file_bytes, file.filename or "paper", extract_paragraphs)
    except (PresentationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/slides")
def make_slides(
    file: UploadFile = File(...),
    presenter: str = Form(""),
    current_user: dict[str, str | None] = Depends(rate_limited_user),
    _quota: None = Depends(tool_quota_guard),
) -> StreamingResponse:
    """A 16:9 PowerPoint deck. Bullets are sentences taken from the paper itself, not AI rewrites."""
    paper = _load_presentation_source(file)
    data = build_slides(paper, presenter.strip()[:120])
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(file.filename or "paper")[0]).strip("._-") or "paper"
    _record_document_history(user_id=str(current_user["id"]), title=f"Slides: {paper['title'][:180]}", doc_type="slides",
                             publisher_format=None, style=None, file_format="pptx", file_bytes=data)
    return StreamingResponse(io.BytesIO(data), media_type=HISTORY_CONTENT_TYPES["pptx"],
                             headers={"Content-Disposition": f'attachment; filename="{base}_slides.pptx"'})


@app.post("/api/poster")
def make_poster(file: UploadFile = File(...), current_user: dict[str, str | None] = Depends(rate_limited_user), _quota: None = Depends(tool_quota_guard)) -> StreamingResponse:
    """One-page 48x36 inch conference poster in three columns."""
    paper = _load_presentation_source(file)
    data = build_poster(paper)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(file.filename or "paper")[0]).strip("._-") or "paper"
    _record_document_history(user_id=str(current_user["id"]), title=f"Poster: {paper['title'][:180]}", doc_type="poster",
                             publisher_format=None, style=None, file_format="pdf", file_bytes=data)
    return StreamingResponse(io.BytesIO(data), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="{base}_poster.pdf"'})


@app.get("/api/paper-formats")
def paper_formats() -> dict[str, dict[str, Any]]:
    return {
        key: {
            "label": value["label"],
            "description": value["description"],
            "sections": value["sections"],
            "abstract_words": value.get("abstract_words"),
            "keyword_count": value.get("keyword_count"),
            "typical_page_limit": value.get("typical_page_limit"),
        }
        for key, value in FORMAT_SPECS.items()
    }


def _generic_image_caption(raw_content: str, image_number: int) -> str:
    content = raw_content.lower()
    if "architecture" in content or "system diagram" in content:
        subject = "System architecture diagram"
    elif "workflow" in content or "pipeline" in content:
        subject = "Project workflow diagram"
    elif "method" in content or "methodology" in content:
        subject = "Methodology illustration"
    elif "result" in content or "evaluation" in content:
        subject = "Project evaluation illustration"
    else:
        subject = "Project illustration"
    return subject


def _parse_json_form_list(value: str, field_name: str) -> list[dict[str, str]]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"{field_name} must be a valid JSON array.") from exc
    if not isinstance(parsed, list):
        raise HTTPException(status_code=400, detail=f"{field_name} must be a JSON array.")
    return parsed


def _parse_authors(value: str) -> list[dict[str, str]]:
    authors = _parse_json_form_list(value, "authors")
    if not authors:
        raise HTTPException(status_code=400, detail="authors must contain at least one author.")
    required_fields = ("name", "department", "university", "email")
    for author in authors:
        if not isinstance(author, dict) or any(not isinstance(author.get(field), str) for field in required_fields):
            raise HTTPException(status_code=400, detail="Each author must include name, department, university, and email strings.")
        if any(field in author and not isinstance(author[field], str) for field in ("city", "country")):
            raise HTTPException(status_code=400, detail="Optional author city and country values must be strings.")
        if not author["name"].strip():
            raise HTTPException(status_code=400, detail="Each author must have a non-empty name.")
    return authors


def _format_paper_references(references: list[dict[str, str]], publisher_format: str) -> str:
    try:
        return format_references(references, publisher_format)
    except ReferenceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _evict_expired_paper_drafts() -> None:
    cutoff = time.time() - PAPER_DRAFT_TTL_SECONDS
    for draft_id, draft in list(PAPER_DRAFTS.items()):
        if draft["created_at"] < cutoff:
            PAPER_DRAFTS.pop(draft_id, None)
            _draft_store.delete(draft_id)


class FinalizePaperRequest(BaseModel):
    draft_id: str
    humanize: bool
    output_format: Literal["docx", "pdf", "latex"] = "docx"


def convert_docx_to_pdf(docx_bytes: bytes) -> bytes:
    soffice = shutil.which("soffice")
    if not soffice:
        raise HTTPException(
            status_code=503,
            detail="PDF conversion is unavailable because LibreOffice (soffice) is not installed on this server.",
        )

    try:
        with tempfile.TemporaryDirectory(prefix="humanizer-pdf-") as temp_dir:
            docx_path = os.path.join(temp_dir, "document.docx")
            pdf_path = os.path.join(temp_dir, "document.pdf")
            with open(docx_path, "wb") as docx_file:
                docx_file.write(docx_bytes)
            subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", temp_dir, docx_path],
                check=True,
                capture_output=True,
                text=True,
                timeout=90,
            )
            if not os.path.isfile(pdf_path):
                raise HTTPException(status_code=502, detail="LibreOffice completed without producing a PDF file.")
            with open(pdf_path, "rb") as pdf_file:
                return pdf_file.read()
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="LibreOffice PDF conversion timed out.") from exc
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()
        message = f"LibreOffice PDF conversion failed: {details}" if details else "LibreOffice PDF conversion failed."
        raise HTTPException(status_code=502, detail=message) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"Unable to run LibreOffice PDF conversion: {exc}") from exc


@app.post("/api/generate-paper")
@app.post("/api/generate-paper-draft")
async def generate_paper_draft(
    title: str = Form(...),
    authors: str = Form(...),
    raw_content: str = Form(...),
    publisher_format: str = Form(...),
    style: str = Form("academic"),
    target_pages: int = Form(...),
    references: str = Form(...),
    images: list[UploadFile] | None = File(None),
    image_captions: list[str] | None = Form(None),
    image_sections: list[str] | None = Form(None),
    keywords: str = Form(""),
    acknowledgment: str = Form(""),
    tables: str = Form(""),
    equations: str = Form(""),
    current_user: dict[str, str | None] = Depends(rate_limited_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    if publisher_format not in FORMAT_SPECS:
        raise HTTPException(status_code=400, detail="publisher_format must be ieee, acm, or springer.")
    if style not in STYLE_PROMPTS:
        raise HTTPException(status_code=400, detail="style must be casual, formal, or academic.")
    if not title.strip() or not raw_content.strip():
        raise HTTPException(status_code=400, detail="title and raw_content are required.")
    if not 2 <= target_pages <= 15:
        raise HTTPException(status_code=400, detail="target_pages must be between 2 and 15.")
    if len(keywords) > 1000 or len(acknowledgment) > 3000:
        raise HTTPException(status_code=400, detail="keywords must be under 1000 characters and acknowledgment under 3000.")
    parsed_authors = _parse_authors(authors)
    parsed_references = _parse_json_form_list(references, "references")
    formatted_references = _format_paper_references(parsed_references, publisher_format)

    uploaded_images = images or []
    selected_image_sections = image_sections or []
    if len(selected_image_sections) != len(uploaded_images):
        if uploaded_images:
            raise HTTPException(status_code=400, detail="Provide exactly one image_sections value for each uploaded image.")
        if selected_image_sections:
            raise HTTPException(status_code=400, detail="image_sections cannot be provided without uploaded images.")
    full_width_headings = {"Abstract", "Index Terms", "Keywords", "CCS Concepts", "References"}
    valid_image_sections = [heading for heading in FORMAT_SPECS[publisher_format]["sections"] if heading not in full_width_headings]
    for section_name in selected_image_sections:
        if section_name not in valid_image_sections:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid image section '{section_name}' for {FORMAT_SPECS[publisher_format]['label']}. Choose an available body section.",
            )

    try:
        parsed_tables = clean_tables(_parse_json_form_list(tables, "tables") if tables.strip() else [], valid_image_sections)
        parsed_equations = clean_equations(_parse_json_form_list(equations, "equations") if equations.strip() else [], valid_image_sections)
    except PaperInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    image_records = []
    total_bytes = 0
    for image in uploaded_images:
        extension = os.path.splitext(image.filename or "")[1].lower()
        if extension not in {".png", ".jpg", ".jpeg"}:
            raise HTTPException(status_code=400, detail="Images must be .png, .jpg, or .jpeg files.")
        image_bytes = await image.read()
        total_bytes += len(image_bytes)
        if total_bytes > 20 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Combined image uploads must be 20MB or smaller.")
        image_records.append({"bytes": image_bytes, "filename": image.filename or "image"})

    spec = FORMAT_SPECS[publisher_format]
    plan = _gemini_paper_plan(raw_content, spec, target_pages)
    sections = plan["sections"]
    references_heading = next((section for section in sections if section["heading"] == "References"), None)
    if references_heading is not None:
        references_heading["content"] = formatted_references or f"[Add your references in {spec['label']} style here]"
    user_keywords = format_keywords(keywords)
    if user_keywords:
        for section in sections:
            if section["heading"] in {"Index Terms", "Keywords"}:
                section["content"] = user_keywords
    sections = with_acknowledgment(sections, acknowledgment)
    captions = image_captions or []
    if len(captions) == 1 and captions[0].lstrip().startswith("["):
        try:
            captions = json.loads(captions[0])
        except json.JSONDecodeError:
            captions = [captions[0]]

    prepared_images = []
    for index, image in enumerate(image_records):
        user_caption = str(captions[index]).strip() if index < len(captions) else ""
        caption = user_caption or _generic_image_caption(raw_content, index + 1)
        prepared_images.append({**image, "section": selected_image_sections[index], "caption": caption})

    output = _build_paper_docx(title.strip(), parsed_authors, sections, spec, prepared_images, parsed_tables, parsed_equations)
    body_text = "\n\n".join(
        section["content"]
        for section in sections
        if section["heading"].strip().lower() != "references" and section["content"].strip()
    )
    word_count = len(re.findall(r"\b[\w'-]+\b", body_text))
    estimated_pages = round(word_count / spec["words_per_page"], 2) if word_count else 0.0
    if word_count and estimated_pages == 0:
        estimated_pages = 0.01
    extracted_paragraphs = [
        {"section": section["heading"], "text": block.strip()}
        for section in sections
        for block in section["content"].split("\n\n")
        if block.strip()
    ]
    _evict_expired_paper_drafts()
    draft_id = str(uuid4())
    PAPER_DRAFTS[draft_id] = {
        "user_id": str(current_user["id"]),
        "created_at": time.time(),
        "docx_bytes": output.getvalue(),
        "sections": deepcopy(sections),
        "paragraphs": extracted_paragraphs,
        "title": title.strip(),
        "authors": parsed_authors,
        "publisher_format": publisher_format,
        "style": style,
        "spec": spec,
        "images": prepared_images,
        "tables": parsed_tables,
        "equations": parsed_equations,
    }
    _draft_store.save(draft_id, PAPER_DRAFTS[draft_id])
    return {
        "draft_id": draft_id,
        "estimated_pages": estimated_pages,
        "preview_text": body_text[:500],
    }


@app.post("/api/finalize-paper")
def finalize_paper(
    request: FinalizePaperRequest,
    current_user: dict[str, str | None] = Depends(rate_limited_user),
) -> StreamingResponse:
    _evict_expired_paper_drafts()
    draft = PAPER_DRAFTS.get(request.draft_id)
    # Drafts belong to the user who generated them; never reveal another user's draft.
    if draft is None or draft.get("user_id") != str(current_user["id"]):
        raise HTTPException(status_code=404, detail="Draft expired, please regenerate.")

    sections = deepcopy(draft["sections"])
    if request.humanize:
        _humanize_paper_sections(sections, draft["style"])
        output = _build_paper_docx(draft["title"], draft["authors"], sections, draft["spec"], draft["images"],
                                   draft.get("tables"), draft.get("equations"))
        suffix = "humanized"
    else:
        output = io.BytesIO(draft["docx_bytes"])
        suffix = "draft"
    safe_title = re.sub(r"[^A-Za-z0-9._-]+", "_", draft["title"]).strip("._-") or "paper"
    output_bytes = output.getvalue()
    if request.output_format == "latex":
        output_bytes = build_latex_project(draft["title"], draft["authors"], sections, draft["spec"], draft["images"],
                                           draft.get("tables"), draft.get("equations"))
        output_name = f"{safe_title}_{draft['publisher_format']}_{suffix}_latex.zip"
        media_type = "application/zip"
    elif request.output_format == "pdf":
        output_bytes = convert_docx_to_pdf(output_bytes)
        output_name = f"{safe_title}_{draft['publisher_format']}_{suffix}.pdf"
        media_type = "application/pdf"
    else:
        output_name = f"{safe_title}_{draft['publisher_format']}_{suffix}.docx"
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    _record_document_history(
        user_id=str(current_user["id"]),
        title=draft["title"],
        doc_type="humanized_paper" if request.humanize else "generated_paper",
        publisher_format=draft["publisher_format"],
        style=draft["style"],
        file_format="zip" if request.output_format == "latex" else request.output_format,
        file_bytes=output_bytes,
    )
    return StreamingResponse(
        io.BytesIO(output_bytes),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{output_name}"'},
    )


def _get_owned_document(document_id: str, user_id: str, client: Client) -> dict[str, Any]:
    response = (
        client.table("documents")
        .select("id, user_id, title, doc_type, publisher_format, style, storage_path, file_format, created_at")
        .eq("id", document_id)
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=404, detail="Document not found.")
    return response.data[0]


def _history_admin_client() -> Client:
    supabase_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not service_role_key:
        raise HTTPException(status_code=503, detail="Document history is not configured on this server.")
    return _get_supabase_admin_client(supabase_url, service_role_key)


@app.get("/api/documents")
def list_documents(
    current_user: dict[str, str | None] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    client = _history_admin_client()
    response = (
        client.table("documents")
        .select("id, title, doc_type, publisher_format, style, file_format, created_at")
        .eq("user_id", str(current_user["id"]))
        .order("created_at", desc=True)
        .execute()
    )
    return response.data


@app.get("/api/documents/{document_id}/download")
def download_document(
    document_id: str,
    current_user: dict[str, str | None] = Depends(get_current_user),
) -> dict[str, Any]:
    client = _history_admin_client()
    document = _get_owned_document(document_id, str(current_user["id"]), client)
    filename_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", document["title"]).strip("._-") or "document"
    filename = f"{filename_stem}.{document['file_format']}"
    signed = client.storage.from_(DOCUMENTS_BUCKET).create_signed_url(
        document["storage_path"],
        DOCUMENT_SIGNED_URL_TTL_SECONDS,
        {"download": filename},
    )
    signed_url = signed.get("signedURL") or signed.get("signedUrl")
    if not signed_url:
        raise HTTPException(status_code=502, detail="Unable to create a download link for this document.")
    return {
        "signed_url": signed_url,
        "expires_in": DOCUMENT_SIGNED_URL_TTL_SECONDS,
        "filename": filename,
    }


@app.delete("/api/documents/{document_id}")
def delete_document(
    document_id: str,
    current_user: dict[str, str | None] = Depends(get_current_user),
) -> dict[str, str]:
    user_id = str(current_user["id"])
    client = _history_admin_client()
    document = _get_owned_document(document_id, user_id, client)
    try:
        client.storage.from_(DOCUMENTS_BUCKET).remove([document["storage_path"]])
        client.table("documents").delete().eq("id", document_id).eq("user_id", user_id).execute()
    except Exception as exc:
        logger.exception("Unable to delete document history item %s for user %s.", document_id, user_id)
        raise HTTPException(status_code=502, detail="Unable to delete the stored document. Please try again.") from exc
    return {"status": "deleted"}


def _upload_extension(filename: str | None) -> str:
    extension = os.path.splitext(filename or "")[1].lower()
    if extension not in SUPPORTED_DOCUMENT_FORMATS:
        raise HTTPException(status_code=400, detail="Upload a supported .docx, .pdf, or .txt file.")
    return extension


def _extract_text_document(file: UploadFile) -> list[dict[str, Any]]:
    try:
        return extract_paragraphs(file.file.read(), file.filename or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Document text extraction failed for %s (%s): %s", file.filename, type(exc).__name__, exc)
        raise HTTPException(status_code=400, detail="Unable to extract text from the uploaded document.") from exc


def _word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


def _score_paragraphs(
    paragraphs: list[dict[str, Any]],
    call_budget: dict[str, int] | None = None,
    task: str = "scoring",
) -> list[dict[str, Any]]:
    scored_paragraphs = [
        {**paragraph, "heuristic_score": heuristic_score(str(paragraph["text"]))}
        for paragraph in paragraphs
    ]
    judgments = _gemini_judgments(scored_paragraphs, call_budget, task)
    results = []
    for paragraph in scored_paragraphs:
        index = int(paragraph["index"])
        llm_judgment = judgments[index]
        heuristic = int(paragraph["heuristic_score"])
        llm_score = llm_judgment.get("llm_score")
        final_score = round(0.8 * int(llm_score) + 0.2 * heuristic) if llm_score is not None else heuristic
        category = "ai" if final_score >= AI_MIN else "human" if final_score < HUMAN_MAX else "mixed"
        results.append(
            {
                "index": index,
                "source_index": paragraph.get("source_index", index),
                "chunk_index": paragraph.get("chunk_index", 0),
                "text": paragraph["text"],
                "style": paragraph.get("style", "Normal"),
                "is_heading": bool(paragraph.get("is_heading", False)),
                "page": paragraph.get("page"),
                "bbox": paragraph.get("bbox"),
                "kind": paragraph.get("kind", "body"),
                "ai_likelihood": final_score,
                "category": category,
                "heuristic_score": heuristic,
                "llm_score": llm_score,
                "source": llm_judgment.get("source", "heuristic_only"),
                "reason": llm_judgment["reason"],
                "flagged_sentences": llm_judgment["flagged_sentences"] if final_score >= FLAG_THRESHOLD else [],
            }
        )
    return results


def _breakdown(results: list[dict[str, Any]]) -> dict[str, Any]:
    categories = {
        "ai": {"word_count": 0, "chunk_count": 0},
        "mixed": {"word_count": 0, "chunk_count": 0},
        "human": {"word_count": 0, "chunk_count": 0},
    }
    total_words = sum(_word_count(str(result.get("text", ""))) for result in results)
    for result in results:
        category = result.get("category")
        if category not in categories:
            score = int(result.get("ai_likelihood", 0))
            category = "ai" if score >= AI_MIN else "human" if score < HUMAN_MAX else "mixed"
            result["category"] = category
        categories[category]["word_count"] += _word_count(str(result.get("text", "")))
        categories[category]["chunk_count"] += 1
    for value in categories.values():
        value["percentage"] = round(value["word_count"] * 100 / total_words, 2) if total_words else 0
    if total_words:
        categories["human"]["percentage"] = round(100 - categories["ai"]["percentage"] - categories["mixed"]["percentage"], 2)
    return categories


@app.post("/api/analyze")
def analyze(
    file: UploadFile = File(...),
    current_user: dict[str, str | None] = Depends(rate_limited_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    extension = _upload_extension(file.filename)
    extraction_degraded = False
    if extension == ".docx":
        try:
            document = Document(file.file)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="The uploaded file is not a valid .docx document.") from exc

        paragraphs = [
            {
                "index": index,
                "text": paragraph.text.strip(),
                "style": paragraph.style.name if paragraph.style else "Normal",
                "is_heading": bool(
                    paragraph.style
                    and ("heading" in paragraph.style.name.lower() or "title" in paragraph.style.name.lower())
                ),
            }
            for index, paragraph in enumerate(document.paragraphs)
            if paragraph.text.strip()
        ]
    else:
        extracted = _extract_text_document(file)
        extraction_degraded = any(bool(paragraph.get("analysis_degraded")) for paragraph in extracted)
        paragraphs = [
            {
                "index": int(paragraph.get("index", index)),
                "text": paragraph["text"].strip(),
                "style": paragraph.get("style", "Normal"),
                "is_heading": bool(paragraph.get("is_heading", False)),
                "page": paragraph.get("page"),
                "bbox": paragraph.get("bbox"),
                "kind": paragraph.get("kind", "body"),
                "rewritable": paragraph.get("rewritable", True),
            }
            for index, paragraph in enumerate(extracted)
            if paragraph["text"].strip()
        ]

    if not paragraphs:
        return {
            "file_name": file.filename or "document",
            "source_format": extension[1:],
            "document_type": "other",
            "document_type_justification": "No non-empty paragraphs were available to classify.",
            "document_score": 0,
            "document_ai_percent": 0,
            "word_count": 0,
            "flagged_paragraph_count": 0,
            "analysis_quality": "full",
            "degraded_reason": None,
            "llm_scored_paragraph_count": 0,
            "breakdown": _breakdown([]),
            "paragraphs": [],
        }

    if extension != ".pdf":
        paragraphs = chunk_paragraphs(paragraphs)
    classification = _gemini_document_type(paragraphs)
    results = _score_paragraphs(paragraphs)

    # This is a heuristic estimate, not a certified detector; show all scores as approximate.
    document_score = round(statistics.mean(result["ai_likelihood"] for result in results))
    word_count = sum(_word_count(str(result["text"])) for result in results)
    flagged_word_count = sum(
        _word_count(str(result["text"]))
        for result in results
        if int(result["ai_likelihood"]) >= FLAG_THRESHOLD
    )
    llm_scored_count = sum(1 for result in results if result["llm_score"] is not None)
    analysis_quality = "full" if llm_scored_count == len(results) and not extraction_degraded else "degraded"
    degraded_reason = (
        "PyMuPDF extraction failed; pdfplumber fallback was used."
        if extraction_degraded else
        None if analysis_quality == "full" else
        "One or more Gemini scoring batches failed after retry; heuristic-only scores are shown."
    )
    logger.info(
        "Analysis diagnostics: paragraphs=%s words=%s llm_scored=%s heuristic_only=%s quality=%s "
        "heuristic_min_mean_max=%s/%s/%s llm_min_mean_max=%s/%s/%s",
        len(results),
        word_count,
        llm_scored_count,
        len(results) - llm_scored_count,
        analysis_quality,
        min(result["heuristic_score"] for result in results),
        round(statistics.mean(result["heuristic_score"] for result in results), 2),
        max(result["heuristic_score"] for result in results),
        min(result["llm_score"] for result in results if result["llm_score"] is not None)
        if llm_scored_count else None,
        round(statistics.mean(result["llm_score"] for result in results if result["llm_score"] is not None), 2)
        if llm_scored_count else None,
        max(result["llm_score"] for result in results if result["llm_score"] is not None)
        if llm_scored_count else None,
    )
    return {
        "file_name": file.filename or "document",
        "source_format": extension[1:],
        "document_type": classification["doc_type"],
        "document_type_justification": classification["justification"],
        "document_score": document_score,
        "document_ai_percent": round(flagged_word_count * 100 / word_count) if word_count else 0,
        "word_count": word_count,
        "flagged_paragraph_count": sum(1 for result in results if result["ai_likelihood"] >= FLAG_THRESHOLD),
        "analysis_quality": analysis_quality,
        "degraded_reason": degraded_reason,
        "llm_scored_paragraph_count": llm_scored_count,
        "breakdown": _breakdown(results),
        "paragraphs": results,
    }


def _report_rows(analysis: dict[str, Any]) -> list[list[str]]:
    return [
        [
            str(paragraph.get("page") or ""),
            str(paragraph.get("category", "mixed")).title(),
            str(paragraph.get("ai_likelihood", 0)),
            str(paragraph.get("reason", "")),
        ]
        for paragraph in analysis.get("paragraphs", [])
    ]


def _comparison_changes(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    after_by_index = {int(item.get("index", -1)): item for item in after.get("paragraphs", [])}
    changes = []
    for paragraph in before.get("paragraphs", []):
        index = int(paragraph.get("index", -1))
        current = after_by_index.get(index)
        if current is None:
            status = "skipped"
            reason = "Chunk is not present in the returned analysis."
        elif current.get("text") == paragraph.get("text"):
            status = "unchanged"
            reason = current.get("reason", "Text was unchanged.")
        else:
            status = "changed"
            reason = "Text changed in the humanized output."
        changes.append({"index": index, "status": status, "reason": reason})
    return changes


def _build_report_pdf(payload: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from io import BytesIO
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=46, bottomMargin=46)
    story = []
    before = payload.get("before", payload)
    after = payload.get("after")
    breakdown = before.get("breakdown", _breakdown(before.get("paragraphs", [])))
    story.append(Paragraph("Humanizer Pro document report", styles["Title"]))
    story.append(Paragraph(f"File: {before.get('file_name', 'document')}", styles["Normal"]))
    story.append(Paragraph(f"Date: {time.strftime('%Y-%m-%d')}", styles["Normal"]))
    page_count = max([int(item.get("page") or 1) for item in before.get("paragraphs", [])] or [1])
    story.append(Paragraph(f"Pages: {page_count} &nbsp;&nbsp; Words: {before.get('word_count', 0)}", styles["Normal"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"AI {breakdown['ai']['percentage']}% &nbsp; Mixed {breakdown['mixed']['percentage']}% &nbsp; Human {breakdown['human']['percentage']}%", styles["Heading2"]))
    bar = Table([["", "", ""]], colWidths=[4.8 * inch * breakdown["ai"]["percentage"] / 100, 4.8 * inch * breakdown["mixed"]["percentage"] / 100, 4.8 * inch * breakdown["human"]["percentage"] / 100], rowHeights=[18])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#d95b5b")), ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#d79a45")), ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#6ea889")), ("BOX", (0, 0), (-1, -1), 0.5, colors.grey)]))
    story.append(bar)
    story.append(Spacer(1, 12))
    story.append(Paragraph("Category breakdown", styles["Heading2"]))
    story.append(Table([["Category", "Chunks", "Words", "Percent"]] + [[category.title(), str(value["chunk_count"]), str(value["word_count"]), f"{value['percentage']}%"] for category, value in breakdown.items()], style=TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee"))])))
    if after:
        after_breakdown = after.get("breakdown", _breakdown(after.get("paragraphs", [])))
        story.append(Spacer(1, 14))
        story.append(Paragraph("Before and after", styles["Heading2"]))
        story.append(Paragraph(f"AI percentage: {breakdown['ai']['percentage']}% → {after_breakdown['ai']['percentage']}%", styles["Normal"]))
        changes = payload.get("changes") or _comparison_changes(before, after)
        story.append(Paragraph("Changed: %s &nbsp;&nbsp; Unchanged: %s &nbsp;&nbsp; Skipped: %s" % tuple(sum(1 for item in changes if item["status"] == key) for key in ("changed", "unchanged", "skipped")), styles["Normal"]))
        story.append(Spacer(1, 8))
        story.append(Table(
            [["Chunk", "Status", "Reason"]] + [[str(item["index"]), item["status"], item.get("reason", "")] for item in changes],
            repeatRows=1,
            style=TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee"))]),
        ))
    story.append(Spacer(1, 14))
    story.append(Paragraph("Top 10 highest-scoring passages", styles["Heading2"]))
    for paragraph in sorted(before.get("paragraphs", []), key=lambda item: int(item.get("ai_likelihood", 0)), reverse=True)[:10]:
        story.append(Paragraph(f"<b>{paragraph.get('ai_likelihood', 0)} · {paragraph.get('category', 'mixed').title()}</b> — {str(paragraph.get('text', ''))[:700]}", styles["BodyText"]))
        story.append(Paragraph(f"Reason: {paragraph.get('reason', '')}", styles["BodyText"]))
        story.append(Spacer(1, 6))
    if before.get("analysis_quality") == "degraded" or (after and after.get("analysis_quality") == "degraded"):
        story.append(Paragraph("Analysis quality: degraded. " + (before.get("degraded_reason") or after.get("degraded_reason") or ""), styles["Normal"]))
    else:
        story.append(Paragraph("Analysis quality: full", styles["Normal"]))
    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawString(42, 24, REPORT_DISCLAIMER)
        canvas.restoreState()
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


@app.post("/api/report")
def report(
    payload: dict[str, Any] = Body(...),
    format: Literal["pdf", "csv", "json"] = "pdf",
    current_user: dict[str, str | None] = Depends(rate_limited_user),
) -> Response:
    del current_user
    if payload.get("after") and "changes" not in payload:
        payload = {**payload, "changes": _comparison_changes(payload["before"], payload["after"])}
    analysis = payload.get("before", payload)
    base_name = os.path.splitext(str(analysis.get("file_name", "document")))[0] + "_report"
    if format == "json":
        return Response(content=json.dumps(payload, ensure_ascii=False), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'})
    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["page", "category", "score", "reason"])
        writer.writerows(_report_rows(analysis))
        return Response(content=output.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'})
    return Response(content=_build_report_pdf(payload), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'})


def _humanize_sync(
    file: UploadFile = File(...),
    style: str | None = Form(None),
    target_paragraphs: str | None = Form(None),
    doc_type: str | None = Form(None),
    scope: Literal["flagged", "all", "selected"] = Form("flagged"),
    intensity: Literal["light", "standard", "thorough"] = Form("standard"),
    output_format: Literal["same", "docx", "pdf", "txt"] = Form("same"),
    current_user: dict[str, str | None] = Depends(get_current_user),
) -> StreamingResponse:
    extension = _upload_extension(file.filename)
    if scope == "selected" and target_paragraphs is None:
        raise HTTPException(status_code=400, detail="target_paragraphs is required when scope is selected.")
    style = style or DOCUMENT_TYPE_DEFAULT_STYLES.get(doc_type or "", "academic")
    if style not in STYLE_PROMPTS:
        raise HTTPException(status_code=400, detail="Style must be casual, formal, or academic.")

    requested_indices = None
    if target_paragraphs is not None:
        try:
            requested_indices = json.loads(target_paragraphs)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="target_paragraphs must be a JSON array of indices.") from exc
        if not isinstance(requested_indices, list) or any(
            isinstance(index, bool) or not isinstance(index, int) or index < 0
            for index in requested_indices
        ):
            raise HTTPException(status_code=400, detail="target_paragraphs must be a JSON array of non-negative indices.")
        requested_indices = set(requested_indices)

    skipped_indices = []
    skipped_reasons: list[dict[str, Any]] = []
    rewritten_indices_all: set[int] = set()
    output_paragraphs: list[dict[str, Any]] = []
    document = None
    pdf_bytes = None
    output_fallback = ""

    if extension == ".docx":
        try:
            document = Document(file.file)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="The uploaded file is not a valid .docx document.") from exc

        source_paragraphs = [
            {"index": index, "text": paragraph.text.strip(), "is_heading": (
                "heading" in (paragraph.style.name if paragraph.style else "").lower()
                or "title" in (paragraph.style.name if paragraph.style else "").lower()
            )}
            for index, paragraph in enumerate(document.paragraphs)
            if paragraph.text.strip()
        ]
    else:
        if extension == ".pdf":
            pdf_bytes = file.file.read()
            try:
                output_paragraphs = [
                    {
                        **block,
                        "index": block["id"],
                        "style": "Normal",
                        "is_heading": block["kind"] == "heading",
                        "rewritable": block["kind"] in {"body", "label_paragraph"},
                    }
                    for block in extract_blocks(pdf_bytes)
                ]
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        else:
            output_paragraphs = _extract_text_document(file)
        source_paragraphs = [
            make_chunk(paragraph, index=int(paragraph["index"]), source_index=int(paragraph["index"]))
            for paragraph in output_paragraphs
        ]

    source_by_index = {int(paragraph["index"]): paragraph for paragraph in source_paragraphs}
    chunks = source_paragraphs if extension == ".pdf" else chunk_paragraphs(source_paragraphs)
    chunk_by_index = {int(paragraph["index"]): paragraph for paragraph in chunks}
    if requested_indices is not None and not requested_indices.issubset(chunk_by_index):
        raise HTTPException(status_code=400, detail="target_paragraphs contains an index outside the document.")
    eligible_indices = {
        index for index, paragraph in source_by_index.items()
        if not paragraph.get("is_heading", False)
        and paragraph.get("rewritable", True)
    }
    if doc_type == "conference_paper":
        sections = assign_sections(source_paragraphs)
        for paragraph, section in zip(source_paragraphs, sections):
            index = paragraph["index"]
            if section.lower() in _NON_BODY_SECTIONS | {"reference", "keywords"} or is_heading(paragraph):
                eligible_indices.discard(index)
            elif document is not None and not _plain_prose_paragraph(document.paragraphs[index]):
                eligible_indices.discard(index)
        if not eligible_indices:
            raise HTTPException(status_code=422, detail="No editable conference-paper prose was found.")
    if scope == "selected":
        selected_source_indices = {
            int(chunk_by_index[index]["source_index"])
            for index in (requested_indices or set())
            if index in chunk_by_index
        }
        eligible_indices &= selected_source_indices
    call_budget = {"used": 0}
    score_results = _score_paragraphs(
        chunks,
        call_budget,
    )
    if scope == "flagged":
        active_indices = {
            int(result["index"])
            for result in score_results
            if int(result["source_index"]) in eligible_indices
            and int(result["ai_likelihood"]) >= FLAG_THRESHOLD
        }
    else:
        active_indices = {
            int(result["index"])
            for result in score_results
            if int(result["source_index"]) in eligible_indices
        }

    if doc_type == "conference_paper" and not active_indices:
        raise HTTPException(status_code=422, detail="The selection contains no editable conference-paper prose.")
    pass_limit = {"light": 1, "standard": 2, "thorough": 3}[intensity]
    passes_used = 0
    original_chunk_texts = {index: str(chunk["text"]) for index, chunk in chunk_by_index.items()}
    for _ in range(pass_limit):
        if not active_indices:
            break
        candidates = []
        for index in sorted(active_indices):
            text = str(chunk_by_index[index]["text"])
            if extension == ".pdf":
                text = _rewriteable_text(chunk_by_index[index])
            candidates.append({"index": index, "text": text})

        rewrite_kwargs = {"pdf_mode": extension == ".pdf"}
        if "rejection_log" in inspect.signature(_gemini_rewrites).parameters:
            rewrite_kwargs["rejection_log"] = skipped_reasons
        rewrites = _gemini_rewrites(candidates, style, call_budget, **rewrite_kwargs)
        rewritten_indices = []
        for candidate in candidates:
            index = int(candidate["index"])
            rewritten_text = rewrites.get(index)
            if not rewritten_text:
                skipped_indices.append(index)
                if not any(item["chunk_id"] == index for item in skipped_reasons):
                    skipped_reasons.append({"chunk_id": index, "reason": "EMPTY", "detail": "no rewrite returned"})
                logger.error("Humanize skipped chunk %s: no rewrite returned", index)
                continue
            if extension == ".pdf":
                original_text = str(chunk_by_index[index]["text"])
                label_match = re.match(r"^((?:abstract|keywords?|index terms?)\s*[-—:])\s*", original_text, re.IGNORECASE)
                if label_match:
                    rewritten_text = f"{label_match.group(1)} {rewritten_text}"
            chunk_by_index[index]["text"] = rewritten_text
            rewritten_indices.append(index)
            rewritten_indices_all.add(index)

        passes_used += 1
        if not rewritten_indices:
            break
        rescored = _score_paragraphs(
            [chunk_by_index[index] for index in rewritten_indices],
            call_budget,
        )
        if passes_used >= pass_limit:
            break
        active_indices = {
            int(result["index"])
            for result in rescored
            if int(result["ai_likelihood"]) >= FLAG_THRESHOLD
        }

    for source_index, source_paragraph in source_by_index.items():
        rewritten_chunks = [
            chunk for chunk in chunk_by_index.values()
            if int(chunk["source_index"]) == source_index
        ]
        if not any(chunk["index"] in rewritten_indices_all for chunk in rewritten_chunks):
            continue
        source_paragraph["text"] = " ".join(str(chunk["text"]) for chunk in rewritten_chunks)
        if extension == ".docx" and source_paragraph["text"] != document.paragraphs[source_index].text:
            _apply_paragraph_text(document.paragraphs[source_index], str(source_paragraph["text"]))

    if active_indices and not rewritten_indices_all:
        top_reasons = ", ".join(dict.fromkeys(item["reason"] for item in skipped_reasons))[:200]
        if "LLM_RATE_LIMIT" in top_reasons:
            raise HTTPException(status_code=429, detail=f"No document chunks could be rewritten. {top_reasons}")
        if "LLM_UNAVAILABLE" in top_reasons:
            raise HTTPException(status_code=503, detail=f"No document chunks could be rewritten. {top_reasons}")
        raise HTTPException(status_code=502, detail=json.dumps({
            "message": f"No document chunks could be rewritten. {top_reasons}",
            "rejections": skipped_reasons,
        }))

    requested_output = extension[1:] if output_format == "same" else output_format
    pdf_report = {"rewritten": [], "skipped": []}
    if extension == ".pdf" and requested_output == "pdf":
        try:
            output_bytes, pdf_report = apply_rewrites(
                pdf_bytes or b"",
                {
                    index: _rewriteable_text(chunk_by_index[index])
                    for index in rewritten_indices_all
                },
            )
            rewritten_indices_all = set(pdf_report["rewritten"])
            skipped_indices.extend(item["id"] for item in pdf_report["skipped"])
            skipped_reasons.extend(
                {"chunk_id": item["id"], "reason": str(item["reason"]).upper(), "detail": ""}
                for item in pdf_report["skipped"]
            )
            fit_retry_candidates = [
                {"index": int(item["id"]), "text": _rewriteable_text({"text": original_chunk_texts[int(item["id"])]})}
                for item in pdf_report["skipped"]
                if item["reason"] == "DOES_NOT_FIT" and int(item["id"]) in original_chunk_texts
            ]
            if fit_retry_candidates:
                retry_rewrites = _gemini_rewrites(
                    fit_retry_candidates,
                    style,
                    call_budget,
                    pdf_mode=True,
                    rejection_log=skipped_reasons,
                )
                if retry_rewrites:
                    combined = {index: _rewriteable_text(chunk_by_index[index]) for index in rewritten_indices_all}
                    retry_bytes, retry_report = apply_rewrites(pdf_bytes or b"", {**combined, **retry_rewrites})
                    if retry_report["rewritten"]:
                        output_bytes = retry_bytes
                        rewritten_indices_all = set(retry_report["rewritten"])
                        skipped_ids = {int(item["id"]) for item in pdf_report["skipped"]}
                        skipped_ids -= rewritten_indices_all
                        skipped_indices = [index for index in skipped_indices if int(index) not in rewritten_indices_all]
                        skipped_indices.extend(sorted(skipped_ids))
                        skipped_reasons = [
                            item for item in skipped_reasons
                            if int(item["chunk_id"]) not in rewritten_indices_all
                        ]
                        skipped_reasons.extend(
                            {"chunk_id": item["id"], "reason": str(item["reason"]).upper(), "detail": ""}
                            for item in retry_report["skipped"]
                        )
        except Exception as exc:
            logger.exception("In-place PDF rewrite failed (%s): %s", type(exc).__name__, exc)
            output_bytes = b""
            if doc_type == "conference_paper" and output_format == "same":
                raise HTTPException(status_code=422, detail="Unable to preserve the PDF layout. Try the editable Word manuscript.") from exc
            output_fallback = "In-place PDF editing failed; returned DOCX."
            requested_output = "docx"
    else:
        output_bytes = b""
    if doc_type == "conference_paper" and not rewritten_indices_all:
        raise HTTPException(status_code=422, detail="No revised text could fit the original layout. Try the editable Word manuscript.")
    output = io.BytesIO()
    if requested_output == "txt":
        if extension == ".docx":
            text_bytes = "\n\n".join(
                paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()
            ).encode("utf-8")
        else:
            text_bytes = "\n\n".join(
                str(paragraph["text"]) for paragraph in source_by_index.values()
            ).encode("utf-8")
        output = io.BytesIO(text_bytes)
    elif extension == ".docx":
        document.save(output)
        output.seek(0)
    else:
        output = build_docx(list(source_by_index.values()))
    original_name = (file.filename or "document.docx").replace("\\", "/").rsplit("/", 1)[-1]
    original_stem = re.sub(r"[\x00-\x1f\x7f]", "_", original_name.rsplit(".", 1)[0]) or "document"
    if not output_bytes:
        output_bytes = output.getvalue()
    if requested_output == "pdf" and extension != ".pdf":
        try:
            output_bytes = convert_docx_to_pdf(output_bytes)
        except Exception as exc:
            logger.error("PDF conversion failed (%s): %s", type(exc).__name__, exc)
            output_fallback = "PDF conversion unavailable; returned DOCX."
            requested_output = "docx"
        output_name = f"{original_stem}_humanized.{requested_output}"
        media_type = "application/pdf" if requested_output == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif requested_output == "pdf":
        output_name = f"{original_stem}_humanized.pdf"
        media_type = "application/pdf"
    elif requested_output == "txt":
        output_name = f"{original_stem}_humanized.txt"
        media_type = "text/plain; charset=utf-8"
    else:
        output_name = f"{original_stem}_humanized.docx"
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    fallback_name = re.sub(r"[^A-Za-z0-9._-]", "_", output_name)
    encoded_name = quote(output_name, safe="!#$&+-.^_`|~")

    _record_document_history(
        user_id=str(current_user["id"]),
        title=original_stem,
        doc_type="humanized_upload",
        publisher_format=None,
        style=style,
        file_format=requested_output,
        file_bytes=output_bytes,
    )

    # Headings are never rewritten, citations are only restored from placeholders, and a citation mismatch leaves the paragraph untouched.
    return StreamingResponse(
        io.BytesIO(output_bytes),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{fallback_name}"; filename*=UTF-8\'\'{encoded_name}',
            "X-Skipped-Paragraphs": ",".join(str(index) for index in sorted(set(skipped_indices))),
            "X-Rewritten-Count": str(len(rewritten_indices_all)),
            "X-Skipped-Count": str(len(set(skipped_indices))),
            "X-Skipped-Reasons": json.dumps(skipped_reasons, separators=(",", ":")),
            "X-Passes-Used": str(passes_used),
            "X-LLM-Provider": str(call_budget.get("provider", "")),
            **({"X-Output-Fallback": output_fallback} if output_fallback else {}),
        },
    )


def _run_humanize_job(
    job_id: str,
    file_bytes: bytes,
    filename: str,
    options: dict[str, Any],
    user: dict[str, str | None],
) -> None:
    request_id = str(_humanize_jobs.get(job_id, {}).get("request_id") or uuid4())
    step = "extract"
    with _humanize_jobs_lock:
        job = _humanize_jobs[job_id]
        job.setdefault("progress", {"done": 0, "total": 0})
        job["status"] = "running"
        job["request_id"] = request_id
        job["step"] = step
        _persist_job(job_id)
    try:
        extracted = _extract_text_document(UploadFile(filename=filename, file=io.BytesIO(file_bytes)))
        with _humanize_jobs_lock:
            _humanize_jobs[job_id]["progress"]["total"] = len(extracted)
            _humanize_jobs[job_id]["step"] = "score"
            _persist_job(job_id)
        upload = UploadFile(filename=filename, file=io.BytesIO(file_bytes))
        step = "rewrite"
        response = _humanize_sync(file=upload, current_user=user, **options)
        async def read_body() -> bytes:
            return b"".join([chunk async for chunk in response.body_iterator])
        output = asyncio.run(read_body())
        headers = {key: value for key, value in response.headers.items()}
        rewritten = int(headers.get("x-rewritten-count", "0"))
        skipped = int(headers.get("x-skipped-count", "0"))
        total = rewritten + skipped
        warning = (
            f"Only {rewritten} of {total} selected paragraphs were rewritten."
            if total and rewritten * 2 < total else None
        )
        with _humanize_jobs_lock:
            _humanize_jobs[job_id].update(
                status="done",
                progress={"done": rewritten, "total": total},
                rewritten_count=rewritten,
                skipped_count=skipped,
                skipped_paragraphs=headers.get("x-skipped-paragraphs", ""),
                skipped_reasons=json.loads(headers.get("x-skipped-reasons", "[]")),
                passes_used=int(headers.get("x-passes-used", "0")),
                provider=headers.get("x-llm-provider", ""),
                warning=warning,
                output=output,
                headers=headers,
                media_type=response.media_type,
                filename=headers.get("content-disposition", filename),
                expires_at=time.time() + HUMANIZE_JOB_TTL_SECONDS,
            )
            _persist_job(job_id)
    except Exception as exc:
        detail = str(getattr(exc, "detail", exc))
        rejection_details = []
        if isinstance(exc, HTTPException) and isinstance(exc.detail, str):
            try:
                structured_detail = json.loads(exc.detail)
            except json.JSONDecodeError:
                structured_detail = None
            if isinstance(structured_detail, dict):
                detail = str(structured_detail.get("message", detail))
                rejection_details = structured_detail.get("rejections", [])
        code = _failure_code(exc, step)
        message = _safe_failure_message(code, detail)
        logger.exception("Humanize job %s request_id=%s step=%s error_code=%s: %s", job_id, request_id, step, code, exc)
        with _humanize_jobs_lock:
            _humanize_jobs[job_id].update(
                status="failed",
                step=step,
                error_code=code,
                error_message=str(message),
                error=_error_payload(code, str(message), request_id),
                skipped_reasons=rejection_details,
                expires_at=time.time() + HUMANIZE_JOB_TTL_SECONDS,
            )
            _persist_job(job_id)


@app.post("/api/humanize")
def humanize(
    file: UploadFile = File(...),
    style: str | None = Form(None),
    target_paragraphs: str | None = Form(None),
    doc_type: str | None = Form(None),
    scope: Literal["flagged", "all", "selected"] = Form("flagged"),
    intensity: Literal["light", "standard", "thorough"] = Form("standard"),
    output_format: Literal["same", "docx", "pdf", "txt"] = Form("same"),
    current_user: dict[str, str | None] = Depends(rate_limited_user),
    _quota: None = Depends(tool_quota_guard),
) -> dict[str, Any]:
    user_id = str(current_user["id"])
    _evict_expired_jobs()
    with _humanize_jobs_lock:
        if any(job["user_id"] == user_id and job["status"] in {"queued", "running"} for job in _humanize_jobs.values()):
            raise HTTPException(status_code=409, detail="A humanization job is already running for this user.")
    file_bytes = file.file.read()
    request_id = str(uuid4())
    if len(file_bytes) > MAX_HUMANIZE_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=_error_payload("FILE_TOO_LARGE", "The uploaded file exceeds the 25 MB limit.", request_id))
    job_id = str(uuid4())
    job = {
        "job_id": job_id,
        "user_id": user_id,
        "status": "queued",
        "progress": {"done": 0, "total": 0},
        "rewritten_count": 0,
        "skipped_count": 0,
        "skipped_paragraphs": "",
        "skipped_reasons": [],
        "passes_used": 0,
        "warning": None,
        "request_id": request_id,
        "step": "queued",
        "provider": "",
    }
    options = {
        "style": style,
        "target_paragraphs": target_paragraphs,
        "doc_type": doc_type,
        "scope": scope,
        "intensity": intensity,
        "output_format": output_format,
    }
    with _humanize_jobs_lock:
        _humanize_jobs[job_id] = job
        _persist_job(job_id)
    _humanize_executor.submit(_run_humanize_job, job_id, file_bytes, file.filename or "document.docx", options, current_user)
    return {"job_id": job_id, "status": "queued", "status_url": f"/api/humanize/{job_id}", "download_url": f"/api/humanize/{job_id}/download"}


def admin_user(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, str | None]:
    if not is_admin(current_user.get("email")):
        raise HTTPException(status_code=403, detail="Admin access only.")
    return current_user


MAX_PDF_TOOL_BYTES = 50 * 1024 * 1024
MAX_PDF_TOOL_TOTAL_BYTES = 150 * 1024 * 1024


def _read_pdf_tool_files(files: list[UploadFile] | None, kinds: tuple[str, ...]) -> list[tuple[str, bytes]]:
    read: list[tuple[str, bytes]] = []
    total = 0
    for upload in files or []:
        name = os.path.basename(upload.filename or "file")
        if _upload_extension(name) not in kinds:
            allowed = ", ".join(kind.lstrip(".").upper() for kind in kinds)
            raise HTTPException(status_code=400, detail=f"{name} is not a supported file. Use {allowed}.")
        data = upload.file.read(MAX_PDF_TOOL_BYTES + 1)
        if len(data) > MAX_PDF_TOOL_BYTES:
            raise HTTPException(status_code=413, detail=f"{name} is larger than 50 MB.")
        total += len(data)
        if total > MAX_PDF_TOOL_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="The files together are larger than 150 MB.")
        read.append((name, data))
    return read


@app.post("/api/pdf/{operation}")
def pdf_operation(
    operation: Literal["merge", "remove", "extract", "split", "insert", "rotate", "reorder", "images", "page-numbers", "watermark", "compress"],
    files: list[UploadFile] = File(...),
    insert_file: UploadFile | None = File(None),
    pages: str = Form(""),
    order: str = Form(""),
    angle: int = Form(90),
    split_mode: Literal["every", "ranges"] = Form("every"),
    split_value: str = Form("1"),
    after_page: int = Form(0),
    blank_pages: int = Form(0),
    page_size: Literal["a4", "letter", "fit"] = Form("a4"),
    position: str = Form("bottom-center"),
    start_number: int = Form(1),
    skip_first: bool = Form(False),
    number_format: str = Form("{n}"),
    watermark_text: str = Form(""),
    opacity: float = Form(0.15),
    current_user: dict[str, str | None] = Depends(get_current_user),
    _quota: None = Depends(tool_quota_guard),
) -> StreamingResponse:
    """Page operations on PDFs. Nothing is stored; the result is sent straight back."""
    images = operation == "images"
    uploads = _read_pdf_tool_files(files, (".jpg", ".jpeg", ".png") if images else (".pdf",))
    if not uploads:
        raise HTTPException(status_code=400, detail="Choose a file first.")
    first_name, first = uploads[0]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(first_name)[0]).strip("._-") or "document"
    media_type, extension = "application/pdf", "pdf"
    try:
        if operation == "merge":
            output, suffix = pdf_tools.merge(uploads), "merged"
        elif operation == "images":
            output, suffix = pdf_tools.images_to_pdf(uploads, page_size), "images"
        elif operation == "remove":
            output, suffix = pdf_tools.remove_pages(first, pages), "pages_removed"
        elif operation == "extract":
            output, suffix = pdf_tools.extract_pages(first, pages), "extracted"
        elif operation == "split":
            output, suffix = pdf_tools.split(first, split_mode, split_value, base), "split"
            media_type, extension = "application/zip", "zip"
        elif operation == "insert":
            extra = _read_pdf_tool_files([insert_file], (".pdf",))[0][1] if insert_file is not None and insert_file.filename else None
            output, suffix = pdf_tools.insert_pages(first, after_page, extra, blank_pages), "pages_added"
        elif operation == "rotate":
            output, suffix = pdf_tools.rotate_pages(first, pages or "all", angle), "rotated"
        elif operation == "reorder":
            output, suffix = pdf_tools.reorder_pages(first, order), "reordered"
        elif operation == "page-numbers":
            output, suffix = pdf_tools.add_page_numbers(first, position, start_number, skip_first, number_format), "numbered"
        elif operation == "watermark":
            output, suffix = pdf_tools.add_watermark(first, watermark_text, opacity), "watermarked"
        else:
            output, suffix = pdf_tools.compress(first), "compressed"
    except PdfToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    headers = {"Content-Disposition": f'attachment; filename="{base}_{suffix}.{extension}"', "X-Output-Bytes": str(len(output))}
    if extension == "pdf":
        try:
            with pymupdf.open(stream=output, filetype="pdf") as result:
                headers["X-Page-Count"] = str(result.page_count)
        except Exception:
            pass
    return StreamingResponse(io.BytesIO(output), media_type=media_type, headers=headers)


@app.get("/api/usage/me")
def my_usage(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    """How many uses of each tool this user has left in the current hour."""
    unlimited = _has_unlimited_use(current_user) or not quota.enabled
    return {
        "plan": _plan_of(current_user),
        "pro_until": to_iso(plan_store.until(str(current_user["id"]))) if _plan_of(current_user) == PRO else None,
        "is_admin": is_admin(current_user.get("email")),
        "limit": quota.limit,
        "window_seconds": quota.window,
        "unlimited": unlimited,
        "tools": quota.status(str(current_user["id"])),
    }


def _profiles_from_supabase() -> list[dict[str, Any]] | None:
    supabase_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not service_role_key:
        return None
    try:
        client = _get_supabase_admin_client(supabase_url, service_role_key)
        response = client.table("profiles").select("id, full_name, role, created_at").order("created_at", desc=True).limit(2000).execute()
        return list(response.data or [])
    except Exception:
        logger.exception("Unable to read profiles for the admin user list.")
        return None


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _auth_users_from_supabase() -> list[dict[str, Any]] | None:
    """Every account in Supabase Auth (everyone who has signed up), via the service-role key. Names only, no emails."""
    supabase_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not service_role_key:
        return None
    try:
        client = _get_supabase_admin_client(supabase_url, service_role_key)
        accounts: list[dict[str, Any]] = []
        for page in range(1, 51):
            batch = client.auth.admin.list_users(page=page, per_page=1000) or []
            for account in batch:
                metadata = getattr(account, "user_metadata", None) or {}
                app_metadata = getattr(account, "app_metadata", None) or {}
                accounts.append({
                    "id": str(account.id),
                    "full_name": str(metadata.get("full_name") or "").strip()[:120] if isinstance(metadata, dict) else "",
                    "role": str(metadata.get("role") or "").strip()[:40] if isinstance(metadata, dict) else "",
                    "created_at": _iso(getattr(account, "created_at", None)),
                    "last_sign_in_at": _iso(getattr(account, "last_sign_in_at", None)),
                    "plan": plan_from_metadata(app_metadata),
                    "pro_until": to_iso(until_from_metadata(app_metadata)),
                    "payments": app_metadata.get("payments", []) if isinstance(app_metadata, dict) else [],
                })
            if len(batch) < 1000:
                break
        return accounts
    except Exception:
        logger.exception("Unable to list Supabase Auth users for the admin page.")
        return None


ADMIN_USER_FIELDS = ("id", "name", "role", "plan", "pro_until", "joined", "last_active", "last_sign_in", "tool_uses")


@app.get("/api/admin/users")
def admin_users(current_user: dict[str, str | None] = Depends(admin_user)) -> dict[str, Any]:
    """Everyone who has signed up (or, without Supabase, used this server): names, roles and plans. No emails."""
    accounts = _auth_users_from_supabase()
    source = "supabase-auth"
    if accounts is None:
        accounts = _profiles_from_supabase()
        source = "supabase" if accounts is not None else "activity"
    users = merge_with_profiles(user_directory.all(), accounts)
    local_plans = plan_store.all()
    for user in users:
        local = local_plans.get(user["id"]) or {}
        if not user.get("plan"):
            user["plan"] = local.get("plan") or FREE
            user["pro_until"] = to_iso(local.get("until"))
        if user["plan"] != PRO:
            user["pro_until"] = None
    return {
        "source": source,
        "total": len(users),
        "pro": sum(1 for user in users if user["plan"] == PRO),
        "users": [{key: user.get(key) for key in ADMIN_USER_FIELDS} for user in users],
    }


class PlanChange(BaseModel):
    plan: str


@app.post("/api/admin/users/{user_id}/plan")
def set_user_plan(user_id: str, change: PlanChange, current_user: dict[str, str | None] = Depends(admin_user)) -> dict[str, Any]:
    """Give a user the Pro plan (no hourly limit) or move them back to Free. Admin only."""
    if not valid_user_id(user_id):
        raise HTTPException(status_code=400, detail="That user id is not valid.")
    if change.plan not in PLANS:
        raise HTTPException(status_code=400, detail="Plan must be 'free' or 'pro'.")
    supabase_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    saved_to = "server"
    if supabase_url and service_role_key:
        try:
            client = _get_supabase_admin_client(supabase_url, service_role_key)
            client.auth.admin.update_user_by_id(user_id, {"app_metadata": {"plan": change.plan, "pro_until": None}})
            saved_to = "supabase"
        except Exception as exc:
            logger.exception("Unable to save the plan in Supabase.")
            raise HTTPException(status_code=502, detail="Supabase did not save the plan. Check that the user exists and try again.") from exc
    plan_store.set(user_id, change.plan, by=str(current_user.get("id") or ""))
    return {"id": user_id, "plan": change.plan, "saved_to": saved_to}


def _supabase_admin_or_none() -> Client | None:
    supabase_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not service_role_key:
        return None
    return _get_supabase_admin_client(supabase_url, service_role_key)


def _grant_paid_pro(
    user_id: str,
    payment_id: str,
    order_id: str,
    amount: int | None,
    days: int,
    plan_id: str,
    raise_on_duplicate: bool = False,
) -> str | None:
    """Add one paid Pro period to the user. Each payment is applied once. Returns the new end date (ISO), or None when
    the user already has Pro with no end date (given by an admin)."""
    now = time.time()
    if not payment_log.claim(payment_id, {"user_id": user_id, "order_id": order_id, "amount": amount, "days": days, "plan_id": plan_id}):
        if raise_on_duplicate:
            raise BillingError("This payment has already been used.", 409)
        until = plan_store.until(user_id)
        return to_iso(until)
    try:
        client = _supabase_admin_or_none()
        if client is not None:
            account = client.auth.admin.get_user_by_id(user_id).user
            metadata = dict(getattr(account, "app_metadata", None) or {})
            existing_payments = metadata.get("payments") if isinstance(metadata.get("payments"), list) else []
            already_used = metadata.get("last_payment_id") == payment_id or any(
                isinstance(entry, dict) and entry.get("payment_id") == payment_id
                for entry in existing_payments
            )
            if already_used:
                if raise_on_duplicate:
                    raise BillingError("This payment has already been used.", 409)
                return metadata.get("pro_until")
            current_plan = plan_from_metadata(metadata)
            current_until = until_from_metadata(metadata)
            if current_plan == PRO and current_until is None:
                new_until = None  # admin-given Pro has no end date; keep it that way
            else:
                start = current_until if current_plan == PRO and current_until and current_until > now else now
                new_until = start + days * 86400
            pro_until = to_iso(new_until)
            payment_entry = {
                "payment_id": payment_id,
                "order_id": order_id,
                "plan_id": plan_id,
                "days": days,
                "amount_inr": (amount or 0) / 100,
                "paid_at": to_iso(now),
                "pro_until": pro_until,
            }
            client.auth.admin.update_user_by_id(user_id, {
                "app_metadata": {
                    "plan": PRO,
                    "pro_until": pro_until,
                    "last_payment_id": payment_id,
                    "payments": [payment_entry, *existing_payments[:19]],
                },
            })
        else:
            current_plan = plan_store.get(user_id)
            current_until = plan_store.until(user_id)
            if current_plan == PRO and current_until is None:
                new_until = None
            else:
                start = current_until if current_until and current_until > now else now
                new_until = start + days * 86400
        plan_store.set(user_id, PRO, by=f"razorpay:{payment_id}", until=new_until)
        return to_iso(new_until)
    except BillingError:
        raise
    except Exception:
        payment_log.forget(payment_id)
        raise


@app.get("/api/billing/config")
def billing_config() -> dict[str, Any]:
    """Whether payments are on, the price and the public Razorpay key id (never the secret)."""
    return billing.public_config()


@app.get("/api/billing/me")
def billing_me(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    """The signed-in user's plan and payment history. Supabase is authoritative when configured."""
    user_id = str(current_user["id"])
    client = _supabase_admin_or_none()
    if client is not None:
        account = client.auth.admin.get_user_by_id(user_id).user
        metadata = getattr(account, "app_metadata", None) or {}
        payments = metadata.get("payments", []) if isinstance(metadata, dict) else []
        return {
            "plan": plan_from_metadata(metadata) or FREE,
            "pro_until": to_iso(until_from_metadata(metadata)),
            "payments": payments if isinstance(payments, list) else [],
        }
    return {
        "plan": plan_store.get(user_id),
        "pro_until": to_iso(plan_store.until(user_id)),
        "payments": [],
    }


class BillingOrderRequest(BaseModel):
    plan_id: str = "pro_30"


@app.post("/api/billing/order")
def billing_order(
    request: BillingOrderRequest | None = Body(default=None),
    current_user: dict[str, str | None] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        plan_id = request.plan_id if request else "pro_30"
        order = billing.create_order(str(current_user["id"]), plan_id)
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    order["name"] = current_user.get("name") or ""
    order["email"] = current_user.get("email") or ""
    return order


class PaymentConfirmation(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class PaymentClaimRequest(BaseModel):
    payment_id: str


def _plan_from_order(order: dict[str, Any]) -> tuple[dict[str, Any], int]:
    plan_id = str((order.get("notes") or {}).get("plan") or "")
    try:
        plan = billing.plan_for_id(plan_id)
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    amount_paid = order.get("amount_paid")
    amount = amount_paid if amount_paid is not None else order.get("amount")
    if amount != plan["price_inr"] * 100:
        raise HTTPException(status_code=400, detail="The order amount does not match the selected Pro plan.")
    return plan, int(amount)


@app.post("/api/billing/verify")
def billing_verify(payment: PaymentConfirmation, current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    """Check the signature Razorpay Checkout returned, confirm the order is this user's, then give Pro."""
    if not billing.settings()["enabled"]:
        raise HTTPException(status_code=503, detail="Payments are not set up on this server yet.")
    if not billing.payment_signature_ok(payment.razorpay_order_id, payment.razorpay_payment_id, payment.razorpay_signature):
        raise HTTPException(status_code=400, detail="The payment could not be verified. If money was taken, it will be refunded or applied automatically; contact the admin with your payment id.")
    user_id = str(current_user["id"])
    try:
        order = billing.fetch_order(payment.razorpay_order_id)
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if str((order.get("notes") or {}).get("user_id") or "") != user_id:
        raise HTTPException(status_code=403, detail="This payment belongs to a different account.")
    plan, amount = _plan_from_order(order)
    try:
        until = _grant_paid_pro(user_id, payment.razorpay_payment_id, payment.razorpay_order_id, amount, plan["days"], plan["id"])
    except Exception as exc:
        logger.exception("Payment %s verified but Pro could not be saved.", payment.razorpay_payment_id)
        raise HTTPException(status_code=502, detail="Your payment went through but Pro could not be saved yet. It will be applied automatically; if not, contact the admin with your payment id.") from exc
    return {"plan": PRO, "pro_until": until, "payment_id": payment.razorpay_payment_id}


@app.post("/api/billing/claim")
def billing_claim(payment: PaymentClaimRequest, current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    """Claim a captured Razorpay payment made through the public payment page."""
    user_id = str(current_user["id"])
    try:
        claim_limiter.check(user_id, per_minute=0, per_hour=5, per_day=0)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many payment claim attempts. Please try again in an hour.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    if re.fullmatch(r"pay_[A-Za-z0-9]{10,30}", payment.payment_id) is None:
        raise HTTPException(status_code=400, detail="Payment ID must start with pay_ and contain 10 to 30 letters or numbers.")
    if not billing.settings()["enabled"]:
        raise HTTPException(status_code=503, detail="Payments are not set up on this server yet.")
    try:
        payment_data = billing.fetch_payment(payment.payment_id)
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if payment_data.get("status") != "captured" or payment_data.get("currency") != "INR":
        raise HTTPException(status_code=400, detail="This payment is not complete yet.")
    try:
        created_at = float(payment_data.get("created_at"))
    except (TypeError, ValueError):
        created_at = 0
    now = time.time()
    if created_at < now - 7 * 86400 or created_at > now:
        raise HTTPException(status_code=400, detail="This payment is older than 7 days.")
    account_email = str(payment_data.get("email") or "").strip().lower()
    user_email = str(current_user.get("email") or "").strip().lower()
    if not account_email or account_email != user_email:
        raise HTTPException(
            status_code=403,
            detail="This payment was made with a different email. Pay again using your account email, or contact the admin.",
        )
    try:
        plan = billing.plan_for_amount(payment_data.get("amount"))
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    amount = int(payment_data["amount"])
    try:
        until = _grant_paid_pro(
            user_id,
            payment.payment_id,
            str(payment_data.get("order_id") or ""),
            amount,
            plan["days"],
            plan["id"],
            raise_on_duplicate=True,
        )
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Payment %s claimed but Pro could not be saved.", payment.payment_id)
        raise HTTPException(status_code=502, detail="Your payment went through but Pro could not be saved yet. Contact the admin with your payment id.") from exc
    return {"plan": PRO, "pro_until": until, "days": plan["days"]}


@app.post("/api/billing/webhook")
async def billing_webhook(request: Request) -> dict[str, str]:
    """Razorpay calls this for payment.captured / order.paid. Checked with RAZORPAY_WEBHOOK_SECRET."""
    body = await request.body()
    if not billing.webhook_signature_ok(body, request.headers.get("X-Razorpay-Signature", "")):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")
    try:
        event = json.loads(body or b"{}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook body.") from exc
    if event.get("event") not in ("payment.captured", "order.paid"):
        return {"status": "ignored"}
    payload = event.get("payload") or {}
    payment_entity = (payload.get("payment") or {}).get("entity") or {}
    order_entity = (payload.get("order") or {}).get("entity") or {}
    payment_id = str(payment_entity.get("id") or "")
    order_id = str(payment_entity.get("order_id") or order_entity.get("id") or "")
    if not payment_id or not order_id:
        return {"status": "ignored"}
    try:
        order = billing.fetch_order(order_id)
    except BillingError:
        logger.exception("Webhook could not fetch order %s.", order_id)
        raise HTTPException(status_code=502, detail="Could not read the order.")
    notes = order.get("notes") or {}
    user_id = str(notes.get("user_id") or "") if isinstance(notes, dict) else ""
    if not valid_user_id(user_id):
        return {"status": "ignored"}
    plan, amount = _plan_from_order(order)
    try:
        _grant_paid_pro(user_id, payment_id, order_id, amount, plan["days"], plan["id"])
    except Exception as exc:
        logger.exception("Webhook could not give Pro for payment %s.", payment_id)
        raise HTTPException(status_code=502, detail="Could not save the plan; Razorpay will retry.") from exc
    return {"status": "ok"}


@app.get("/api/admin/payments")
def admin_payments(current_user: dict[str, str | None] = Depends(admin_user)) -> dict[str, Any]:
    """Recent Pro payments on this server: who (name), amount and date. No card or UPI details are ever stored."""
    accounts = _auth_users_from_supabase()
    rows = []
    if accounts is not None:
        for account in accounts:
            name = account.get("full_name") or "Unnamed user"
            for payment in account.get("payments") or []:
                if isinstance(payment, dict):
                    rows.append({
                        **payment,
                        "name": name,
                        "at": payment.get("paid_at"),
                    })
        rows.sort(key=lambda row: str(row.get("paid_at") or ""), reverse=True)
        rows = rows[:200]
    else:
        names = {user["id"]: user.get("name") or "" for user in user_directory.all()}
        for record in payment_log.recent():
            rows.append({
                "payment_id": record.get("payment_id"),
                "name": names.get(str(record.get("user_id")), "") or "Unnamed user",
                "amount_inr": (record.get("amount") or 0) / 100 if record.get("amount") else None,
                "days": record.get("days"),
                "at": record.get("at"),
            })
    return {"payments": rows, "billing": billing.public_config()}


@app.get("/api/admin/me")
def admin_me(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, bool]:
    return {"is_admin": is_admin(current_user.get("email"))}


@app.get("/api/admin/stats")
def admin_stats(current_user: dict[str, str | None] = Depends(admin_user)) -> dict[str, Any]:
    """Server health for the admin page: provider keys, request counts, storage and limits. No paper content."""
    return {
        "usage": usage.snapshot(),
        "providers": get_router(client_factory=_get_gemini_client).status(),
        "jobs": {"humanize_jobs_in_memory": len(_humanize_jobs), "paper_drafts_in_memory": len(PAPER_DRAFTS)},
        "config": {
            "supabase_configured": bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY")),
            "pdf_conversion_available": bool(shutil.which("soffice")),
            "rate_limit_per_minute": os.getenv("RATE_LIMIT_PER_MINUTE", "20"),
            "rate_limit_per_day": os.getenv("RATE_LIMIT_PER_DAY", "300"),
            "tool_limit_per_hour": quota.limit,
            "tool_limit_window_seconds": quota.window,
            "crossref_mailto_set": bool(os.getenv("CROSSREF_MAILTO")),
            "languagetool_url": os.getenv("LANGUAGETOOL_URL", "https://api.languagetool.org/v2/check"),
        },
    }


@app.get("/api/providers/status")
def providers_status(current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    return {"providers": get_router(client_factory=_get_gemini_client).status()}


@app.get("/api/humanize/{job_id}")
def humanize_status(job_id: str, current_user: dict[str, str | None] = Depends(get_current_user)) -> dict[str, Any]:
    with _humanize_jobs_lock:
        job = _humanize_jobs.get(job_id)
        if not job or job["user_id"] != str(current_user["id"]):
            raise HTTPException(status_code=404, detail="Humanization job not found.")
        result = {key: value for key, value in job.items() if key not in {"user_id", "output", "headers", "media_type", "filename"}}
        result["status_url"] = f"/api/humanize/{job_id}"
        result["download_url"] = f"/api/humanize/{job_id}/download"
        if job["status"] == "failed":
            result.update(_error_payload(job.get("error_code", "UNKNOWN"), job.get("error_message", "Humanization failed."), job.get("request_id", "")))
        return result


@app.get("/api/humanize/{job_id}/download")
def humanize_download(job_id: str, current_user: dict[str, str | None] = Depends(get_current_user)) -> StreamingResponse:
    with _humanize_jobs_lock:
        job = _humanize_jobs.get(job_id)
        if not job or job["user_id"] != str(current_user["id"]) or job["status"] != "done":
            raise HTTPException(status_code=404, detail="Humanized file is not ready.")
        if job.get("expires_at", 0) < time.time():
            raise HTTPException(status_code=410, detail="This humanized file has expired.")
        return StreamingResponse(io.BytesIO(job["output"]), media_type=job["media_type"], headers=job["headers"])