import io
import unittest

from docx import Document
from fastapi.testclient import TestClient

import main
from format_checker import check_paper


def paragraphs(*texts):
    return [{"index": i, "text": text} for i, text in enumerate(texts)]


ABSTRACT = "Abstract—" + " ".join(["This paper studies crop disease detection with images."] * 20)
GOOD_PAPER = paragraphs(
    "Crop Disease Detection Using Convolutional Networks",
    ABSTRACT,
    "Index Terms—agriculture, convolutional neural network, image classification",
    "I. Introduction",
    "A convolutional neural network (CNN) can classify leaves [1]. Earlier work used handcrafted features [2].",
    "II. Related Work",
    "Transfer learning improves small datasets [3]. Fig. 1 shows the pipeline.",
    "Fig. 1. Proposed pipeline.",
    "III. Methodology",
    "We trained the CNN on 5,000 images.",
    "IV. Results and Discussion",
    "The model reached 94% accuracy, as listed in TABLE I.",
    "TABLE I",
    "V. Conclusion",
    "The CNN performs well.",
    "References",
    "[1] A. Kumar, “Leaf classification,” IEEE Access, vol. 9, pp. 1–10, 2021.",
    "[2] B. Rao, “Handcrafted features,” in Proc. ICIP, 2019, pp. 5–9.",
    "[3] C. Li, “Transfer learning,” IEEE Trans. Image Process., vol. 30, 2022.",
)


def by_id(result):
    return {check["id"]: check for check in result["checks"]}


class FormatCheckerTests(unittest.TestCase):
    def test_well_formed_ieee_paper_passes(self):
        result = check_paper(GOOD_PAPER, "ieee")
        checks = by_id(result)
        failing = {key: check["message"] for key, check in checks.items() if check["status"] in {"fail", "warn"}}
        self.assertEqual(failing, {})
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["stats"]["reference_count"], 3)
        self.assertEqual(result["stats"]["figure_count"], 1)
        self.assertEqual(checks["ai_disclosure"]["status"], "info")

    def test_detects_common_problems(self):
        broken = paragraphs(
            "A Title.",
            "Abstract—Too short [1].",
            "Keywords—zeta, alpha",
            "1 Introduction",
            "We use an SVM [3] and also [1]. [citation needed]",
            "Figure 1: A figure nobody mentions.",
            "TABLE 1",
            "Conclusion",
            "Done.",
            "References",
            "[1] A. Author, Plain title, Venue.",
            "[2] B. Author, “Quoted,” Venue, 2020.",
        )
        checks = by_id(check_paper(broken, "ieee"))
        self.assertEqual(checks["title"]["status"], "warn")
        self.assertEqual(checks["abstract_length"]["status"], "warn")
        self.assertEqual(checks["abstract_citations"]["status"], "warn")
        self.assertEqual(checks["keywords"]["status"], "warn")
        self.assertEqual(checks["heading_numbering"]["status"], "warn")
        self.assertEqual(checks["citations_resolve"]["status"], "fail")
        self.assertIn("[3]", checks["citations_resolve"]["message"])
        self.assertEqual(checks["uncited_references"]["status"], "warn")
        self.assertEqual(checks["citation_order"]["status"], "warn")
        self.assertEqual(checks["reference_style"]["status"], "warn")
        self.assertEqual(checks["figures"]["status"], "warn")
        self.assertEqual(checks["tables"]["status"], "warn")
        self.assertEqual(checks["placeholders"]["status"], "fail")
        self.assertIn("SVM", checks["acronyms"]["details"])

    def test_citation_ranges_and_disclosure(self):
        paper = list(GOOD_PAPER)
        paper[4] = {"index": 4, "text": "A convolutional neural network (CNN) can classify leaves [1]–[3]."}
        paper[6] = {"index": 6, "text": "Transfer learning helps [2, 3]. Fig. 1 shows the pipeline."}
        paper.insert(15, {"index": 99, "text": "Acknowledgment"})
        paper.insert(16, {"index": 100, "text": "ChatGPT was used to check grammar in Section II."})
        checks = by_id(check_paper(paper, "ieee"))
        self.assertEqual(checks["citations_resolve"]["status"], "pass")
        self.assertEqual(checks["citation_order"]["status"], "pass")
        self.assertIn("found", checks["ai_disclosure"]["message"])

    def test_missing_sections_fail(self):
        checks = by_id(check_paper(paragraphs("Title", "Some text only."), "ieee"))
        self.assertEqual(checks["required_sections"]["status"], "fail")
        self.assertEqual(checks["references"]["status"], "fail")


class FormatCheckApiTests(unittest.TestCase):
    def setUp(self):
        self.original = main.app.dependency_overrides.get(main.get_current_user)
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "checker"}
        self.client = TestClient(main.app)

    def tearDown(self):
        if self.original is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.original

    def test_check_format_endpoint_with_docx(self):
        document = Document()
        for item in GOOD_PAPER:
            document.add_paragraph(item["text"])
        data = io.BytesIO()
        document.save(data)
        response = self.client.post(
            "/api/check-format",
            files={"file": ("paper.docx", data.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"publisher_format": "ieee", "max_pages": "6"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["score"], 100)
        self.assertEqual(payload["filename"], "paper.docx")

    def test_check_format_rejects_unsupported_files(self):
        response = self.client.post("/api/check-format", files={"file": ("paper.exe", b"x", "application/octet-stream")})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
