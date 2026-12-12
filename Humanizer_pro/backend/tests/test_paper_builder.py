import io
import unittest

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from paper_builder import (
    FORMAT_SPECS,
    ReferenceError,
    build_paper_docx,
    format_keywords,
    format_references,
    with_acknowledgment,
)


def sample_sections(spec):
    content = {
        "Abstract": "This paper presents a study.",
        "Index Terms": "Deep learning, Agriculture",
        "Keywords": "Deep learning, Agriculture",
        "CCS Concepts": "Computing methodologies",
        "References": "[1] A. Author, “Title,” Venue, 2024.",
    }
    return [{"heading": heading, "content": content.get(heading, f"Body text for {heading}.")} for heading in spec["sections"]]


class ReferenceFormattingTests(unittest.TestCase):
    def test_ieee_reference_with_optional_fields(self):
        text = format_references(
            [{"authors": "A. Kumar and B. Rao", "title": "Crop disease detection", "venue": "IEEE Access", "year": "2023",
              "volume": "11", "number": "4", "pages": "120-131", "doi": "https://doi.org/10.1109/ACCESS.2023.1"}],
            "ieee",
        )
        self.assertEqual(
            text,
            "[1] A. Kumar and B. Rao, “Crop disease detection,” IEEE Access, vol. 11, no. 4, pp. 120–131, 2023, doi: 10.1109/ACCESS.2023.1.",
        )

    def test_ieee_reference_minimal_fields_unchanged_shape(self):
        text = format_references([{"authors": "A. B", "title": "T", "venue": "V", "year": "2020"}], "ieee")
        self.assertEqual(text, "[1] A. B, “T,” V, 2020.")

    def test_acm_and_springer_styles(self):
        reference = {"authors": "P. Abril", "title": "Patents", "venue": "Commun. ACM", "year": "2007", "volume": "50", "number": "1", "pages": "36-44"}
        self.assertEqual(format_references([reference], "acm"), "[1] P. Abril. 2007. Patents. Commun. ACM 50, 1, 36–44.")
        self.assertEqual(format_references([reference], "springer"), "P. Abril (2007) Patents. Commun. ACM 50(1):36–44.")

    def test_missing_fields_are_rejected(self):
        with self.assertRaises(ReferenceError):
            format_references([{"authors": "A", "title": "", "venue": "V", "year": "2020"}], "ieee")
        with self.assertRaises(ReferenceError):
            format_references([{"authors": "A", "title": "T", "venue": "V", "year": "2020", "pages": 12}], "ieee")


class KeywordAndAcknowledgmentTests(unittest.TestCase):
    def test_keywords_are_deduplicated_and_alphabetical(self):
        self.assertEqual(format_keywords("YOLO; deep learning, Agriculture, deep learning."), "Agriculture, deep learning, YOLO")
        self.assertEqual(format_keywords("  "), "")

    def test_acknowledgment_goes_before_references(self):
        sections = with_acknowledgment([{"heading": "V. Conclusion", "content": "c"}, {"heading": "References", "content": "r"}], "Thanks.")
        self.assertEqual([s["heading"] for s in sections], ["V. Conclusion", "Acknowledgment", "References"])
        self.assertEqual(with_acknowledgment(sections[:1], ""), sections[:1])


class IeeeLayoutTests(unittest.TestCase):
    def test_ieee_layout(self):
        spec = FORMAT_SPECS["ieee"]
        sections = with_acknowledgment(sample_sections(spec), "We used Claude to check grammar in Section II.")
        document = Document(io.BytesIO(build_paper_docx("A Study", [{"name": "A", "department": "D", "university": "U", "email": "e@x"}], sections, spec, []).getvalue()))

        body = document.sections[-1]
        self.assertEqual(body.left_margin, Inches(0.625))
        self.assertEqual(body.bottom_margin, Inches(1.0))
        cols = body._sectPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}cols")
        self.assertEqual(cols.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}num"), "2")

        heading = next(p for p in document.paragraphs if p.text == "I. Introduction")
        self.assertEqual(heading.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertTrue(heading.runs[0].font.small_caps)

        abstract = next(p for p in document.paragraphs if p.text.startswith("Abstract—"))
        self.assertTrue(all(run.bold for run in abstract.runs))

        texts = [p.text for p in document.paragraphs]
        self.assertLess(texts.index("Acknowledgment"), texts.index("References"))
        reference = next(p for p in document.paragraphs if p.text.startswith("[1]"))
        self.assertEqual(reference.paragraph_format.first_line_indent, Inches(-0.25))

    def test_other_formats_still_build(self):
        for key in ("acm", "springer"):
            spec = FORMAT_SPECS[key]
            output = build_paper_docx("T", [{"name": "A", "department": "", "university": "", "email": ""}], sample_sections(spec), spec, [])
            self.assertGreater(len(output.getvalue()), 1000)


if __name__ == "__main__":
    unittest.main()
