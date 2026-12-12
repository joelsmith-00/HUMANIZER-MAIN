from __future__ import annotations

import httpx
from typing import Any

from .client import LLMClient


class OpenAICompatibleClient(LLMClient):
    def __init__(self, provider: str, base_url: str, api_key: str, model: str, timeout: float = 90):
        self.provider = provider
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, prompt: str, *, json_mode: bool, max_output_tokens: int) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": max_output_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json=body,
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return str(payload["choices"][0]["message"]["content"])

    def generate_json(self, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048) -> str:
        return self._request(prompt, json_mode=True, max_output_tokens=max_output_tokens)

    def generate_text(self, prompt: str, *, max_output_tokens: int = 2048) -> str:
        return self._request(prompt, json_mode=False, max_output_tokens=max_output_tokens)
