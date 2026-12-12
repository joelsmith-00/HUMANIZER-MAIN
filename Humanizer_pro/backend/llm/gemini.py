from __future__ import annotations

from typing import Any, Callable

from google import genai
from google.genai import types

from .client import LLMClient


class GeminiClient(LLMClient):
    provider = "gemini"

    def __init__(self, api_key: str, model: str, client_factory: Callable[[str], Any] | None = None):
        self.model = model
        self._client = (client_factory or (lambda key: genai.Client(api_key=key)))(api_key)

    def _generate(self, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048) -> str:
        config_kwargs: dict[str, Any] = {
            "temperature": 0,
            "max_output_tokens": max_output_tokens,
        }
        if schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_schema"] = schema
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )
        return response.text or ""

    def generate_json(self, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048) -> str:
        return self._generate(prompt, schema=schema, max_output_tokens=max_output_tokens)

    def generate_text(self, prompt: str, *, max_output_tokens: int = 2048) -> str:
        return self._generate(prompt, max_output_tokens=max_output_tokens)
