import re
import html
from collections import Counter
from pathlib import Path
from typing import Any

try:
    import pymupdf as fitz
except ImportError:
    import fitz


_CAPTION_RE = re.compile(r"^(?:fig(?:ure)?\.?|table)\s*\d*", re.IGNORECASE)
_LABEL_RE = re.compile(r"^(?:abstract|keywords?|index terms?)\s*[-—:]", re.IGNORECASE)
_REFERENCE_RE = re.compile(r"^(?:references|bibliography)\s*:?\s*$", re.IGNORECASE)
_NUMBERED_HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+)*|[IVXLCDM]+)[.)]?\s+\S+", re.IGNORECASE)
_LABEL_PREFIX_RE = re.compile(r"^(?:abstract|keywords?|index terms?)\b", re.IGNORECASE)
_LABEL_CAPTURE_RE = re.compile(r"^((?:abstract|keywords?|index terms?)\s*[-—:])\s*", re.IGNORECASE)
_LATIN_RE = re.compile(r"[A-Za-z]")


def _clean_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _rewriteable_text(block: dict[str, Any]) -> str:
    match = _LABEL_CAPTURE_RE.match(str(block["text"]))
    return str(block["text"])[match.end():].strip() if match else str(block["text"])


def _block_text(block: dict[str, Any]) -> str:
    lines = []
    for line in block.get("lines", []):
        line_text = "".join(str(span.get("text", "")) for span in line.get("spans", []))
        if line_text.strip():
            lines.append(line_text.strip())
    joined = ""
    for line in lines:
        if joined and joined.endswith("-") and line[:1].islower():
            joined += line
        else:
            joined = f"{joined} {line}".strip()
    return _clean_line(joined)


def _font_metadata(block: dict[str, Any]) -> tuple[str, float, bool, bool]:
    spans = [
        span
        for line in block.get("lines", [])
        for span in line.get("spans", [])
        if str(span.get("text", "")).strip()
    ]
    if not spans:
        return "", 0.0, False, False
    largest = max(spans, key=lambda span: float(span.get("size", 0)))
    flags = int(largest.get("flags", 0))
    font = str(largest.get("font", ""))
    return (
        font,
        float(largest.get("size", 0)),
        bool(flags & 16) or "bold" in font.lower(),
        bool(flags & 2) or "italic" in font.lower() or "oblique" in font.lower(),
    )


def _is_text_block(block: dict[str, Any]) -> bool:
    return block.get("type", 0) == 0 and bool(_block_text(block))


def _column_layout(blocks: list[dict[str, Any]], width: float) -> tuple[float | None, bool]:
    candidates = [block for block in blocks if _is_text_block(block)]
    if not candidates:
        return None, False
    left = [block for block in candidates if float(block["bbox"][0]) < width * 0.45]
    right = [block for block in candidates if float(block["bbox"][0]) > width * 0.5]
    if not left or not right:
        return None, False
    left_edge = max(float(block["bbox"][2]) for block in left)
    right_edge = min(float(block["bbox"][0]) for block in right)
    if right_edge <= left_edge:
        return width / 2, True
    return (left_edge + right_edge) / 2, True


def _classify(
    text: str,
    font_size: float,
    bold: bool,
    body_size: float,
    page: int,
    block_index: int,
    reference_started: bool,
) -> str:
    letters = sum(character.isalpha() for character in text)
    if not letters or letters / max(1, len(text.replace(" ", ""))) < 0.6:
        return "other"
    if re.fullmatch(r"(?:page\s*)?\d+", text, re.IGNORECASE):
        return "other"
    if _CAPTION_RE.match(text):
        return "caption"
    if _REFERENCE_RE.match(text):
        return "heading"
    if reference_started:
        return "reference"
    if _LABEL_RE.match(text) or _LABEL_PREFIX_RE.match(text):
        return "label_paragraph"
    if page == 0 and block_index < 2 and len(text.split()) <= 35:
        return "header"
    short_heading = (
        len(text.split()) <= 14
        and not text.endswith((".", "?", "!"))
        and (bold or font_size >= body_size * 1.15 or _NUMBERED_HEADING_RE.match(text))
    )
    if short_heading:
        return "heading"
    return "body"


