"""Slides (.pptx) and a one-page poster (.pdf) built from a finished paper.

Bullets are *extractive*: they are sentences picked from the student's own paper
(trimmed if very long), never reworded by an AI, so the slides say exactly what
the paper says.
"""

from __future__ import annotations

import io
import re
from typing import Any

from docx_reformat import ReformatError, parse_paper_docx
from paper_builder import FORMAT_SPECS

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[(])")
_SIGNAL = re.compile(r"\b(we propose|we present|this paper|proposed|achiev\w*|improv\w*|outperform\w*|result\w*|accuracy|reduc\w*|increase\w*|novel|contribut\w*|conclude|future work)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:\.\d+)?\s?%|\b\d+(?:\.\d+)?\b")
_CITATION = re.compile(r"\s*\[\d+(?:\s*[,–-]\s*\d+)*\]")
_HEADING_PREFIX = re.compile(r"^\s*(?:[IVXLC]+\.|\d+(?:\.\d+)*\.?)\s+")
FRONT = {"Abstract", "Index Terms", "Keywords", "CCS Concepts"}


class PresentationError(ValueError):
    pass


def _trim(sentence: str, max_words: int = 26) -> str:
    sentence = _CITATION.sub("", sentence).strip()
    words = sentence.split()
    if len(words) <= max_words:
        return sentence
    cut = " ".join(words[:max_words])
    clause = max(cut.rfind(", "), cut.rfind("; "))
    if clause > len(cut) * 0.6:
        cut = cut[:clause]
    return cut.rstrip(",;:") + "…"


def key_points(text: str, limit: int = 4) -> list[str]:
    """Pick the most informative sentences, keeping their original order."""
    sentences = [s.strip() for block in text.split("\n\n") for s in _SENTENCE.split(block) if len(s.split()) >= 5]
    if not sentences:
        return []
    scored = []
    for position, sentence in enumerate(sentences):
        score = 2.0 if position == 0 else 0.0
        score += 1.5 * len(_SIGNAL.findall(sentence)) + 1.0 * min(2, len(_NUMBER.findall(sentence)))
        score -= 0.02 * max(0, len(sentence.split()) - 30)
        scored.append((score, position, sentence))
    best = sorted(scored, key=lambda item: (-item[0], item[1]))[:limit]
    return [_trim(sentence) for _, _, sentence in sorted(best, key=lambda item: item[1])]


def _clean_heading(heading: str) -> str:
    return _HEADING_PREFIX.sub("", heading).strip()


def load_paper(file_bytes: bytes, filename: str, extract_paragraphs) -> dict[str, Any]:
    """Title, author lines, sections and images from a .docx (best) or text PDF."""
    lower = (filename or "").lower()
    if lower.endswith(".docx"):
        try:
            return parse_paper_docx(file_bytes, FORMAT_SPECS["ieee"])
        except ReformatError as exc:
            raise PresentationError(str(exc)) from exc
    if not lower.endswith(".pdf"):
        raise PresentationError("Upload the paper as .docx or .pdf.")
    from paper_report import assign_sections

    paragraphs = extract_paragraphs(file_bytes, filename)
    if not paragraphs:
        raise PresentationError("No text found in the PDF.")
    names = assign_sections(paragraphs)
    sections: list[dict[str, str]] = []
    author_lines: list[str] = []
    for paragraph, name in zip(paragraphs[1:], names[1:]):
        text = str(paragraph.get("text", "")).strip()
        if name in {"Title", "Front matter"}:
            if len(text) < 160:
                author_lines.append(text)
            continue
        if _HEADING_PREFIX.sub("", text).strip().rstrip(":") == name or text.lower().startswith(name.lower()) and len(text) < 60:
            continue
        heading = "Index Terms" if name == "Keywords" else name
        if not sections or sections[-1]["heading"] != heading:
            sections.append({"heading": heading, "content": ""})
        text = re.sub(r"^\s*(abstract|index terms|keywords)\s*[—–:-]+\s*", "", text, flags=re.IGNORECASE)
        sections[-1]["content"] = (sections[-1]["content"] + "\n\n" + text).strip()
    images = []
    try:
        import pymupdf

        with pymupdf.open(stream=file_bytes, filetype="pdf") as document:
            for page in document:
                for info in page.get_images(full=True):
                    if len(images) >= 8:
                        break
                    extracted = document.extract_image(info[0])
                    if extracted.get("width", 0) >= 250 and extracted.get("height", 0) >= 150 and extracted.get("ext") in {"png", "jpeg", "jpg"}:
                        images.append({"bytes": extracted["image"], "filename": f"image.{extracted['ext']}", "section": "", "caption": ""})
    except Exception:  # images are a bonus; never fail the whole request over them
        pass
    return {"title": str(paragraphs[0].get("text", "Paper")), "author_lines": author_lines[:6], "sections": sections, "images": images, "tables": []}


