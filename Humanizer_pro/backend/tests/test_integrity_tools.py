"""Similarity checker, writing feedback, Crossref helpers and the paper integrity report."""

import io
import json
import unittest

import httpx
from docx import Document
from fastapi.testclient import TestClient

import main
from citations import CitationLookupError, lookup_doi, verify_references
from paper_report import assign_sections, build_report_pdf
from similarity import check_similarity
from writing_checks import abstract_check, consistency, grammar_check, missing_citations, readability

SOURCE = [{"name": "kumar.pdf", "paragraphs": [{"text": (
    "Convolutional neural networks have become the dominant approach for plant disease classification from leaf images. "
    "Transfer learning from ImageNet reduces the amount of labelled data required for training."
)}]}]


class SimilarityTests(unittest.TestCase):
    def test_exact_paraphrase_credited_and_original(self):
        paper = [
            {"index": 0, "text": "Convolutional neural networks have become the dominant approach for plant disease classification from leaf images."},
            {"index": 1, "text": "For classifying plant diseases from images of leaves, the dominant approach has become convolutional neural networks."},
            {"index": 2, "text": "“Transfer learning from ImageNet reduces the amount of labelled data required for training” [1]."},
            {"index": 3, "text": "Deep neural networks are trained on leaf images to recognise the disease affecting a plant in the field."},
        ]
        result = check_similarity(paper, SOURCE)
        by_paragraph = {m["paragraph_index"]: m for m in result["matches"]}
        self.assertEqual(by_paragraph[0]["type"], "exact")
        self.assertEqual(by_paragraph[1]["type"], "paraphrase")
        self.assertTrue(by_paragraph[2]["credited"])
        self.assertNotIn(3, by_paragraph)
        self.assertGreater(result["similarity_percent"], 0)
        self.assertGreater(result["credited_percent"], 0)
        self.assertEqual(result["sources"][0]["name"], "kumar.pdf")

    def test_no_sources_means_no_matches(self):
        result = check_similarity([{"index": 0, "text": "A sentence that is long enough to be checked here."}], [])
        self.assertEqual(result["similarity_percent"], 0)
        self.assertEqual(result["matches"], [])


class WritingCheckTests(unittest.TestCase):
    def test_missing_citations(self):
        found = missing_citations([{"index": 0, "text": (
            "Previous studies have shown that CNNs work well for leaves. Agriculture employs 58% of the population in India. "
            "We achieved 94% accuracy on our test set. Prior work used SVMs [2]."
        )}])
        self.assertEqual([f["sentence"][:10] for f in found], ["Previous s", "Agricultur"])

    def test_readability_and_consistency(self):
        report = readability("In order to train the model, the images were resized by the team. " * 3)
        self.assertEqual(report["wordy_phrases"][0]["phrase"], "in order to")
        self.assertGreater(report["passive_percent"], 0)
        self.assertGreater(report["flesch_reading_ease"], 0)
        issues = {item["issue"] for item in consistency("The dataset is big. The data set was split. A data-set table. See Fig. 1 and Figure 2.")}
        self.assertIn("Same term written differently", issues)
        self.assertIn("Figure references mixed", issues)

    def test_abstract_check(self):
        result = abstract_check("Crop diseases are a growing problem. We propose a CNN system using leaf images. It achieves 94% accuracy, showing it is practical [1].")
        self.assertTrue(all(part["found"] for part in result["parts"]))
        self.assertTrue(any("citations" in issue for issue in result["issues"]))

    def test_grammar_uses_languagetool_then_falls_back(self):
        def handler(request):
            return httpx.Response(200, json={"matches": [{"offset": 5, "length": 3, "message": "Verb agreement", "replacements": [{"value": "is"}],
                                                          "rule": {"category": {"name": "Grammar"}}, "context": {"text": "This are"}}]})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = grammar_check("This are wrong.", client=client)
        self.assertEqual(result["engine"], "languagetool")
        self.assertEqual(result["matches"][0]["replacements"], ["is"])

        def failing(request):
            raise httpx.ConnectError("offline")
        with httpx.Client(transport=httpx.MockTransport(failing)) as client:
            offline = grammar_check("This is is a example.", client=client)
        self.assertEqual(offline["engine"], "offline")
        messages = {m["message"] for m in offline["matches"]}
        self.assertIn("Repeated word", messages)
        self.assertIn("Use “an” before a vowel sound", messages)


CROSSREF_WORK = {"message": {
    "title": ["Deep Residual Learning for Image Recognition"], "container-title": ["2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)"],
    "type": "proceedings-article", "author": [{"given": "Kaiming", "family": "He"}, {"given": "Xiangyu", "family": "Zhang"}],
    "issued": {"date-parts": [[2016, 6]]}, "page": "770-778", "DOI": "10.1109/CVPR.2016.90",
}}


class CitationTests(unittest.TestCase):
    def client(self):
        def handler(request):
            if request.url.path.endswith("/10.1109/CVPR.2016.90"):
                return httpx.Response(200, json=CROSSREF_WORK)
            if request.url.path.endswith("/works"):
                query = request.url.params.get("query.bibliographic", "")
                items = [CROSSREF_WORK["message"]] if "residual" in query.lower() else [{"title": ["Something unrelated entirely"], "DOI": "10.1/x"}]
                return httpx.Response(200, json={"message": {"items": items}})
            return httpx.Response(404, json={})
        return httpx.Client(transport=httpx.MockTransport(handler))

    def test_lookup_doi(self):
        with self.client() as client:
            reference = lookup_doi("https://doi.org/10.1109/CVPR.2016.90", client=client)
            self.assertEqual(reference["authors"], "K. He and X. Zhang")
            self.assertEqual(reference["venue"], "in 2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)")
            self.assertEqual(reference["year"], "2016")
            with self.assertRaises(CitationLookupError):
                lookup_doi("10.9999/missing", client=client)
            with self.assertRaises(CitationLookupError):
                lookup_doi("not a doi", client=client)

    def test_verify_references(self):
        with self.client() as client:
            results = verify_references([
                "[1] K. He and X. Zhang, “Deep residual learning for image recognition,” in Proc. CVPR, 2016.",
                "[2] A. Nobody, “Quantum lunar soil crop sensing,” Imaginary J., 2021.",
            ], client=client)
        self.assertEqual([r["status"] for r in results], ["verified", "not_found"])


