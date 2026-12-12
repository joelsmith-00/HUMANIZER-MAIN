import json
import os
import unittest
from unittest.mock import patch

from llm.router import LLMRouter, ProviderConfig


class FakeClient:
    def __init__(self, values):
        self.values = iter(values)

    def generate_json(self, _prompt, **_kwargs):
        value = next(self.values)
        if isinstance(value, Exception):
            raise value
        return value


def configs():
    return {
        "groq": ProviderConfig("groq", "", "groq-model", "groq-key", 0, 0, 0, 0),
        "gemini": ProviderConfig("gemini", "", "gemini-model", "gemini-key", 0, 0, 0, 0),
    }


class LLMRoutingTests(unittest.TestCase):
    def test_groq_first_for_standard_tasks(self):
        for task in ("rewrite", "paper", "classification", "scoring"):
            with self.subTest(task=task):
                router = LLMRouter(configs=configs())
                router.clients = {
                    "groq": FakeClient([json.dumps({"provider": "groq"})]),
                    "gemini": FakeClient([json.dumps({"provider": "gemini"})]),
                }
                with patch.dict(os.environ, {}, clear=True):
                    text, provider = router.generate_json(task, "return json")
                self.assertEqual(provider, "groq")
                self.assertEqual(json.loads(text)["provider"], "groq")

    def test_gemini_answers_when_groq_errors(self):
        router = LLMRouter(configs=configs())
        router.clients = {
            "groq": FakeClient([RuntimeError("groq failed"), RuntimeError("groq failed")]),
            "gemini": FakeClient([json.dumps({"provider": "gemini"})]),
        }
        with patch.dict(os.environ, {}, clear=True):
            text, provider = router.generate_json("rewrite", "return json")
        self.assertEqual(provider, "gemini")
        self.assertEqual(json.loads(text)["provider"], "gemini")

    def test_gemini_answers_when_groq_is_over_budget(self):
        router = LLMRouter(configs=configs())
        router.clients = {
            "groq": FakeClient([]),
            "gemini": FakeClient([json.dumps({"provider": "gemini"})]),
        }
        router.budget.allowed = lambda provider, _config, _estimated: provider != "groq"
        with patch.dict(os.environ, {}, clear=True):
            text, provider = router.generate_json("scoring", "return json")
        self.assertEqual(provider, "gemini")
        self.assertEqual(json.loads(text)["provider"], "gemini")

    def test_report_scoring_tries_gemini_first(self):
        router = LLMRouter(configs=configs())
        router.clients = {
            "groq": FakeClient([json.dumps({"provider": "groq"})]),
            "gemini": FakeClient([json.dumps({"provider": "gemini"})]),
        }
        with patch.dict(os.environ, {}, clear=True):
            text, provider = router.generate_json("report_scoring", "return json")
        self.assertEqual(provider, "gemini")
        self.assertEqual(json.loads(text)["provider"], "gemini")
