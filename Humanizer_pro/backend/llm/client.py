from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LLMClient(ABC):
    provider: str
    model: str

    @abstractmethod
    def generate_json(self, prompt: str, *, schema: Any = None, max_output_tokens: int = 2048) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate_text(self, prompt: str, *, max_output_tokens: int = 2048) -> str:
        raise NotImplementedError
