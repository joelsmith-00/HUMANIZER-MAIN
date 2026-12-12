"""Read a student's Word paper into title / authors / sections / figures / tables, so it can be
rebuilt in a publisher layout by paper_builder.build_paper_docx (or exported to LaTeX).

The text itself is never changed: every paragraph is copied as written. Only layout changes.
"""

from __future__ import annotations

import io
import re
from typing import Any

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from format_checker import _HEADING_NUMBER, _match_section
from paper_builder import to_roman

_FIG_CAPTION = re.compile(r"^\s*(?:Fig\.|Figure)\s*\d+\s*[.:]\s*", re.IGNORECASE)
_TABLE_LABEL = re.compile(r"^\s*TABLE\s+(?:[IVXLC]+|\d+)\b[.:]?\s*", re.IGNORECASE)
_INLINE_LEAD = re.compile(r"^\s*(abstract|index terms|keywords|key words)\s*[—–:-]+\s*", re.IGNORECASE)


class ReformatError(ValueError):
    pass


def _iter_blocks(document):
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _paragraph_images(paragraph: Paragraph, document) -> list[tuple[bytes, str]]:
    images = []
    for blip in paragraph._p.iter(qn("a:blip")):
        rel_id = blip.get(qn("r:embed"))
        part = document.part.related_parts.get(rel_id) if rel_id else None
        if part is not None and getattr(part, "content_type", "").startswith("image/"):
            extension = ".png" if "png" in part.content_type else ".jpg"
            if part.content_type in {"image/png", "image/jpeg", "image/jpg"}:
                images.append((part.blob, extension))
    return images


def _is_heading(paragraph: Paragraph, text: str) -> bool:
    style = (paragraph.style.name if paragraph.style is not None else "").lower()
    if style.startswith("heading"):
        return True
    words = len(text.split())
    if words > 10 or text.endswith("."):
        return False
    if _match_section(text):
        return True
    return _HEADING_NUMBER.match(text) is not None and text[:1].isalnum() and words <= 8


def _numbered_heading(name: str, number: int, spec: dict[str, Any]) -> str:
    if spec.get("heading_style") == "roman_numeral_small_caps":
        return f"{to_roman(number)}. {name}"
    return f"{number} {name}"


def parse_paper_docx(file_bytes: bytes, spec: dict[str, Any]) -> dict[str, Any]:
    try:
        document = Document(io.BytesIO(file_bytes))
    except Exception as exc:  # python-docx raises several types for broken files
        raise ReformatError("This does not look like a valid .docx file.") from exc

    keyword_heading = next((h for h in spec["sections"] if h in {"Index Terms", "Keywords"}), "Keywords")
    title = ""
    author_lines: list[str] = []
    sections: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    pending_table_caption = ""
    awaiting_table_caption = False
    pending_image_index: int | None = None
    body_number = 0

    def start(heading: str) -> dict[str, Any]:
        section = {"heading": heading, "blocks": []}
        sections.append(section)
        return section

    for block in _iter_blocks(document):
        if isinstance(block, Table):
            rows = [[cell.text.strip() for cell in row.cells] for row in block.rows]
            rows = [row for row in rows if any(row)]
            if not title or not rows:
                continue
            if current is None:
                # Author details are often laid out in a borderless table under the title.
                for row in block.rows:
                    for cell in row.cells:
                        for line in cell.text.splitlines():
                            if line.strip() and line.strip() not in author_lines:
                                author_lines.append(line.strip())
                continue
            if current["heading"] in {"Abstract", keyword_heading, "References"}:
                continue  # author tables at the top, or tables outside the body
            tables.append({"section": current["heading"], "caption": pending_table_caption, "rows": [row[:8] for row in rows[:40]]})
            pending_table_caption = ""
            continue

        paragraph = block
        text = paragraph.text.strip()
        found_images = _paragraph_images(paragraph, document)
        if found_images and current is not None:
            for data, extension in found_images:
                images.append({"bytes": data, "filename": f"image{len(images) + 1}{extension}", "section": current["heading"], "caption": ""})
            pending_image_index = len(images) - 1
        if not text:
            continue
        if not title:
            title = text
            continue

        if _FIG_CAPTION.match(text) and pending_image_index is not None:
            images[pending_image_index]["caption"] = _FIG_CAPTION.sub("", text).strip()
            pending_image_index = None
            continue
        if _TABLE_LABEL.match(text) and len(text) < 300:
            pending_table_caption = _TABLE_LABEL.sub("", text).strip()
            awaiting_table_caption = not pending_table_caption  # IEEE puts "TABLE I" and the caption on two lines
            continue
        if awaiting_table_caption:
            awaiting_table_caption = False
            if len(text) < 200 and not text.endswith("."):
                pending_table_caption = text
                continue
        lead = _INLINE_LEAD.match(text)
        key = _match_section(text)
        if lead:
            name = "Abstract" if lead.group(1).lower() == "abstract" else keyword_heading
            current = start(name)
            remainder = text[lead.end():].strip()
            if remainder:
                current["blocks"].append(remainder)
            continue
        if _is_heading(paragraph, text):
            name = _HEADING_NUMBER.sub("", text).strip().rstrip(":").strip()
            if key == "abstract":
                current = start("Abstract")
            elif key == "keywords":
                current = start(keyword_heading)
            elif key == "references" or name.lower() in {"references", "bibliography"}:
                current = start("References")
            elif name.lower() in {"acknowledgment", "acknowledgments", "acknowledgement", "acknowledgements"}:
                current = start("Acknowledgment")
            else:
                body_number += 1
                current = start(_numbered_heading(name.title() if name.isupper() else name, body_number, spec))
            continue
        if current is None:
            author_lines.append(text)
            continue
        current["blocks"].append(text)

    if not title:
        raise ReformatError("The document is empty.")
    if not any(section["heading"] not in {"Abstract", keyword_heading, "References"} for section in sections):
        raise ReformatError("No section headings were found. Put each heading (e.g. 'I. Introduction') on its own line and try again.")

    result_sections = []
    for section in sections:
        if section["heading"] == "References":
            entries = [re.sub(r"^\s*\[\d+\]\s*", "", block) for block in section["blocks"]]
            content = "\n\n".join(f"[{n}] {entry}" for n, entry in enumerate(entries, start=1)) if spec.get("citation_style") == "numbered_brackets" else "\n\n".join(entries)
        else:
            content = "\n\n".join(section["blocks"])
        result_sections.append({"heading": section["heading"], "content": content})

    # Long author paragraphs are body text that came before the first heading; keep only short lines.
    author_lines = [line for line in author_lines if len(line) <= 160][:12]
    return {"title": title, "author_lines": author_lines, "sections": result_sections, "images": images, "tables": tables}
