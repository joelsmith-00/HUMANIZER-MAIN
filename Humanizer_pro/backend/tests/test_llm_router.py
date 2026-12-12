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


class RouterTests(unittest.TestCase):
    def test_falls_back_after_rate_limit_and_bad_json(self):
        configs = {
            "first": ProviderConfig("first", "", "model", "key", 0, 0, 0, 0),
            "second": ProviderConfig("second", "", "model", "key", 0, 0, 0, 0),
        }
        router = LLMRouter(configs=configs)
        class RateLimit(Exception):
            status_code = 429

        router.clients = {
            "first": FakeClient([RateLimit("429"), RateLimit("429")]),
            "second": FakeClient(["not json", json.dumps({"ok": True})]),
        }
        with patch.dict(os.environ, {"REWRITE_PROVIDERS": "first,second"}):
            text, provider = router.generate_json("rewrite", "return json")
        self.assertEqual(provider, "second")
        self.assertEqual(json.loads(text)["ok"], True)

    def test_status_reports_configuration_and_budget(self):
        configs = {"first": ProviderConfig("first", "", "model", "key", 0, 0, 0, 100)}
        router = LLMRouter(configs=configs)
        self.assertEqual(router.status()[0]["configured"], True)
        self.assertEqual(router.status()[0]["remaining_estimated_daily_tokens"], 100)
