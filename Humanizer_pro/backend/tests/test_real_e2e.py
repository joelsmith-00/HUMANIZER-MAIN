import io
import os
import re
import time
import unittest

from docx import Document
from fastapi.testclient import TestClient
import pymupdf as fitz

import main
from document_ingest import extract_paragraphs
from pdf_layout import extract_blocks


def _docx_bytes() -> bytes:
    output = io.BytesIO()
    document = Document()
    document.add_heading("Results", level=1)
    document.add_paragraph("The method achieved 17% growth in 2024 according to [1].")
    document.save(output)
    return output.getvalue()


def _pdf_bytes() -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((50, 80), "Research Study", fontsize=18, fontname="hebo")
    page.insert_text((50, 150), "Abstract- This abstract describes the study.")
    page.insert_text((50, 230), "The left column presents a method with citation [1] and number 2024.")
    page.insert_text((330, 230), "The right column reports results and 17% growth.")
    page.insert_text((50, 300), "Further discussion explains the evaluation in detail.")
    page.insert_text((330, 300), "Additional results support the conclusion.")
    output = document.tobytes()
    document.close()
    return output


@unittest.skipUnless(os.environ.get("GEMINI_API_KEY"), "GEMINI_API_KEY is not configured")
class RealGeminiHumanizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_dependency = main.app.dependency_overrides.get(main.get_current_user)
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "real-e2e-test"}
        cls.client = TestClient(main.app)

    @classmethod
    def tearDownClass(cls):
        if cls.original_dependency is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = cls.original_dependency

    def _run(self, filename: str, content: bytes, scope: str):
        analysis = self.client.post("/api/analyze", files={"file": (filename, content)})
        self.assertEqual(analysis.status_code, 200, analysis.text)
        payload = analysis.json()
        start = self.client.post(
            "/api/humanize",
            files={"file": (filename, content)},
            data={
                "style": "academic",
                "doc_type": payload.get("document_type", "other"),
                "scope": scope,
                "intensity": "standard",
                "output_format": "same",
            },
        )
        self.assertEqual(start.status_code, 200, start.text)
        job = start.json()
        status = None
        for _ in range(180):
            time.sleep(1)
            status = self.client.get(job["status_url"]).json()
            if status["status"] in {"done", "failed"}:
                break
        self.assertEqual(status["status"], "done", status)
        if scope == "all":
            self.assertGreater(status["rewritten_count"], 0, status)
        elif status["progress"]["total"] == 0:
            self.assertEqual(status["rewritten_count"], 0, status)
        self.assertIn("download_url", status)
        output = self.client.get(status["download_url"])
        self.assertEqual(output.status_code, 200, output.text)
        self.assertGreater(len(output.content), 0)
        self.assertEqual(
            output.headers["content-type"].split(";", 1)[0],
            {"txt": "text/plain", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf"}[filename.rsplit(".", 1)[1]],
        )

        extension = filename.rsplit(".", 1)[1]
        if extension == "txt":
            before = content.decode("utf-8").split("\n\n")
            after = output.content.decode("utf-8").split("\n\n")
        elif extension == "docx":
            before = [item["text"] for item in extract_paragraphs(content, filename) if item["text"].strip()]
            after = [item["text"] for item in extract_paragraphs(output.content, filename) if item["text"].strip()]
        else:
            before = [item["text"] for item in extract_blocks(content) if item["text"].strip()]
            after = [item["text"] for item in extract_blocks(output.content) if item["text"].strip()]
        self.assertEqual(len(before), len(after))
        changed = sum(original != rewritten for original, rewritten in zip(before, after))
        self.assertGreaterEqual(changed, status["rewritten_count"])
        if status["progress"]["total"]:
            self.assertGreaterEqual(changed / max(1, len(before)), 0.5)
        self.assertEqual(
            sorted(re.findall(r"\b\d+(?:\.\d+)?%?", "\n".join(before))),
            sorted(re.findall(r"\b\d+(?:\.\d+)?%?", "\n".join(after))),
        )
        self.assertIn("[1]", "\n".join(after))
        if extension == "docx":
            self.assertTrue(after[0].startswith("Results"))

    def test_real_txt_docx_and_pdf_all_and_flagged(self):
        txt = b"First paragraph has citation [1] and number 2024.\n\nSecond paragraph has enough detail for a real rewrite.\n\nThird paragraph reports 17% growth."
        for filename, content in (("real.txt", txt), ("real.docx", _docx_bytes()), ("real.pdf", _pdf_bytes())):
            for scope in ("all", "flagged"):
                with self.subTest(filename=filename, scope=scope):
                    self._run(filename, content, scope)