def extract_blocks(pdf_bytes: bytes) -> list[dict[str, Any]]:
    """Extract text blocks in visual reading order with normalized layout metadata."""
    document = fitz.open(stream=pdf_bytes, filetype="pdf")
    extracted: list[dict[str, Any]] = []
    reference_started = False
    try:
        for page_number, page in enumerate(document):
            page_width = float(page.rect.width)
            page_height = float(page.rect.height)
            raw_blocks = [block for block in page.get_text("dict").get("blocks", []) if _is_text_block(block)]
            if not raw_blocks:
                continue
            sizes = [
                float(span.get("size", 0))
                for block in raw_blocks
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if str(span.get("text", "")).strip()
            ]
            body_size = Counter(round(size, 1) for size in sizes).most_common(1)[0][0] if sizes else 10.0
            gutter, two_columns = _column_layout(raw_blocks, page_width)
            prepared = []
            for block_index, block in enumerate(raw_blocks):
                text = _block_text(block)
                if not text:
                    continue
                x0, y0, x1, y1 = map(float, block["bbox"])
                font_family, font_size, bold, italic = _font_metadata(block)
                centered = page_width * 0.38 <= (x0 + x1) / 2 <= page_width * 0.62
                full_width = (
                    (x0 <= page_width * 0.12 and x1 >= page_width * 0.88)
                    or bool(_LABEL_RE.match(text))
                    or bool(_LABEL_PREFIX_RE.match(text))
                    or bool(_REFERENCE_RE.match(text))
                    or (centered and (font_size >= float(body_size) * 1.15 or (page_number == 0 and block_index < 2)))
                )
                if two_columns and not full_width:
                    column = "left" if (x0 + x1) / 2 < gutter else "right"
                else:
                    column = "full"
                prepared.append(
                    {
                        "raw_index": block_index,
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1,
                        "text": text,
                        "font_family": font_family,
                        "font_size": font_size,
                        "bold": bold,
                        "italic": italic,
                        "column": column,
                    }
                )

            full_blocks = [block for block in prepared if block["column"] == "full"]
            ordered: list[dict[str, Any]] = []
            cursor = 0.0
            for full_block in sorted(full_blocks, key=lambda block: (block["y0"], block["x0"])):
                band = [
                    block for block in prepared
                    if cursor <= block["y0"] < full_block["y0"] and block["column"] != "full"
                ]
                ordered.extend(sorted(band, key=lambda block: (0 if block["column"] == "left" else 1, block["y0"], block["x0"])))
                ordered.append(full_block)
                cursor = full_block["y1"]
            trailing = [
                block for block in prepared
                if cursor <= block["y0"] and block["column"] != "full"
            ]
            ordered.extend(sorted(trailing, key=lambda block: (0 if block["column"] == "left" else 1, block["y0"], block["x0"])))

            for block in ordered:
                kind = _classify(
                    block["text"],
                    block["font_size"],
                    block["bold"],
                    float(body_size),
                    page_number,
                    block["raw_index"],
                    reference_started,
                )
                if _REFERENCE_RE.match(block["text"]):
                    reference_started = True
                extracted.append(
                    {
                        "id": len(extracted),
                        "page": page_number + 1,
                        "bbox": [
                            block["x0"] / page_width,
                            block["y0"] / page_height,
                            block["x1"] / page_width,
                            block["y1"] / page_height,
                        ],
                        "column": block["column"],
                        "text": block["text"],
                        "font_family": block["font_family"],
                        "font_size": block["font_size"],
                        "bold": block["bold"],
                        "italic": block["italic"],
                        "kind": kind,
                        "rewritable": kind in {"body", "label_paragraph"},
                    }
                )
    finally:
        document.close()
    repeated_text = Counter(block["text"] for block in extracted)
    for block in extracted:
        if (
            repeated_text[block["text"]] > 1
            and block["kind"] not in {"header", "heading", "caption", "reference"}
            and (block["bbox"][1] < 0.12 or block["bbox"][3] > 0.88)
        ):
            block["kind"] = "other"
            block["rewritable"] = False
    if not extracted:
        raise ValueError("no extractable text found — this may be a scanned/image-only PDF")
    return extracted


