import os
import sys
import io
from types import SimpleNamespace

import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import main
from docx import Document


class FakeGemini:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.models = self

    def generate_content(self, **_kwargs):
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


def response(items, finish_reason="STOP"):
    return SimpleNamespace(
        text=__import__("json").dumps(items),
        candidates=[SimpleNamespace(finish_reason=finish_reason)],
    )


def paragraphs():
    return [
        {"index": 0, "text": "The original paragraph contains 2024 units and __CITE_0__."},
        {"index": 1, "text": "Another original paragraph contains 17% growth and __CITE_1__."},
    ]


class RewriteRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.original_client_factory = main._get_gemini_client
        self.original_key = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = "test"

    def tearDown(self):
        main._get_gemini_client = self.original_client_factory
        if self.original_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = self.original_key

    def test_missing_items_are_recovered_by_id(self):
        client = FakeGemini([
            response([{"id": 0, "text": "A rewritten paragraph contains __FACT_N0__ units and __CITE_0__."}]),
            response([{"id": 1, "text": "A rewritten paragraph contains __FACT_N0__ growth and __CITE_1__."}]),
        ])
        main._get_gemini_client = lambda _key: client
        rewrites = main._gemini_rewrites(paragraphs(), "academic", {"used": 0})
        self.assertEqual(set(rewrites), {0, 1})

    def test_truncated_response_is_split_and_retried(self):
        client = FakeGemini([
            response([{"id": 0, "text": "A rewritten paragraph contains __FACT_N0__ units and __CITE_0__"}], "MAX_TOKENS"),
            response([{"id": 0, "text": "A rewritten paragraph contains __FACT_N0__ units and __CITE_0__."}]),
            response([{"id": 1, "text": "A rewritten paragraph contains __FACT_N0__ growth and __CITE_1__."}]),
        ])
        main._get_gemini_client = lambda _key: client
        rewrites = main._gemini_rewrites(paragraphs(), "academic", {"used": 0})
        self.assertEqual(set(rewrites), {0, 1})

    def test_service_failure_leaves_failed_chunk_for_caller(self):
        class ServiceUnavailable(Exception):
            status_code = 503

        client = FakeGemini([ServiceUnavailable("503 unavailable")] * 3)
        main._get_gemini_client = lambda _key: client
        rewrites = main._gemini_rewrites(paragraphs(), "academic", {"used": 0})
        self.assertEqual(rewrites, {})

    def test_factual_tokens_are_masked_restored_and_normalized(self):
        source = "The sample included 68,218 records, a 73.94% increase, and values 0.2078 to 0.1643 [1]."
        masked, replacements = main._protect_factual_tokens(source)
        self.assertIn("__FACT_N", masked)
        self.assertIn("__CITE_N", masked)
        restored = main._restore_factual_tokens(masked, replacements)
        self.assertEqual(restored, source)

    def test_missing_protected_number_is_rejected_with_reason(self):
        valid, reason, detail = main._rewrite_matches_original(
            "The value __FACT_N0__ is reported in __CITE_N1__.",
            "The value is reported in __CITE_N1__.",
        )
        self.assertFalse(valid)
        self.assertEqual(reason, "NUMBER_MISMATCH")
        self.assertIn("__FACT_N0__", detail)

    def test_job_failure_has_safe_diagnostic_and_initializes_progress(self):
        original_key = os.environ.pop("GEMINI_API_KEY", None)
        try:
            data = io.BytesIO()
            document = Document()
            document.add_paragraph("A document paragraph that is long enough to enter the humanization pipeline.")
            document.save(data)
            job_id = "diagnostic-job"
            main._humanize_jobs[job_id] = {
                "job_id": job_id,
                "user_id": "test-user",
                "status": "queued",
                "request_id": "request-test",
            }
            main._run_humanize_job(
                job_id,
                data.getvalue(),
                "sample.docx",
                {
                    "style": "academic",
                    "target_paragraphs": None,
                    "doc_type": None,
                    "scope": "all",
                    "intensity": "standard",
                    "output_format": "same",
                },
                {"id": "test-user"},
            )
            job = main._humanize_jobs.pop(job_id)
            self.assertEqual(job["status"], "failed")
            self.assertEqual(job["error_code"], "LLM_UNAVAILABLE")
            self.assertEqual(job["request_id"], "request-test")
            self.assertIn("error_message", job)
            self.assertIn("progress", job)
        finally:
            if original_key is not None:
                os.environ["GEMINI_API_KEY"] = original_key
