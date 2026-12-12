"""Tables, equations, LaTeX export, Word reformatting, presets and figure/table mention checks."""

import io
import json
import unittest
import zipfile

from docx import Document
from fastapi.testclient import TestClient

import main
from docx_reformat import ReformatError, parse_paper_docx
from latex_export import build_latex_project, escape
from paper_builder import (
    CONFERENCE_PRESETS,
    FORMAT_SPECS,
    PaperInputError,
    build_paper_docx,
    clean_equations,
    clean_tables,
    latex_to_text,
    to_roman,
)
from writing_checks import figure_table_mentions

IEEE = FORMAT_SPECS["ieee"]
BODY = [h for h in IEEE["sections"] if h not in {"Abstract", "Index Terms", "References"}]
AUTHOR = [{"name": "Asha", "department": "CSE", "university": "ABC College", "email": "asha@abc.edu"}]


def _sections():
    sections = [{"heading": h, "content": f"{h} text with 95% & $5 cost [1]."} for h in IEEE["sections"]]
    sections[-1]["content"] = '[1] A. Author, "A title," in Proc. X, 2020.'
    return sections


class BuilderTests(unittest.TestCase):
    def test_roman(self):
        self.assertEqual([to_roman(n) for n in (1, 4, 9, 14, 40)], ["I", "IV", "IX", "XIV", "XL"])

    def test_clean_tables_validates(self):
        tables = clean_tables([{"section": BODY[0], "caption": "C", "rows": [["a", "b"], ["1"]]}], BODY)
        self.assertEqual(tables[0]["rows"][1], ["1", ""])  # short rows are padded
        with self.assertRaises(PaperInputError):
            clean_tables([{"section": "Abstract", "rows": [["a"]]}], BODY)
        with self.assertRaises(PaperInputError):
            clean_tables([{"section": BODY[0], "rows": []}], BODY)
        with self.assertRaises(PaperInputError):
            clean_equations([{"section": BODY[0], "text": ""}], BODY)

    def test_latex_to_text(self):
        self.assertEqual(latex_to_text(r"E = mc^2"), "E = mc²")
        self.assertEqual(latex_to_text(r"F_1 = \frac{2PR}{P+R}"), "F₁ = (2PR)/(P+R)")
        self.assertIn("σ", latex_to_text(r"y = \sigma(Wx)"))

    def test_docx_contains_table_caption_and_numbered_equation(self):
        tables = [{"section": BODY[1], "caption": "Accuracy", "rows": [["Model", "Acc"], ["CNN", "91"]]}]
        equations = [{"section": BODY[1], "text": r"y = \sigma(x)"}]
        document = Document(build_paper_docx("T", AUTHOR, _sections(), IEEE, [], tables, equations))
        texts = [p.text for p in document.paragraphs]
        self.assertIn("TABLE I", texts)
        self.assertIn("Accuracy", texts)
        self.assertTrue(any(t.endswith("(1)") and "σ" in t for t in texts))
        self.assertEqual(document.tables[-1].cell(1, 0).text, "CNN")

    def test_presets_reference_known_formats(self):
        self.assertTrue(CONFERENCE_PRESETS)
        for preset in CONFERENCE_PRESETS:
            self.assertIn(preset["publisher_format"], FORMAT_SPECS)
            self.assertTrue(2 <= preset["pages"] <= 15)


class LatexTests(unittest.TestCase):
    def test_escape(self):
        self.assertEqual(escape("50% & $x_1#"), r"50\% \& \$x\_1\#")
        self.assertEqual(escape('"quoted"'), "``quoted''")

    def test_project_zip(self):
        tables = [{"section": BODY[0], "caption": "Results", "rows": [["A", "B"], ["1", "2"]]}]
        image = {"bytes": b"\x89PNG\r\n\x1a\nfake", "filename": "a.png", "section": BODY[0], "caption": "Overview"}
        data = build_latex_project("My Paper", AUTHOR, _sections(), IEEE, [image], tables, [{"section": BODY[0], "text": r"a^2+b^2=c^2"}])
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            tex = archive.read("paper.tex").decode()
        self.assertIn("figures/fig1.png", names)
        self.assertIn(r"\documentclass[conference]{IEEEtran}", tex)
        self.assertIn(r"\cite{ref1}", tex)
        self.assertIn(r"\bibitem{ref1}", tex)
        self.assertIn(r"\begin{equation}", tex)
        self.assertIn(r"\section{Introduction}", tex)  # numbering is left to LaTeX
        self.assertIn(r"95\% \& \$5", tex)
        self.assertEqual(tex.count("{"), tex.count("}") + tex.count(r"\{") - tex.count(r"\}"))