def _font_name(font_family: str) -> str:
    lowered = font_family.lower()
    if any(token in lowered for token in ("mono", "courier", "consol")):
        return "HumanizerCousine"
    if any(token in lowered for token in ("serif", "times", "roman", "baskerville", "cambria")):
        return "HumanizerTinos"
    return "HumanizerArimo"


def _rewrite_font(block: dict[str, Any]) -> str:
    base = _font_name(str(block.get("font_family", "")))
    if block.get("bold") and block.get("italic"):
        return {"Times-Roman": "Times-BoldItalic", "Helvetica": "Helvetica-BoldOblique"}.get(base, base)
    if block.get("bold"):
        return {"Times-Roman": "Times-Bold", "Helvetica": "Helvetica-Bold"}.get(base, base)
    if block.get("italic"):
        return {"Times-Roman": "Times-Italic", "Helvetica": "Helvetica-Oblique"}.get(base, base)
    return base


def _font_file(block: dict[str, Any]) -> Path | None:
    family = str(block.get("font_family", "")).lower()
    if any(token in family for token in ("mono", "courier", "consol")):
        filename = "Cousine-BoldItalic.ttf" if block.get("bold") and block.get("italic") else (
            "Cousine-Bold.ttf" if block.get("bold") else "Cousine-Italic.ttf" if block.get("italic") else "Cousine-Regular.ttf"
        )
    elif any(token in family for token in ("serif", "times", "roman", "baskerville", "cambria")):
        filename = "Tinos-BoldItalic.ttf" if block.get("bold") and block.get("italic") else (
            "Tinos-Bold.ttf" if block.get("bold") else "Tinos-Italic.ttf" if block.get("italic") else "Tinos-Regular.ttf"
        )
    else:
        filename = "Arimo.ttf"
    path = Path(__file__).with_name("fonts") / filename
    return path if path.exists() else None


def _valid_rewrite(original: str, replacement: str) -> tuple[bool, str]:
    if not replacement.strip():
        return False, "EMPTY"
    compact = re.sub(r"\s+", "", replacement)
    if not _LATIN_RE.search(compact):
        return False, "NON_LATIN"
    if sum(character.isalpha() for character in compact) / max(1, len(compact)) < 0.6:
        return False, "MOSTLY_SYMBOLS_OR_DIGITS"
    # Gemini can preserve facts and sentence structure while changing wording
    # substantially; the fit check below remains the layout safety guard.
    if not 0.65 <= len(replacement) / max(1, len(original)) <= 1.5:
        return False, "LENGTH_RATIO"
    if abs(len(re.findall(r"(?<=[.!?])\s+", original)) - len(re.findall(r"(?<=[.!?])\s+", replacement))) > 2:
        return False, "SENTENCE_COUNT"
    return True, ""


def _text_fits(page: Any, rect: Any, text: str, font: str, size: float, font_file: Path | None = None) -> bool:
    if font_file:
        page.insert_font(fontfile=str(font_file), fontname=font)
    if hasattr(page, "insert_htmlbox"):
        probe = fitz.open()
        probe_page = probe.new_page(width=page.rect.width, height=page.rect.height)
        if font_file:
            probe_page.insert_font(fontfile=str(font_file), fontname=font)
        html_text = html.escape(text)
        result = probe_page.insert_htmlbox(
            rect,
            f'<div style="font-family:{font};font-size:{size}pt;text-align:justify;">{html_text}</div>',
        )
        probe.close()
        return result[0] >= 0
    probe = fitz.open()
    probe_page = probe.new_page(width=page.rect.width, height=page.rect.height)
    spare = probe_page.insert_textbox(rect, text, fontsize=size, fontname=font, align=fitz.TEXT_ALIGN_JUSTIFY)
    probe.close()
    return spare >= 0


