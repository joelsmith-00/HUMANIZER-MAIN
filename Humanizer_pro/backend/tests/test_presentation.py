"""Slides and poster generation from a finished paper."""

import io
import unittest

from fastapi.testclient import TestClient
from pptx import Presentation

import main
from paper_builder import FORMAT_SPECS, build_paper_docx
from presentation import _trim, build_poster, key_points

IEEE = FORMAT_SPECS["ieee"]
TEXT = {
    "Abstract": "Manual attendance wastes ten minutes per lecture. This paper presents a face recognition system. "
                "The proposed system achieves 96.4% accuracy on 1,200 students. We also discuss privacy safeguards in detail.",
    "Index Terms": "Face recognition, attendance",
    "References": "[1] A. Kumar, \"Attendance systems,\" IJCA, 2019.",
}


def _paper_docx() -> bytes:
    sections = [{"heading": h, "content": TEXT.get(h, f"The {h} section explains one important idea clearly. It reports 90% accuracy in tests [1].")}
                for h in IEEE["sections"]]
    authors = [{"name": "Ravi", "department": "CSE", "university": "XYZ", "email": "r@x.edu"}]
    return build_paper_docx("Smart Attendance", authors, sections, IEEE, [], show_notice=False).getvalue()


class KeyPointTests(unittest.TestCase):
    def test_extractive_and_ordered(self):
        points = key_points(TEXT["Abstract"], 3)
        self.assertEqual(len(points), 3)
        for point in points:
            self.assertIn(point.rstrip("…"), TEXT["Abstract"])  # taken from the paper, not reworded
        self.assertTrue(TEXT["Abstract"].index(points[0]) < TEXT["Abstract"].index(points[1]))

    def test_trim_removes_citations_and_shortens(self):
        self.assertEqual(_trim("Results improved a lot [3]."), "Results improved a lot.")
        self.assertTrue(_trim(" ".join(["word"] * 60)).endswith("…"))


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.original_override = main.app.dependency_overrides.get(main.get_current_user)
        self.original_history = main._record_document_history
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "u"}
        main._record_document_history = lambda **kwargs: None
        self.client = TestClient(main.app)
        self.files = {"file": ("paper.docx", _paper_docx(), "application/octet-stream")}

    def tearDown(self):
        main._record_document_history = self.original_history
        if self.original_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.original_override

    def test_slides(self):
        response = self.client.post("/api/slides", files=self.files, data={"presenter": "Ravi"})
        self.assertEqual(response.status_code, 200, response.text)
        deck = Presentation(io.BytesIO(response.content))
        texts = [shape.text_frame.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame]
        self.assertIn("Smart Attendance", texts)
        self.assertIn("Methodology", texts)
        self.assertIn("Thank you", texts)
        self.assertGreaterEqual(len(deck.slides), 8)

    def test_poster_is_one_page(self):
        response = self.client.post("/api/poster", files=self.files)
        self.assertEqual(response.status_code, 200, response.text)
        import pymupdf
        with pymupdf.open(stream=response.content, filetype="pdf") as document:
            self.assertEqual(len(document), 1)
            self.assertAlmostEqual(document[0].rect.width / 72, 48, places=0)

    def test_rejects_other_types(self):
        response = self.client.post("/api/slides", files={"file": ("paper.txt", b"x", "text/plain")})
        self.assertEqual(response.status_code, 400)


class PosterTests(unittest.TestCase):
    def test_long_paper_still_builds(self):
        paper = {"title": "T", "author_lines": [], "images": [], "tables": [],
                 "sections": [{"heading": f"{i}. Part", "content": "A long sentence about results with 5% gain. " * 40} for i in range(1, 12)]}
        self.assertTrue(build_poster(paper).startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