# ------------------------------------------------------------------ slides

def build_slides(paper: dict[str, Any], presenter: str = "") -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Inches, Pt

    ink, muted, accent = RGBColor(0x1F, 0x29, 0x33), RGBColor(0x5F, 0x6B, 0x7A), RGBColor(0x2F, 0x6F, 0x4F)
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    blank = deck.slide_layouts[6]

    def text_box(slide, left, top, width, height, text, size, bold=False, color=ink, align=None):
        box = slide.shapes.add_textbox(left, top, width, height)
        frame = box.text_frame
        frame.word_wrap = True
        paragraph = frame.paragraphs[0]
        paragraph.text = text
        if align is not None:
            paragraph.alignment = align
        for run in paragraph.runs:
            run.font.size, run.font.bold, run.font.color.rgb, run.font.name = Pt(size), bold, color, "Calibri"
        return frame

    def header(slide, title, number):
        bar = slide.shapes.add_shape(1, 0, 0, deck.slide_width, Inches(0.12))
        bar.fill.solid()
        bar.fill.fore_color.rgb = accent
        bar.line.fill.background()
        text_box(slide, Inches(0.6), Inches(0.35), Inches(12), Inches(0.9), title, 32, True)
        text_box(slide, Inches(12.2), Inches(6.9), Inches(0.9), Inches(0.4), str(number), 12, color=muted)

    sections = [s for s in paper["sections"] if s["content"].strip()]
    number = 1
    slide = deck.slides.add_slide(blank)
    text_box(slide, Inches(0.9), Inches(2.2), Inches(11.5), Inches(1.8), paper["title"], 40, True)
    people = ([presenter] if presenter else []) + [line for line in paper.get("author_lines", []) if line != presenter]
    subtitle = (people[0] + ("\n" + ", ".join(people[1:5]) if len(people) > 1 else "")) if people else ""
    if subtitle:
        text_box(slide, Inches(0.9), Inches(4.2), Inches(11.5), Inches(1.8), subtitle, 18, color=muted)

    body_sections = [s for s in sections if s["heading"] not in FRONT | {"References"}]
    abstract = next((s for s in sections if s["heading"] == "Abstract"), None)
    outline = [_clean_heading(s["heading"]) for s in body_sections]
    if outline:
        number += 1
        slide = deck.slides.add_slide(blank)
        header(slide, "Outline", number)
        frame = text_box(slide, Inches(0.9), Inches(1.5), Inches(11.5), Inches(5.2), "", 22)
        for index, item in enumerate(outline):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.text = f"{index + 1}.  {item}"
            paragraph.space_after = Pt(10)
            for run in paragraph.runs:
                run.font.size, run.font.color.rgb = Pt(22), ink

    images_by_section: dict[str, list[dict[str, Any]]] = {}
    loose_images = []
    for image in paper.get("images", []):
        (images_by_section.setdefault(image["section"], []) if image.get("section") else loose_images).append(image)

    def bullet_slide(title, points, image=None):
        nonlocal number
        number += 1
        slide = deck.slides.add_slide(blank)
        header(slide, title, number)
        width = Inches(6.6) if image else Inches(11.8)
        frame = text_box(slide, Inches(0.7), Inches(1.5), width, Inches(5.2), "", 20)
        for index, point in enumerate(points):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.text = "•  " + point
            paragraph.space_after = Pt(14)
            for run in paragraph.runs:
                run.font.size, run.font.color.rgb = Pt(20 if len(points) <= 4 else 18), ink
        if image:
            try:
                picture = slide.shapes.add_picture(io.BytesIO(image["bytes"]), Inches(7.6), Inches(1.6), width=Inches(5.2))
                if picture.height > Inches(4.6):
                    ratio = Inches(4.6) / picture.height
                    picture.height, picture.width = Inches(4.6), Emu(int(picture.width * ratio))
                if image.get("caption"):
                    text_box(slide, Inches(7.6), Inches(1.7) + picture.height, Inches(5.2), Inches(0.6), image["caption"], 12, color=muted)
            except Exception:
                pass

    if abstract:
        bullet_slide("Overview", key_points(abstract["content"], 4))
    for section in body_sections:
        images = images_by_section.get(section["heading"], [])
        points = key_points(section["content"], 4) or [_trim(section["content"], 40)]
        bullet_slide(_clean_heading(section["heading"]), points, images[0] if images else None)
        for extra in images[1:]:
            bullet_slide(_clean_heading(section["heading"]), [extra.get("caption") or "Figure"], extra)
    for image in loose_images[:6]:
        bullet_slide("Figure", [image.get("caption") or "Figure from the paper"], image)
    for table in paper.get("tables", [])[:4]:
        number += 1
        slide = deck.slides.add_slide(blank)
        header(slide, table.get("caption") or "Table", number)
        rows, cols = len(table["rows"][:12]), len(table["rows"][0])
        shape = slide.shapes.add_table(rows, cols, Inches(0.8), Inches(1.6), Inches(11.7), Inches(0.45) * rows)
        for r, row in enumerate(table["rows"][:12]):
            for c, value in enumerate(row):
                cell = shape.table.cell(r, c)
                cell.text = value
                for paragraph in cell.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = Pt(14)
    references = next((s for s in sections if s["heading"] == "References"), None)
    if references:
        entries = [e.strip() for e in references["content"].split("\n\n") if e.strip()][:6]
        number += 1
        slide = deck.slides.add_slide(blank)
        header(slide, "Key references", number)
        frame = text_box(slide, Inches(0.7), Inches(1.5), Inches(11.8), Inches(5.2), "", 14)
        for index, entry in enumerate(entries):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.text = entry
            paragraph.space_after = Pt(8)
            for run in paragraph.runs:
                run.font.size, run.font.color.rgb = Pt(14), ink
    number += 1
    slide = deck.slides.add_slide(blank)
    text_box(slide, Inches(0.9), Inches(2.8), Inches(11.5), Inches(1.5), "Thank you", 44, True)
    text_box(slide, Inches(0.9), Inches(4.0), Inches(11.5), Inches(1.0), "Questions?", 24, color=muted)

    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