def _sample_background(page: Any, rect: Any) -> tuple[float, float, float]:
    sample = fitz.Rect(max(0, rect.x0 - 2), max(0, rect.y0 - 2), min(page.rect.width, rect.x0 + 2), min(page.rect.height, rect.y0 + 2))
    pixmap = page.get_pixmap(matrix=fitz.Matrix(1, 1), clip=sample, alpha=False)
    if not pixmap.samples:
        return (1, 1, 1)
    channels = pixmap.n
    values = [sum(pixmap.samples[index + channel] for index in range(0, len(pixmap.samples), channels)) / max(1, len(pixmap.samples) // channels) / 255 for channel in range(3)]
    return tuple(values)


def apply_rewrites(pdf_bytes: bytes, rewrites: dict[int, str]) -> tuple[bytes, dict[str, Any]]:
    """Apply validated edits in place and preserve all blocks that cannot safely fit."""
    document = fitz.open(stream=pdf_bytes, filetype="pdf")
    blocks = {int(block["id"]): block for block in extract_blocks(pdf_bytes)}
    report: dict[str, Any] = {"rewritten": [], "skipped": []}
    try:
        for block_id, replacement in rewrites.items():
            block = blocks.get(int(block_id))
            if not block or not block.get("rewritable"):
                report["skipped"].append({"id": block_id, "reason": "NOT_REWRITABLE"})
                continue
            original = _rewriteable_text(block)
            replacement_body = str(replacement)
            label_match = _LABEL_CAPTURE_RE.match(str(block["text"]))
            valid, reason = _valid_rewrite(original, replacement_body)
            if not valid:
                report["skipped"].append({"id": block_id, "reason": reason})
                continue
            page = document.load_page(int(block["page"]) - 1)
            replacement_text = (
                f"{label_match.group(1)} {replacement_body}"
                if label_match else replacement_body
            )
            width, height = page.rect.width, page.rect.height
            left, top, right, bottom = block["bbox"]
            rect = fitz.Rect(left * width, top * height, right * width, bottom * height)
            font = _rewrite_font(block)
            font_file = _font_file(block)
            if font_file:
                page.insert_font(fontfile=str(font_file), fontname=font)
            font_size = float(block.get("font_size") or 10)
            fitting_size = None
            for scale in (1.0, 0.98, 0.96, 0.94, 0.92):
                candidate_size = font_size * scale
                if _text_fits(page, rect, replacement_text, font, candidate_size, font_file):
                    fitting_size = candidate_size
                    break
            if fitting_size is None:
                report["skipped"].append({"id": block_id, "reason": "DOES_NOT_FIT"})
                continue
            fill = _sample_background(page, rect)
            page.add_redact_annot(rect, fill=fill)
            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                text=fitz.PDF_REDACT_TEXT_REMOVE,
            )
            if hasattr(page, "insert_htmlbox"):
                flags = "font-weight:bold;" if block.get("bold") else ""
                flags += "font-style:italic;" if block.get("italic") else ""
                html_text = html.escape(replacement_text)
                markup = f'<div style="font-family:{font}; font-size:{fitting_size}pt; {flags} text-align:justify;">{html_text}</div>'
                page.insert_htmlbox(rect, markup, css="", overlay=True)
            else:
                page.insert_textbox(rect, replacement_text, fontsize=fitting_size, fontname=font, align=fitz.TEXT_ALIGN_JUSTIFY, overlay=True)
            report["rewritten"].append(block_id)
        return document.tobytes(garbage=4, deflate=True), report
    finally:
        document.close()
