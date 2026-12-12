import io
import os
import unittest

import pymupdf as fitz
from docx import Document
from fastapi.testclient import TestClient

import main


def fixture_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((180, 40), "A Two Column Study", fontsize=18, fontname="hebo")
    page.insert_text((50, 180), "Left column body text with enough detail for analysis.")
    page.insert_text((330, 180), "Right column body text with enough detail for analysis.")
    result = document.tobytes()
    document.close()
    return result


class AnalyzeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_dependency = main.app.dependency_overrides.get(main.get_current_user)
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "test-user"}
        cls.client = TestClient(main.app)
        cls.original_type = main._gemini_document_type
        cls.original_score = main._score_paragraphs
        main._gemini_document_type = lambda paragraphs: {"doc_type": "other", "justification": "fixture"}
        main._score_paragraphs = lambda paragraphs, call_budget=None: [
            {
                **paragraph,
                "heuristic_score": 20,
                "llm_score": 30,
                "ai_likelihood": 28,
                "source": "llm+heuristic",
                "reason": "fixture",
                "flagged_sentences": [],
                "category": "human",
            }
            for paragraph in paragraphs
        ]

    @classmethod
    def tearDownClass(cls):
        main._gemini_document_type = cls.original_type
        main._score_paragraphs = cls.original_score
        if cls.original_dependency is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = cls.original_dependency

    def test_analyze_pdf_and_docx(self):
        document = Document()
        document.add_paragraph("A DOCX paragraph for analysis.")
        docx_bytes = io.BytesIO()
        document.save(docx_bytes)
        for filename, content in (("fixture.pdf", fixture_pdf()), ("fixture.docx", docx_bytes.getvalue())):
            response = self.client.post(
                "/api/analyze",
                files={"file": (filename, content)},
                headers={"Origin": "http://localhost:5173"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn("access-control-allow-origin", response.headers)
            self.assertGreater(len(response.json()["paragraphs"]), 0)

    def test_broken_pdf_returns_json_error_with_cors(self):
        response = self.client.post(
            "/api/analyze",
            files={"file": ("broken.pdf", b"not a PDF")},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("access-control-allow-origin", response.headers)
        payload = response.json()
        self.assertTrue({"error_code", "message", "request_id"}.issubset(payload))
        self.assertEqual(payload["error_code"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
