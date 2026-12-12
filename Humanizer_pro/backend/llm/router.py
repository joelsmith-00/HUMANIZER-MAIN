from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any
import httpx

from .client import LLMClient
from .gemini import GeminiClient
from .openai_compatible import OpenAICompatibleClient

logger = logging.getLogger(__name__)
DEFAULT_PROVIDERS = {
    "rewrite": "groq,gemini",
    "paper": "groq,gemini",
    "classification": "groq,gemini",
    "scoring": "groq,gemini",
    "report_scoring": "gemini,groq",
}


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key: str
    rpm: int
    rpd: int
    tpm: int
    tpd: int


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


class Budget:
    def __init__(self) -> None:
        self.events: dict[str, deque[tuple[float, int]]] = defaultdict(deque)
        self.lock = threading.Lock()

    def allowed(self, provider: str, config: ProviderConfig, estimated_tokens: int) -> bool:
        now = time.time()
        with self.lock:
            events = self.events[provider]
            while events and events[0][0] < now - 86400:
                events.popleft()
            minute_requests = sum(1 for timestamp, _ in events if timestamp >= now - 60)
            minute_tokens = sum(tokens for timestamp, tokens in events if timestamp >= now - 60)
            day_tokens = sum(tokens for _, tokens in events)
            return (
                (not config.rpm or minute_requests < config.rpm)
                and (not config.tpm or minute_tokens + estimated_tokens <= config.tpm)
                and (not config.tpd or day_tokens + estimated_tokens <= config.tpd)
                and (not config.rpd or len(events) < config.rpd)
            )

    def record(self, provider: str, tokens: int) -> None:
        with self.lock:
            self.events[provider].append((time.time(), max(0, tokens)))

    def remaining_day(self, provider: str, config: ProviderConfig) -> int | None:
        if not config.tpd:
            return None
        now = time.time()
        with self.lock:
            used = sum(tokens for timestamp, tokens in self.events[provider] if timestamp >= now - 86400)
        return max(0, config.tpd - used)


def _configs() -> dict[str, ProviderConfig]:
    return {
        "groq": ProviderConfig(
            "groq", "https://api.groq.com/openai/v1", os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            os.getenv("GROQ_API_KEY", ""), _int_env("GROQ_RPM", 0), _int_env("GROQ_RPD", 0),
            _int_env("GROQ_TPM", 0), _int_env("GROQ_TPD", 0),
        ),
        "openrouter": ProviderConfig(
            "openrouter", "https://openrouter.ai/api/v1", os.getenv("OPENROUTER_MODEL", ""),
            os.getenv("OPENROUTER_API_KEY", ""), _int_env("OPENROUTER_RPM", 0), _int_env("OPENROUTER_RPD", 0),
            _int_env("OPENROUTER_TPM", 0), _int_env("OPENROUTER_TPD", 0),
        ),
        "gemini": ProviderConfig(
            "gemini", "", os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            os.getenv("GEMINI_API_KEY", ""), _int_env("GEMINI_RPM", 0), _int_env("GEMINI_RPD", 0),
            _int_env("GEMINI_TPM", 0), _int_env("GEMINI_TPD", 0),
        ),
    }


def _clean_json(text: str) -> str:
    return re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip(), flags=re.IGNORECASE)


class LLMRouter:
    def __init__(self, configs: dict[str, ProviderConfig] | None = None, client_factory: Any = None):
        self.configs = configs or _configs()
        self.budget = Budget()
        self.client_factory = client_factory
        self.clients: dict[str, LLMClient] = {}

    def providers(self, task: str) -> list[str]:
        raw = os.getenv(f"{task.upper()}_PROVIDERS", DEFAULT_PROVIDERS.get(task, "groq,gemini"))
        return [name.strip().lower() for name in raw.split(",") if name.strip()]

    def _client(self, name: str) -> LLMClient:
        if name not in self.clients:
            config = self.configs[name]
            if name == "gemini":
                factory = self.client_factory
                self.clients[name] = GeminiClient(config.api_key, config.model, factory)
            else:
                self.clients[name] = OpenAICompatibleClient(name, config.base_url, config.api_key, config.model)
        return self.clients[name]

    def _call(self, task: str, method: str, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048) -> tuple[str, str]:
        estimated = max(1, len(prompt.split()) + max_output_tokens)
        last_error: Exception | None = None
        for name in self.providers(task):
            config = self.configs.get(name)
            if not config or not config.api_key or not config.model:
                continue
            if not self.budget.allowed(name, config, estimated):
                logger.info("LLM provider=%s task=%s skipped=budget", name, task)
                continue
            client = self._client(name)
            for attempt in range(2):
                try:
                    text = getattr(client, method)(prompt, schema=schema, max_output_tokens=max_output_tokens) if method == "generate_json" else client.generate_text(prompt, max_output_tokens=max_output_tokens)
                    self.budget.record(name, estimated)
                    if method == "generate_json":
                        json.loads(_clean_json(text))
                    logger.info("LLM provider=%s task=%s handled=true", name, task)
                    return text, name
                except Exception as exc:
                    last_error = exc
                    status = getattr(exc, "status_code", getattr(exc, "status", None))
                    if status is None and hasattr(exc, "response"):
                        status = getattr(exc.response, "status_code", None)
                    retry_after = getattr(getattr(exc, "response", None), "headers", {}).get("retry-after")
                    retryable = status in (429, 503, 504) or isinstance(exc, (TimeoutError, httpx.TimeoutException))
                    logger.warning("LLM provider=%s task=%s attempt=%s failed=%s", name, task, attempt + 1, type(exc).__name__)
                    if retryable and attempt == 0:
                        try:
                            delay = min(10, float(retry_after)) if retry_after else 2.0
                        except (TypeError, ValueError):
                            delay = 2.0
                        time.sleep(delay)
                        continue
                    break
        raise RuntimeError(f"No configured LLM provider succeeded for {task}: {last_error}")

    def generate_json(self, task: str, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048) -> tuple[str, str]:
        try:
            return self._call(task, "generate_json", prompt, schema=schema, max_output_tokens=max_output_tokens)
        except Exception:
            retry_prompt = prompt + "\nReturn only valid JSON. Do not include markdown or commentary."
            return self._call(task, "generate_json", retry_prompt, schema=schema, max_output_tokens=max_output_tokens)

    def generate_text(self, task: str, prompt: str, *, max_output_tokens: int = 2048) -> tuple[str, str]:
        return self._call(task, "generate_text", prompt, max_output_tokens=max_output_tokens)

    def status(self) -> list[dict[str, Any]]:
        result = []
        for name, config in self.configs.items():
            result.append({
                "provider": name,
                "configured": bool(config.api_key and config.model),
                "model": config.model,
                "remaining_estimated_daily_tokens": self.budget.remaining_day(name, config),
            })
        return result


_router: LLMRouter | None = None


def get_router(client_factory: Any = None) -> LLMRouter:
    global _router
    if _router is None:
        _router = LLMRouter(client_factory=client_factory)
    return _router
