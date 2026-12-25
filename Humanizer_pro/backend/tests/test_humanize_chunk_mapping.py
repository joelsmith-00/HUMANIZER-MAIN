import asyncio
import io
import unittest

import pymupdf as fitz
from docx import Document
from fastapi import UploadFile

import main


def fixture_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((50, 180), "Left column body text with details and citations [1].")
    page.insert_text((330, 180), "Right column body text with findings and analysis.")
    result = document.tobytes()
    document.close()
    return result


def read_response(response) -> bytes:
    async def consume():
        return b"".join([chunk async for chunk in response.body_iterator])
    return asyncio.run(consume())


class HumanizeChunkMappingTests(unittest.TestCase):
    def setUp(self):
        self.original_score = main._score_paragraphs
        self.original_rewrites = main._gemini_rewrites
        self.original_history = main._record_document_history

        def score(paragraphs, call_budget=None):
            return [
                {
                    **paragraph,
                    "source_index": int(paragraph.get("source_index", paragraph["index"])),
                    "heuristic_score": 20,
                    "llm_score": 80,
                    "ai_likelihood": 68,
                    "source": "llm+heuristic",
                    "reason": "fixture",
                    "flagged_sentences": [],
                }
                for paragraph in paragraphs
            ]

        def rewrites(paragraphs, style, call_budget=None, pdf_mode=False):
            return {
                int(paragraph["index"]): str(paragraph["text"]).replace("Original", "Rewritten").replace("Left", "Right")
                for paragraph in paragraphs
            }

        main._score_paragraphs = score
        main._gemini_rewrites = rewrites
        main._record_document_history = lambda **kwargs: None

    def tearDown(self):
        main._score_paragraphs = self.original_score
        main._gemini_rewrites = self.original_rewrites
        main._record_document_history = self.original_history

    def test_conference_rewrite_preserves_front_matter_references_and_styled_runs(self):
        doc = Document()
        doc.add_paragraph("Original Paper Title")
        doc.add_heading("I. Introduction")
        doc.add_paragraph("Original prose discusses the results of the pilot study [2].")
        styled = doc.add_paragraph("Original measurement with subscript ")
        styled.add_run("i").font.subscript = True
        doc.add_paragraph("II. References")
        doc.add_paragraph("[2] Original cited paper about the same pilot study.")
        buffer = io.BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        response = main._humanize_sync(
            file=UploadFile(filename="paper.docx", file=buffer), style="academic",
            target_paragraphs=None, scope="all", intensity="light", output_format="same",
            doc_type="conference_paper", current_user={"id": "test-user"},
        )
        revised = Document(io.BytesIO(read_response(response)))
        expected = [p.text for p in doc.paragraphs]
        expected[2] = expected[2].replace("Original", "Rewritten")
        self.assertEqual([p.text for p in revised.paragraphs], expected)
        self.assertTrue(revised.paragraphs[3].runs[-1].font.subscript)

    def test_txt_docx_and_pdf_map_source_index_for_both_scopes(self):
        docx_buffer = io.BytesIO()
        document = Document()
        document.add_paragraph("Original DOCX paragraph with enough words for rewriting.")
        document.save(docx_buffer)
        fixtures = [
            ("sample.txt", b"Original TXT paragraph with enough words for rewriting."),
            ("sample.docx", docx_buffer.getvalue()),
            ("sample.pdf", fixture_pdf()),
        ]
        for filename, content in fixtures:
            for scope in ("flagged", "all"):
                response = main._humanize_sync(
                    file=UploadFile(filename=filename, file=io.BytesIO(content)),
                    style="academic",
                    target_paragraphs=None,
                    scope=scope,
                    intensity="light",
                    output_format="same",
                    current_user={"id": "test-user"},
                )
                output = read_response(response)
                self.assertGreater(len(output), 0, (filename, scope))
                if filename.endswith(".txt"):
                    self.assertIn(b"Rewritten", output, (filename, scope))
                elif filename.endswith(".docx"):
                    self.assertNotEqual(output, content, (filename, scope))
                else:
                    self.assertNotEqual(output, content, (filename, scope))


if __name__ == "__main__":
    unittest.main()
