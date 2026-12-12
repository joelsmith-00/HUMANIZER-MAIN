"""Publisher format specs, reference formatting and the Word (.docx) paper builder.

Moved out of main.py so the formatting rules live in one place. main.py
re-exports these names, so existing imports such as ``main.FORMAT_SPECS`` keep working.
"""

from __future__ import annotations

import io
import re
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

FORMAT_SPECS: dict[str, dict[str, Any]] = {
    "ieee": {
        "label": "IEEE",
        "description": "Two-column conference paper (US Letter) with numbered citations in order of first use.",
        "sections": ["Abstract", "Index Terms", "I. Introduction", "II. Related Work", "III. Methodology", "IV. Results and Discussion", "V. Conclusion", "References"],
        "citation_style": "numbered_brackets",
        "layout": "two_column",
        "font": "Times New Roman",
        "body_pt": 10,
        "front_matter_pt": 9,
        "reference_pt": 8,
        "heading_style": "roman_numeral_small_caps",
        # IEEE conference template (US Letter): 0.75" top, 1" bottom, 0.625" sides, 0.25" column gap.
        "margins": {"top": 0.75, "bottom": 1.0, "left": 0.625, "right": 0.625},
        "column_spacing_in": 0.25,
        "words_per_page": 600,
        "abstract_words": [150, 250],
        "keyword_count": [3, 10],
        "typical_page_limit": 6,
    },
    "acm": {
        "label": "ACM",
        "description": "Two-column computing paper with numbered citations.",
        "sections": ["Abstract", "CCS Concepts", "Keywords", "1 Introduction", "2 Related Work", "3 Methodology", "4 Results", "5 Conclusion", "References"],
        "citation_style": "numbered_brackets",
        "layout": "two_column",
        "font": "Times New Roman",
        "body_pt": 9,
        "front_matter_pt": 9,
        "reference_pt": 7,
        "heading_style": "arabic_numeral_bold",
        "margins": {"top": 0.75, "bottom": 0.75, "left": 0.75, "right": 0.75},
        "column_spacing_in": 0.33,
        "words_per_page": 600,
        "abstract_words": [100, 250],
        "keyword_count": [3, 8],
        "typical_page_limit": 10,
    },
    "springer": {
        "label": "Springer",
        "description": "Single-column research paper with author-year citations.",
        "sections": ["Abstract", "Keywords", "1 Introduction", "2 Related Work", "3 Methodology", "4 Results and Discussion", "5 Conclusion", "References"],
        "citation_style": "author_year",
        "layout": "single_column",
        "font": "Times New Roman",
        "body_pt": 10,
        "front_matter_pt": 9,
        "reference_pt": 9,
        "heading_style": "arabic_numeral_bold",
        "margins": {"top": 0.7, "bottom": 0.7, "left": 0.7, "right": 0.7},
        "column_spacing_in": 0.25,
        "words_per_page": 475,
        "abstract_words": [150, 250],
        "keyword_count": [4, 6],
        "typical_page_limit": 15,
    },
}

FRONT_MATTER_HEADINGS = {"Abstract", "Index Terms", "Keywords", "CCS Concepts"}
UNNUMBERED_BODY_HEADINGS = {"Acknowledgment", "References"}
ACKNOWLEDGMENT_HEADING = "Acknowledgment"

# Typical limits only. Every conference publishes its own call for papers, so the UI labels these
# "verify with your conference" and never claims they are official rules.
CONFERENCE_PRESETS: list[dict[str, Any]] = [
    {"id": "ieee-conf-6", "label": "IEEE conference (6 pages)", "publisher_format": "ieee", "pages": 6},
    {"id": "ieee-conf-8", "label": "IEEE conference, extended (8 pages)", "publisher_format": "ieee", "pages": 8},
    {"id": "ieee-conf-4", "label": "IEEE short paper / poster (4 pages)", "publisher_format": "ieee", "pages": 4},
    {"id": "acm-short-4", "label": "ACM short paper (4 pages)", "publisher_format": "acm", "pages": 4},
    {"id": "acm-full-10", "label": "ACM full paper (10 pages)", "publisher_format": "acm", "pages": 10},
    {"id": "lncs-full-12", "label": "Springer LNCS full paper (12 pages)", "publisher_format": "springer", "pages": 12},
    {"id": "lncs-short-6", "label": "Springer LNCS short paper (6 pages)", "publisher_format": "springer", "pages": 6},
]

