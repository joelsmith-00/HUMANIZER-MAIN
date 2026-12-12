import unittest

import numpy
import pymupdf as fitz

from pdf_layout import apply_rewrites, extract_blocks


def _fixture_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)

    def add(text, x, y, size=10, bold=False):
        page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")

    add("A Two Column Study", 180, 40, 18, True)
    add("Alice Author and Bob Writer", 180, 62)
    add("Abstract- This abstract summarizes the study.", 60, 100)
    add("Left column body text with details and citations [1].", 50, 180)
    add("Left column continues with more evidence.", 50, 220)
    add("Right column body text with findings and analysis.", 330, 180)
    add("Right column continues with results.", 330, 220)
    add("Fig. 1. Overview of the system.", 330, 280, 8)
    add("References", 60, 350, 12, True)
    add("[1] A reference entry.", 60, 380, 9)
    result = document.tobytes()
    document.close()
    return result


class PdfLayoutTests(unittest.TestCase):
    def test_two_column_order_and_kinds(self):
        blocks = extract_blocks(_fixture_pdf())
        texts = [block["text"] for block in blocks]
        self.assertEqual(texts[:5], [
            "A Two Column Study",
            "Alice Author and Bob Writer",
            "Abstract- This abstract summarizes the study.",
            "Left column body text with details and citations [1].",
            "Left column continues with more evidence.",
        ])
        self.assertLess(texts.index("Right column body text with findings and analysis."), texts.index("Fig. 1. Overview of the system."))
        self.assertEqual(blocks[0]["kind"], "header")
        self.assertEqual(blocks[2]["kind"], "label_paragraph")
        self.assertEqual(blocks[3]["kind"], "body")
        self.assertEqual(next(block["kind"] for block in blocks if block["text"].startswith("Fig.")), "caption")
        self.assertEqual(next(block["kind"] for block in blocks if block["text"] == "References"), "heading")
        self.assertEqual(blocks[-1]["kind"], "reference")
        self.assertTrue(all(0 <= value <= 1 for value in blocks[0]["bbox"]))

    def test_image_only_pdf_has_no_text_blocks(self):
        document = fitz.open()
        document.new_page()
        with self.assertRaises(ValueError):
            extract_blocks(document.tobytes())
        document.close()

    def test_in_place_rewrite_preserves_page_and_skips_overlong_text(self):
        source = _fixture_pdf()
        blocks = extract_blocks(source)
        body = next(block for block in blocks if block["kind"] == "body")
        rewritten, report = apply_rewrites(
            source,
            {
                body["id"]: "Right column body text with details and citations [1].",
                next(block["id"] for block in blocks if block["kind"] == "body" and block["id"] != body["id"]): "x" * 1000,
            },
        )
        original_document = fitz.open(stream=source, filetype="pdf")
        rewritten_document = fitz.open(stream=rewritten, filetype="pdf")
        self.assertEqual(len(original_document), len(rewritten_document))
        self.assertIn(body["id"], report["rewritten"])
        self.assertTrue(any(item["reason"] == "LENGTH_RATIO" for item in report["skipped"]))
        original_pixmap = original_document[0].get_pixmap()
        rewritten_pixmap = rewritten_document[0].get_pixmap()
        original_pixels = numpy.frombuffer(original_pixmap.samples, dtype=numpy.uint8).reshape(
            original_pixmap.height, original_pixmap.width, original_pixmap.n
        )
        rewritten_pixels = numpy.frombuffer(rewritten_pixmap.samples, dtype=numpy.uint8).reshape(
            rewritten_pixmap.height, rewritten_pixmap.width, rewritten_pixmap.n
        )
        changed = numpy.any(original_pixels != rewritten_pixels, axis=2)
        rect = body["bbox"]
        mask = numpy.zeros(changed.shape, dtype=bool)
        mask[
            int(rect[1] * original_pixmap.height):int(rect[3] * original_pixmap.height) + 1,
            int(rect[0] * original_pixmap.width):int(rect[2] * original_pixmap.width) + 1,
        ] = True
        self.assertGreater(int(changed.sum()), 0)
        self.assertEqual(int(numpy.logical_and(changed, numpy.logical_not(mask)).sum()), 0)
        original_document.close()
        rewritten_document.close()


if __name__ == "__main__":
    unittest.main()