# ------------------------------------------------------------------ poster

def build_poster(paper: dict[str, Any]) -> bytes:
    """48 x 36 inch landscape poster, three columns, auto-shrinking text so it fits on one page."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import BaseDocTemplate, Frame, Image, KeepTogether, PageTemplate, Paragraph, Spacer
    from reportlab.platypus.doctemplate import LayoutError
    from xml.sax.saxutils import escape as xml_escape

    from paper_report import _register_fonts

    regular, bold = _register_fonts()
    width, height = 48 * inch, 36 * inch
    margin, gap, banner = 1.0 * inch, 0.8 * inch, 5.0 * inch
    column_width = (width - 2 * margin - 2 * gap) / 3
    accent = colors.HexColor("#2f6f4f")
    sections = [s for s in paper["sections"] if s["content"].strip()]
    images_by_section: dict[str, list[dict[str, Any]]] = {}
    for image in paper.get("images", []):
        images_by_section.setdefault(image.get("section") or "", []).append(image)

    def story_for(size: float) -> list:
        heading = ParagraphStyle("h", fontName=bold, fontSize=size * 1.35, leading=size * 1.6, textColor=accent, spaceBefore=size * 0.8, spaceAfter=size * 0.4)
        body = ParagraphStyle("b", fontName=regular, fontSize=size, leading=size * 1.3, alignment=TA_JUSTIFY, spaceAfter=size * 0.4)
        bullet = ParagraphStyle("li", parent=body, leftIndent=size * 1.2, bulletIndent=size * 0.2, alignment=0)
        caption = ParagraphStyle("c", fontName=regular, fontSize=size * 0.75, leading=size, alignment=TA_CENTER, textColor=colors.HexColor("#5f6b7a"), spaceAfter=size * 0.6)
        small = ParagraphStyle("s", fontName=regular, fontSize=size * 0.65, leading=size * 0.85, spaceAfter=size * 0.2)
        story: list = []
        for section in sections:
            name = section["heading"]
            if name in FRONT - {"Abstract"}:
                continue
            block: list = [Paragraph(xml_escape(_clean_heading(name)), heading)]
            if name == "Abstract":
                block.append(Paragraph(xml_escape(_CITATION.sub("", section["content"]).replace("\n\n", " ")), body))
            elif name == "References":
                for entry in [e.strip() for e in section["content"].split("\n\n") if e.strip()][:6]:
                    block.append(Paragraph(xml_escape(entry), small))
            else:
                for point in key_points(section["content"], 4) or [_trim(section["content"], 50)]:
                    block.append(Paragraph(xml_escape(point), bullet, bulletText="•"))
            story.append(KeepTogether(block[:2]))
            story.extend(block[2:])
            for image in images_by_section.get(name, [])[:2]:
                try:
                    reader = ImageReader(io.BytesIO(image["bytes"]))
                    iw, ih = reader.getSize()
                    scale = min(column_width / iw, (height * 0.3) / ih)
                    story.append(Spacer(1, size * 0.3))
                    story.append(Image(io.BytesIO(image["bytes"]), iw * scale, ih * scale))
                    if image.get("caption"):
                        story.append(Paragraph(xml_escape(image["caption"]), caption))
                except Exception:
                    continue
        return story

    def draw_banner(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(accent)
        canvas.rect(0, height - banner, width, banner, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        title = paper["title"]
        title_size = 110 if len(title) < 70 else 84 if len(title) < 110 else 64
        canvas.setFont(bold, title_size)
        while canvas.stringWidth(title, bold, title_size) > width - 2 * margin and title_size > 40:
            title_size -= 4
            canvas.setFont(bold, title_size)
        canvas.drawCentredString(width / 2, height - banner * 0.45, title)
        authors = "   |   ".join(paper.get("author_lines", [])[:4])
        if authors:
            canvas.setFont(regular, 44)
            canvas.drawCentredString(width / 2, height - banner * 0.8, authors[:180])
        canvas.restoreState()

    for size in (54, 48, 44, 40, 36, 32, 28, 25, 22, 20, 18):
        buffer = io.BytesIO()
        frames = [Frame(margin + i * (column_width + gap), margin, column_width, height - banner - 2 * margin + 0.4 * inch,
                        id=f"col{i}", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0) for i in range(3)]
        document = BaseDocTemplate(buffer, pagesize=(width, height), leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin,
                                   title=paper["title"])
        document.addPageTemplates([PageTemplate(id="poster", frames=frames, onPage=draw_banner)])
        try:
            document.build(story_for(size))
        except LayoutError:
            continue
        data = buffer.getvalue()
        if document.page <= 1:
            return data
    return data  # very long papers: smallest size, may spill onto a second page