MAX_TABLE_ROWS = 40
MAX_TABLE_COLUMNS = 8


def to_roman(number: int) -> str:
    values = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
              (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
    result = ""
    for value, numeral in values:
        while number >= value:
            result += numeral
            number -= value
    return result


class PaperInputError(ValueError):
    """Raised when tables or equations sent by the client are malformed."""


def clean_tables(raw: Any, valid_sections: list[str]) -> list[dict[str, Any]]:
    """Validate the `tables` form field: [{section, caption, rows: [[cell, ...], ...]}]. First row is the header."""
    if not raw:
        return []
    if not isinstance(raw, list) or len(raw) > 20:
        raise PaperInputError("tables must be a list of at most 20 tables.")
    tables = []
    for number, table in enumerate(raw, start=1):
        if not isinstance(table, dict):
            raise PaperInputError(f"Table {number} must be an object.")
        section = str(table.get("section", "")).strip()
        if section not in valid_sections:
            raise PaperInputError(f"Table {number}: choose one of the body sections for it.")
        rows = table.get("rows")
        if not isinstance(rows, list) or not rows or not all(isinstance(row, list) for row in rows):
            raise PaperInputError(f"Table {number} needs at least a header row.")
        if len(rows) > MAX_TABLE_ROWS or any(len(row) > MAX_TABLE_COLUMNS for row in rows):
            raise PaperInputError(f"Table {number}: at most {MAX_TABLE_ROWS} rows and {MAX_TABLE_COLUMNS} columns.")
        width = max(len(row) for row in rows)
        if width == 0:
            raise PaperInputError(f"Table {number} has no columns.")
        cells = [[str(cell).strip()[:300] for cell in row] + [""] * (width - len(row)) for row in rows]
        tables.append({"section": section, "caption": str(table.get("caption", "")).strip()[:300], "rows": cells})
    return tables


def clean_equations(raw: Any, valid_sections: list[str]) -> list[dict[str, str]]:
    """Validate the `equations` form field: [{section, text}] where text is LaTeX math or plain text."""
    if not raw:
        return []
    if not isinstance(raw, list) or len(raw) > 40:
        raise PaperInputError("equations must be a list of at most 40 equations.")
    equations = []
    for number, equation in enumerate(raw, start=1):
        if not isinstance(equation, dict):
            raise PaperInputError(f"Equation {number} must be an object.")
        section = str(equation.get("section", "")).strip()
        text = str(equation.get("text", "")).strip()
        if section not in valid_sections:
            raise PaperInputError(f"Equation {number}: choose one of the body sections for it.")
        if not text or len(text) > 500:
            raise PaperInputError(f"Equation {number} must be 1 to 500 characters.")
        equations.append({"section": section, "text": text})
    return equations

_REQUIRED_REFERENCE_FIELDS = ("authors", "title", "venue", "year")
_OPTIONAL_REFERENCE_FIELDS = ("volume", "number", "pages", "doi")


class ReferenceError(ValueError):
    """Raised when a supplied reference is missing required fields."""


def _page_range(pages: str) -> str:
    return re.sub(r"(?<=\d)\s*-{1,2}\s*(?=\d)", "–", pages.strip())


def _clean_doi(doi: str) -> str:
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi.strip(), flags=re.IGNORECASE)