def paper_docx() -> bytes:
    document = Document()
    for line in [
        "Crop Disease Detection", "Abstract—Crop diseases are a growing problem. We propose a CNN system. It achieves 94% accuracy.",
        "Index Terms—agriculture, deep learning, images", "I. Introduction",
        "Convolutional neural networks have become the dominant approach for plant disease classification from leaf images.",
        "V. Conclusion", "The system works in the field.", "References", "[1] A. Author, “A title,” Venue, 2020.",
    ]:
        document.add_paragraph(line)
    data = io.BytesIO()
    document.save(data)
    return data.getvalue()


class PaperReportApiTests(unittest.TestCase):
    def setUp(self):
        self.originals = (main._score_paragraphs, main._record_document_history, main.app.dependency_overrides.get(main.get_current_user))
        main._score_paragraphs = lambda ps, call_budget=None, task="scoring": [
            {**p, "ai_likelihood": 90 if "dominant" in p["text"] else 20, "reason": "fixture", "flagged_sentences": []} for p in ps
        ]
        main._record_document_history = lambda **kwargs: None
        self.user = {"id": "report-owner"}
        main.app.dependency_overrides[main.get_current_user] = lambda: self.user
        self.client = TestClient(main.app)

    def tearDown(self):
        main._score_paragraphs, main._record_document_history, original = self.originals
        if original is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = original

    def test_report_json_pdf_and_ownership(self):
        source = Document()
        source.add_paragraph(SOURCE[0]["paragraphs"][0]["text"])
        source_bytes = io.BytesIO()
        source.save(source_bytes)
        response = self.client.post(
            "/api/paper-report",
            files=[("file", ("paper.docx", paper_docx())), ("sources", ("kumar.docx", source_bytes.getvalue()))],
            data={"publisher_format": "ieee"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        self.assertGreater(report["ai"]["ai_like_percent"], 0)
        self.assertEqual(report["ai"]["flagged_paragraphs"][0]["section"], "Introduction")
        self.assertGreater(report["similarity"]["similarity_percent"], 0)
        self.assertIsNone(report["references"])
        self.assertTrue(report["next_steps"])

        pdf = self.client.get(f"/api/paper-report/{report['report_id']}/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.user = {"id": "someone-else"}
        self.assertEqual(self.client.get(f"/api/paper-report/{report['report_id']}/pdf").status_code, 404)

    def test_writing_endpoints(self):
        response = self.client.post("/api/writing/check", json={"text": "Previous studies show this works well for crops.\n\nThe dataset and the data set and data-set."})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["missing_citations"])
        self.assertEqual(self.client.post("/api/writing/check", json={"text": "  "}).status_code, 400)
        self.assertEqual(self.client.post("/api/writing/grammar", json={"text": "x", "language": "fr"}).status_code, 400)


class ReportHelpersTests(unittest.TestCase):
    def test_assign_sections(self):
        sections = assign_sections([{"text": t} for t in ["Title", "Abstract—Text.", "I. Introduction", "Body.", "References", "[1] Ref."]])
        self.assertEqual(sections, ["Title", "Abstract", "Introduction", "Introduction", "References", "References"])

    def test_pdf_builds_without_similarity_or_references(self):
        report = {
            "filename": "p.docx", "publisher_format": "ieee", "paragraphs": [{"index": 0, "text": "Hello world.", "ai_likelihood": 70}],
            "sections": ["Introduction"], "ai": {"ai_like_percent": 100.0, "mixed_percent": 0, "sections": [], "flagged_paragraphs": [], "note": "n"},
            "similarity": None, "references": None, "next_steps": ["Do it."],
            "format": {"format_label": "IEEE", "score": 50, "checks": [{"id": "title", "label": "Title", "status": "warn", "message": "m", "details": ["d"]}]},
            "writing": {"missing_citations": [], "consistency": [], "abstract": {"issues": []},
                        "readability": {"flesch_reading_ease": 30, "grade_level": 12, "average_sentence_words": 20, "long_sentence_count": 0,
                                        "passive_percent": 10, "guidance": "g", "wordy_phrases": []}},
        }
        self.assertTrue(build_report_pdf(report).startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()


class HeadingExclusionTests(unittest.TestCase):
    def test_headings_are_not_scored(self):
        from paper_report import ai_summary, is_heading

        self.assertTrue(is_heading({"text": "I. Introduction"}))
        self.assertTrue(is_heading({"text": "Proposed System Architecture", "is_heading": True}))
        self.assertFalse(is_heading({"text": "We built a system that marks attendance automatically."}))
        scored = [
            {"index": 0, "text": "I. Introduction", "ai_likelihood": 90},
            {"index": 1, "text": "Our system marks attendance from camera frames in real time.", "ai_likelihood": 20},
        ]
        summary = ai_summary(scored, ["Introduction", "Introduction"])
        self.assertEqual(summary["flagged_paragraphs"], [])
        self.assertEqual(summary["ai_like_percent"], 0)