class ReformatTests(unittest.TestCase):
    def _student_docx(self) -> bytes:
        document = Document()
        document.add_paragraph("Smart Attendance Using Face Recognition")
        document.add_paragraph("Ravi Kumar, Dept. of CSE, XYZ College")
        document.add_paragraph("Abstract: We present an attendance system.")
        document.add_paragraph("Keywords: face recognition, attendance")
        document.add_paragraph("1. INTRODUCTION")
        document.add_paragraph("Manual attendance wastes time [1].")
        document.add_paragraph("2. Proposed System")
        document.add_paragraph("TABLE 1: Accuracy")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Model", "Acc"
        table.cell(1, 0).text, table.cell(1, 1).text = "Ours", "96"
        document.add_paragraph("Conclusion")
        document.add_paragraph("It works.")
        document.add_paragraph("References")
        document.add_paragraph("[1] A. Author, Title, 2020.")
        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue()

    def test_parse_keeps_words_and_renumbers(self):
        parsed = parse_paper_docx(self._student_docx(), IEEE)
        self.assertEqual(parsed["title"], "Smart Attendance Using Face Recognition")
        self.assertEqual(parsed["author_lines"], ["Ravi Kumar, Dept. of CSE, XYZ College"])
        headings = [s["heading"] for s in parsed["sections"]]
        self.assertEqual(headings, ["Abstract", "Index Terms", "I. Introduction", "II. Proposed System", "III. Conclusion", "References"])
        self.assertEqual(parsed["sections"][0]["content"], "We present an attendance system.")
        self.assertEqual(parsed["tables"][0]["caption"], "Accuracy")
        self.assertEqual(parsed["tables"][0]["section"], "II. Proposed System")
        self.assertEqual(parsed["sections"][-1]["content"], "[1] A. Author, Title, 2020.")

    def test_no_headings_is_an_error(self):
        document = Document()
        document.add_paragraph("Title")
        document.add_paragraph("Just one long paragraph of text without any headings at all in it.")
        buffer = io.BytesIO()
        document.save(buffer)
        with self.assertRaises(ReformatError):
            parse_paper_docx(buffer.getvalue(), IEEE)

    def test_reformat_endpoint(self):
        original_override = main.app.dependency_overrides.get(main.get_current_user)
        original_history = main._record_document_history
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "u1"}
        main._record_document_history = lambda **kwargs: None
        try:
            client = TestClient(main.app)
            files = {"file": ("paper.docx", self._student_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
            response = client.post("/api/reformat", files=files, data={"publisher_format": "ieee", "output_format": "docx"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["x-tables-found"], "1")
            texts = [p.text for p in Document(io.BytesIO(response.content)).paragraphs]
            self.assertIn("I. Introduction", texts)
            self.assertIn("Manual attendance wastes time [1].", texts)

            latex = client.post("/api/reformat", files=files, data={"publisher_format": "ieee", "output_format": "latex"})
            self.assertEqual(latex.status_code, 200)
            self.assertEqual(latex.headers["content-type"], "application/zip")

            bad = client.post("/api/reformat", files={"file": ("paper.txt", b"x", "text/plain")})
            self.assertEqual(bad.status_code, 400)
            presets = client.get("/api/conference-presets").json()
            self.assertIn("presets", presets)
        finally:
            main._record_document_history = original_history
            if original_override is None:
                main.app.dependency_overrides.pop(main.get_current_user, None)
            else:
                main.app.dependency_overrides[main.get_current_user] = original_override


class GeneratePaperWithTablesTests(unittest.TestCase):
    def test_generate_then_latex(self):
        original_override = main.app.dependency_overrides.get(main.get_current_user)
        original_plan = main._gemini_paper_plan
        original_history = main._record_document_history
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "owner"}
        main._gemini_paper_plan = lambda raw, spec, pages: {"sections": [{"heading": h, "content": f"{h} text."} for h in spec["sections"]]}
        main._record_document_history = lambda **kwargs: None
        try:
            client = TestClient(main.app)
            data = {
                "title": "A Study", "authors": json.dumps(AUTHOR), "raw_content": "Notes.", "publisher_format": "ieee",
                "target_pages": "4", "references": "[]",
                "tables": json.dumps([{"section": BODY[2], "caption": "Results", "rows": [["A", "B"], ["1", "2"]]}]),
                "equations": json.dumps([{"section": BODY[2], "text": "y = mx + c"}]),
            }
            response = client.post("/api/generate-paper-draft", data=data)
            self.assertEqual(response.status_code, 200, response.text)
            draft_id = response.json()["draft_id"]
            latex = client.post("/api/finalize-paper", json={"draft_id": draft_id, "humanize": False, "output_format": "latex"})
            self.assertEqual(latex.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(latex.content)) as archive:
                tex = archive.read("paper.tex").decode()
            self.assertIn(r"\begin{tabular}", tex)
            self.assertIn("y = mx + c", tex)

            bad = client.post("/api/generate-paper-draft", data={**data, "tables": json.dumps([{"section": "Abstract", "rows": [["a"]]}])})
            self.assertEqual(bad.status_code, 400)
        finally:
            main._gemini_paper_plan = original_plan
            main._record_document_history = original_history
            if original_override is None:
                main.app.dependency_overrides.pop(main.get_current_user, None)
            else:
                main.app.dependency_overrides[main.get_current_user] = original_override


class MentionTests(unittest.TestCase):
    def test_mentions(self):
        result = figure_table_mentions([
            {"text": "Fig. 1. System overview."},
            {"text": "TABLE I"},
            {"text": "TABLE II. Dataset sizes"},
            {"text": "As Table I shows, and Fig. 3 confirms, it works."},
        ])
        self.assertEqual(result["figures"]["unmentioned"], [1])
        self.assertEqual(result["figures"]["missing_caption"], [3])
        self.assertEqual(result["tables"]["unmentioned"], [2])
        self.assertEqual(len(result["issues"]), 3)

    def test_no_figures_no_issues(self):
        self.assertEqual(figure_table_mentions([{"text": "Plain text."}])["issues"], [])


if __name__ == "__main__":
    unittest.main()