def format_reference(reference: dict[str, str], index: int, publisher_format: str) -> str:
    """Format one user-supplied reference. Never adds information the user did not give."""
    authors = reference["authors"].strip()
    title = reference["title"].strip().rstrip(".")
    venue = reference["venue"].strip().rstrip(".")
    year = reference["year"].strip()
    volume = reference.get("volume", "").strip()
    number = reference.get("number", "").strip()
    pages = _page_range(reference.get("pages", ""))
    doi = _clean_doi(reference.get("doi", ""))

    if publisher_format == "springer":
        text = f"{authors} ({year}) {title}. {venue}"
        if volume:
            text += f" {volume}"
            if number:
                text += f"({number})"
        if pages:
            text += f":{pages}" if volume else f", pp. {pages}"
        text += "."
        if doi:
            text += f" https://doi.org/{doi}"
        return text

    if publisher_format == "acm":
        text = f"[{index}] {authors}. {year}. {title}. {venue}"
        if volume:
            text += f" {volume}"
            if number:
                text += f", {number}"
        if pages:
            text += f", {pages}"
        text += "."
        if doi:
            text += f" https://doi.org/{doi}"
        return text

    # IEEE: [n] A. Author, "Title," Venue, vol. x, no. y, pp. a–b, year, doi: ...
    parts = [f"[{index}] {authors}, “{title},” {venue}"]
    if volume:
        parts.append(f"vol. {volume}")
    if number:
        parts.append(f"no. {number}")
    if pages:
        parts.append(f"pp. {pages}" if re.search(r"–", pages) else f"p. {pages}")
    parts.append(year)
    text = ", ".join(parts)
    if doi:
        text += f", doi: {doi}"
    return text + "."


def format_references(references: list[Any], publisher_format: str) -> str:
    formatted = []
    for index, reference in enumerate(references, start=1):
        if not isinstance(reference, dict) or any(not isinstance(reference.get(field), str) for field in _REQUIRED_REFERENCE_FIELDS):
            raise ReferenceError("Each reference must include authors, title, venue, and year strings.")
        if any(not reference[field].strip() for field in _REQUIRED_REFERENCE_FIELDS):
            raise ReferenceError("Reference fields cannot be empty.")
        if any(field in reference and not isinstance(reference[field], str) for field in _OPTIONAL_REFERENCE_FIELDS):
            raise ReferenceError("Optional reference fields (volume, number, pages, doi) must be strings.")
        formatted.append(format_reference(reference, index, publisher_format))
    return "\n\n".join(formatted)


def format_keywords(raw: str) -> str:
    """Normalize user keywords: split on commas/semicolons, de-duplicate, sort alphabetically."""
    seen = {}
    for part in re.split(r"[;,\n]", raw or ""):
        keyword = re.sub(r"\s+", " ", part).strip().rstrip(".")
        if keyword and keyword.lower() not in seen:
            seen[keyword.lower()] = keyword
    ordered = sorted(seen.values(), key=str.lower)
    if not ordered:
        return ""
    ordered[0] = ordered[0][:1].upper() + ordered[0][1:]
    return ", ".join(ordered)


def set_document_columns(section, column_count: int, spacing_twips: int = 360) -> None:
    columns = section._sectPr.find(qn("w:cols"))
    if columns is None:
        columns = OxmlElement("w:cols")
        section._sectPr.append(columns)
    columns.set(qn("w:num"), str(column_count))
    if column_count > 1:
        columns.set(qn("w:space"), str(spacing_twips))


def _apply_margins(section, spec: dict[str, Any]) -> None:
    margins = spec.get("margins", {})
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(margins.get("top", 0.7))
    section.bottom_margin = Inches(margins.get("bottom", 0.7))
    section.left_margin = Inches(margins.get("left", 0.7))
    section.right_margin = Inches(margins.get("right", 0.7))


def add_paper_image(document: Document, image_bytes: bytes, caption: str, max_width: float, figure_number: int) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run()
    run.add_picture(io.BytesIO(image_bytes), width=Inches(max_width))
    caption_paragraph = document.add_paragraph()
    caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_run = caption_paragraph.add_run(f"Fig. {figure_number}. {caption}")
    caption_run.bold = False
    caption_run.font.name = "Times New Roman"
    caption_run.font.size = Pt(8)
    caption_paragraph.paragraph_format.space_after = Pt(6)


_GREEK = {name: chr(code) for name, code in (
    ("alpha", 945), ("beta", 946), ("gamma", 947), ("delta", 948), ("epsilon", 949), ("varepsilon", 949), ("zeta", 950),
    ("eta", 951), ("theta", 952), ("lambda", 955), ("mu", 956), ("nu", 957), ("xi", 958), ("pi", 960), ("rho", 961),
    ("sigma", 963), ("tau", 964), ("phi", 966), ("varphi", 966), ("chi", 967), ("psi", 968), ("omega", 969),
    ("Gamma", 915), ("Delta", 916), ("Theta", 920), ("Lambda", 923), ("Pi", 928), ("Sigma", 931), ("Phi", 934), ("Omega", 937),
)}
_SYMBOLS = {
    "times": "\u00d7", "cdot": "\u00b7", "leq": "\u2264", "le": "\u2264", "geq": "\u2265", "ge": "\u2265", "neq": "\u2260",
    "approx": "\u2248", "pm": "\u00b1", "infty": "\u221e", "sum": "\u2211", "prod": "\u220f", "int": "\u222b",
    "partial": "\u2202", "nabla": "\u2207", "in": "\u2208", "rightarrow": "\u2192", "to": "\u2192", "leftarrow": "\u2190",
    "sqrt": "\u221a", "log": "log", "exp": "exp", "max": "max", "min": "min", "sin": "sin", "cos": "cos", "tanh": "tanh",
    "left": "", "right": "", "quad": "  ", ",": " ", ";": " ", "!": "",
}
_SUPERSCRIPT = str.maketrans("0123456789+-=()niT", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b\u207c\u207d\u207e\u207f\u2071\u1d40")
_SUBSCRIPT = str.maketrans("0123456789+-=()aeoxijt", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b\u208c\u208d\u208e\u2090\u2091\u2092\u2093\u1d62\u2c7c\u209c")


def latex_to_text(equation: str) -> str:
    """Readable Unicode for simple LaTeX math, for the Word file. LaTeX export keeps the original."""
    text = equation.strip().strip("$")
    for _ in range(3):
        text = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", lambda m: f"({m.group(1)})/({m.group(2)})", text)
        text = re.sub(r"\\sqrt\{([^{}]*)\}", lambda m: "\u221a(" + m.group(1) + ")", text)
        text = re.sub(r"\\(?:mathrm|mathbf|mathit|text|operatorname|hat|bar|vec)\{([^{}]*)\}", lambda m: m.group(1), text)

    def script(match: re.Match, table: dict) -> str:
        body = match.group(1) or match.group(2)
        converted = body.translate(table)
        if all(ord(char) > 127 or char == " " for char in converted):
            return converted
        return ("^" if table is _SUPERSCRIPT else "_") + (f"({body})" if len(body) > 1 else body)

    text = re.sub(r"\\([A-Za-z]+|[,;!])", lambda m: _GREEK.get(m.group(1), _SYMBOLS.get(m.group(1), m.group(1))), text)
    text = re.sub(r"\^\{([^{}]*)\}|\^(\S)", lambda m: script(m, _SUPERSCRIPT), text)
    text = re.sub(r"_\{([^{}]*)\}|_(\S)", lambda m: script(m, _SUBSCRIPT), text)
    return re.sub(r"\s+", " ", text.replace("{", "").replace("}", "")).strip()


def add_paper_table(document: Document, rows: list[list[str]], caption: str, table_number: int, spec: dict[str, Any],
                    max_width_in: float = 3.4) -> None:
    """IEEE style: 'TABLE I' and the caption in small caps, centred ABOVE the table; header row bold."""
    is_ieee = spec.get("heading_style") == "roman_numeral_small_caps"
    label = f"TABLE {to_roman(table_number)}" if is_ieee else f"Table {table_number}."
    label_paragraph = document.add_paragraph()
    label_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    label_paragraph.paragraph_format.keep_with_next = True
    label_paragraph.paragraph_format.space_before = Pt(6)
    label_paragraph.paragraph_format.space_after = Pt(0 if is_ieee else 2)
    label_run = label_paragraph.add_run(label if is_ieee else f"{label} {caption}".strip())
    label_run.font.size = Pt(8)
    label_run.font.name = spec["font"]
    if is_ieee and caption:
        caption_paragraph = document.add_paragraph()
        caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption_paragraph.paragraph_format.keep_with_next = True
        caption_paragraph.paragraph_format.space_after = Pt(2)
        caption_run = caption_paragraph.add_run(caption)
        caption_run.font.small_caps = True
        caption_run.font.size = Pt(8)
        caption_run.font.name = spec["font"]

    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = document.styles["Table Grid"]
    table.autofit = False
    column_width = Inches(max_width_in / len(rows[0]))
    for column in table.columns:
        column.width = column_width
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            cell = table.cell(row_index, column_index)
            cell.width = column_width
            cell.text = ""
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.space_after = Pt(0)
            run = paragraph.add_run(value)
            run.font.size = Pt(8)
            run.font.name = spec["font"]
            run.bold = row_index == 0
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_after = Pt(4)


def add_equation(document: Document, text: str, equation_number: int, column_width_in: float, spec: dict[str, Any]) -> None:
    """Centred equation with its number '(n)' flush right, as in the IEEE template."""
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(4)
    stops = paragraph.paragraph_format.tab_stops
    stops.add_tab_stop(Inches(column_width_in / 2), WD_TAB_ALIGNMENT.CENTER)
    stops.add_tab_stop(Inches(column_width_in), WD_TAB_ALIGNMENT.RIGHT)
    paragraph.add_run("\t")
    equation_run = paragraph.add_run(latex_to_text(text))
    equation_run.italic = True
    equation_run.font.name = spec["font"]
    paragraph.add_run(f"\t({equation_number})")


def _add_author_lines(document: Document, author_lines: list[str], spec: dict[str, Any]) -> None:
    """Used by the reformatter, where author details come from free text instead of structured fields."""
    for index, line in enumerate(author_lines):
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(0)
        run = paragraph.add_run(line)
        run.font.name = spec["font"]
        run.font.size = Pt(11 if index == 0 else 9)
        run.italic = index > 0 and "@" not in line
    document.add_paragraph().paragraph_format.space_after = Pt(4)


def add_front_matter_section(document: Document, heading: str, content: str, spec: dict[str, Any]) -> None:
    lead_in = {
        "Abstract": "Abstract—",
        "Index Terms": "Index Terms—",
        "Keywords": "Keywords—",
        "CCS Concepts": "CCS Concepts—",
    }.get(heading)
    is_ieee = spec.get("heading_style") == "roman_numeral_small_caps"
    size = Pt(spec.get("front_matter_pt", spec["body_pt"]))
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.space_after = Pt(6)
    if lead_in:
        lead_run = paragraph.add_run(lead_in)
        lead_run.bold = True
        lead_run.italic = True
        lead_run.font.name = spec["font"]
        lead_run.font.size = size
        text_run = paragraph.add_run(content.strip())
        # IEEE sets the abstract and index terms in bold 9 pt.
        text_run.bold = is_ieee
        text_run.font.name = spec["font"]
        text_run.font.size = size
    else:
        heading_run = paragraph.add_run(heading)
        heading_run.bold = True
        heading_run.font.name = spec["font"]
        heading_run.font.size = size
        if content.strip():
            paragraph.add_run(f" {content.strip()}")


def _add_body_heading(document: Document, heading: str, spec: dict[str, Any]) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.space_before = Pt(8)
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(heading)
    run.font.name = spec["font"]
    if spec.get("heading_style") == "roman_numeral_small_caps":
        # IEEE level-1 headings: centered, small caps, body size, not bold.
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run.font.small_caps = True
        run.font.size = Pt(spec["body_pt"])
    else:
        run.bold = True
        run.font.size = Pt(spec["body_pt"] + 1)


def _add_reference_entries(document: Document, content: str, spec: dict[str, Any]) -> None:
    for entry in [block.strip() for block in content.split("\n\n") if block.strip()]:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        paragraph.paragraph_format.left_indent = Inches(0.25)
        paragraph.paragraph_format.first_line_indent = Inches(-0.25)
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(entry)
        run.font.name = spec["font"]
        run.font.size = Pt(spec.get("reference_pt", spec["body_pt"]))


def _add_author_block(document: Document, authors: list[dict[str, str]], spec: dict[str, Any], header_section) -> None:
    column_count = min(3, len(authors))
    row_count = (len(authors) + column_count - 1) // column_count
    author_table = document.add_table(rows=row_count, cols=column_count)
    author_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    author_table.autofit = False
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement(f"w:{edge}")
        border.set(qn("w:val"), "nil")
        borders.append(border)
    author_table._tbl.tblPr.append(borders)
    table_width = header_section.page_width - header_section.left_margin - header_section.right_margin
    column_width = table_width // column_count
    for column in author_table.columns:
        column.width = column_width
    for row in author_table.rows:
        row.height = Inches(0.9)
        for cell in row.cells:
            cell.width = column_width
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            cell_margins = OxmlElement("w:tcMar")
            for edge, value in (("top", "80"), ("start", "100"), ("bottom", "80"), ("end", "100")):
                margin = OxmlElement(f"w:{edge}")
                margin.set(qn("w:w"), value)
                margin.set(qn("w:type"), "dxa")
                cell_margins.append(margin)
            cell._tc.get_or_add_tcPr().append(cell_margins)

    for author_index, author in enumerate(authors):
        row_index, column_index = divmod(author_index, column_count)
        cell = author_table.cell(row_index, column_index)
        name_paragraph = cell.paragraphs[0]
        name_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        name_paragraph.paragraph_format.space_after = Pt(1)
        name_run = name_paragraph.add_run(author["name"])
        name_run.font.name = spec["font"]
        name_run.font.size = Pt(11 if spec.get("heading_style") == "roman_numeral_small_caps" else 10)
        name_run.bold = spec.get("heading_style") != "roman_numeral_small_caps"

        location = ", ".join(part.strip() for part in (author.get("city", ""), author.get("country", "")) if part.strip())
        affiliation_lines = [
            (author.get("department", ""), True),
            (author.get("university", ""), True),
            (location, True),
            (author.get("email", ""), False),
        ]
        for line, italic in affiliation_lines:
            if line.strip():
                detail_paragraph = cell.add_paragraph()
                detail_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                detail_paragraph.paragraph_format.space_after = Pt(0)
                detail_run = detail_paragraph.add_run(line.strip())
                detail_run.italic = italic
                detail_run.font.name = spec["font"]
                detail_run.font.size = Pt(9 if spec.get("heading_style") == "roman_numeral_small_caps" else 8)


def build_paper_docx(
    title: str,
    authors: list[dict[str, str]],
    sections: list[dict[str, str]],
    spec: dict[str, Any],
    images: list[dict[str, Any]],
    tables: list[dict[str, Any]] | None = None,
    equations: list[dict[str, str]] | None = None,
    author_lines: list[str] | None = None,
    show_notice: bool = True,
) -> io.BytesIO:
    document = Document()
    header_section = document.sections[0]
    _apply_margins(header_section, spec)
    set_document_columns(header_section, 1)

    normal = document.styles["Normal"]
    normal.font.name = spec["font"]
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), spec["font"])
    normal.font.size = Pt(spec["body_pt"])

    title_paragraph = document.add_paragraph()
    title_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_paragraph.paragraph_format.space_after = Pt(12)
    title_run = title_paragraph.add_run(title)
    title_run.bold = spec.get("heading_style") != "roman_numeral_small_caps"
    title_run.font.name = spec["font"]
    title_run.font.size = Pt(24)
    if authors:
        _add_author_block(document, authors, spec, header_section)
    elif author_lines:
        _add_author_lines(document, author_lines, spec)

    front_sections = [section for section in sections if section["heading"] in FRONT_MATTER_HEADINGS]
    body_sections = [section for section in sections if section["heading"] not in FRONT_MATTER_HEADINGS]
    # IEEE starts the abstract in the first column; ACM and Springer set it full width above the body.
    front_matter_in_column = spec.get("heading_style") == "roman_numeral_small_caps"
    if not front_matter_in_column:
        for section_data in front_sections:
            add_front_matter_section(document, section_data["heading"], section_data["content"], spec)

    if show_notice:
        notice = document.add_paragraph()
        notice.alignment = WD_ALIGN_PARAGRAPH.CENTER
        notice_run = notice.add_run(
            "This is a structured draft generated from your content. Before submitting, copy this text into your target "
            "conference/journal's official template and verify formatting requirements, as exact specifications vary by venue."
        )
        notice_run.italic = True
        notice_run.font.size = Pt(8)

    if spec["layout"] == "two_column":
        body_section = document.add_section(WD_SECTION.CONTINUOUS)
        _apply_margins(body_section, spec)
        spacing_twips = int(round(spec.get("column_spacing_in", 0.25) * 1440))
        set_document_columns(body_section, 2, spacing_twips)
    else:
        body_section = header_section
        spacing_twips = 0

    if front_matter_in_column:
        for section_data in front_sections:
            add_front_matter_section(document, section_data["heading"], section_data["content"], spec)

    usable_width = body_section.page_width - body_section.left_margin - body_section.right_margin
    if spec["layout"] == "two_column":
        max_width = (usable_width - Inches(spacing_twips / 1440)) / 2 / Inches(1)
    else:
        max_width = usable_width / Inches(1)

    image_by_section: dict[str, list[dict[str, Any]]] = {}
    for image in images:
        image_by_section.setdefault(image["section"], []).append(image)
    table_by_section: dict[str, list[dict[str, Any]]] = {}
    for table in tables or []:
        table_by_section.setdefault(table["section"], []).append(table)
    equation_by_section: dict[str, list[dict[str, str]]] = {}
    for equation in equations or []:
        equation_by_section.setdefault(equation["section"], []).append(equation)
    figure_number = 1
    table_number = 1
    equation_number = 1
    for section_data in body_sections:
        heading = section_data["heading"]
        if heading == ACKNOWLEDGMENT_HEADING and not section_data["content"].strip():
            continue
        _add_body_heading(document, heading, spec)
        if heading == "References":
            _add_reference_entries(document, section_data["content"], spec)
            continue
        for image in image_by_section.get(heading, []):
            add_paper_image(document, image["bytes"], image["caption"], max_width, figure_number)
            figure_number += 1
        content_blocks = [block.strip() for block in section_data["content"].split("\n\n") if block.strip()]
        for block in content_blocks:
            paragraph = document.add_paragraph(block)
            paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            paragraph.paragraph_format.first_line_indent = Inches(0.2)
            paragraph.paragraph_format.line_spacing = 1.0
            paragraph.paragraph_format.space_after = Pt(0 if spec.get("heading_style") == "roman_numeral_small_caps" else 4)
        # Equations follow the section text; tables come last so they do not split a paragraph.
        for equation in equation_by_section.get(heading, []):
            add_equation(document, equation["text"], equation_number, max_width, spec)
            equation_number += 1
        for table in table_by_section.get(heading, []):
            add_paper_table(document, table["rows"], table["caption"], table_number, spec, max_width)
            table_number += 1

    output = io.BytesIO()
    document.save(output)
    output.seek(0)
    return output


def with_acknowledgment(sections: list[dict[str, str]], acknowledgment: str) -> list[dict[str, str]]:
    """Insert an unnumbered Acknowledgment section just before References."""
    text = (acknowledgment or "").strip()
    if not text:
        return sections
    result = [section for section in sections if section["heading"] != ACKNOWLEDGMENT_HEADING]
    insert_at = next((i for i, section in enumerate(result) if section["heading"] == "References"), len(result))
    result.insert(insert_at, {"heading": ACKNOWLEDGMENT_HEADING, "content": text})
    return result
