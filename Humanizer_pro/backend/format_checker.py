"""Rule-based publisher format checker (no AI calls).

``check_paper`` takes the paragraphs extracted from an uploaded .docx/.pdf/.txt
paper and reports, check by check, how well it follows the selected publisher's
conventions (IEEE by default). Every check returns one of:

    pass  - meets the convention
    warn  - probably needs attention
    fail  - clearly missing or broken
    info  - advice only; not counted in the score
"""

from __future__ import annotations

import re
from typing import Any

from paper_builder import FORMAT_SPECS

ROMAN = r"(?:X{0,3})(?:IX|IV|V?I{0,3})"
_HEADING_NUMBER = re.compile(rf"^\s*(?:{ROMAN}\.|\d+(?:\.\d+)*\.?|[A-H]\.)\s+", re.IGNORECASE)
_ARABIC_HEADING = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+[A-Z]")
_SECTION_ALIASES = {
    "abstract": ("abstract",),
    "keywords": ("index terms", "keywords", "key words"),
    "introduction": ("introduction",),
    "related_work": ("related work", "literature review", "literature survey", "background", "existing system"),
    "method": ("methodology", "method", "methods", "proposed system", "proposed method", "system design", "system architecture", "implementation"),
    "results": ("results", "results and discussion", "experimental results", "evaluation", "discussion", "performance analysis"),
    "conclusion": ("conclusion", "conclusions", "conclusion and future work", "conclusions and future work"),
    "acknowledgment": ("acknowledgment", "acknowledgments", "acknowledgement", "acknowledgements"),
    "references": ("references", "bibliography", "reference"),
}
_REQUIRED = ("abstract", "keywords", "introduction", "conclusion", "references")
_RECOMMENDED = ("related_work", "method", "results")
_LABELS = {
    "abstract": "Abstract",
    "keywords": "Index Terms / Keywords",
    "introduction": "Introduction",
    "related_work": "Related Work",
    "method": "Methodology",
    "results": "Results / Discussion",
    "conclusion": "Conclusion",
    "acknowledgment": "Acknowledgment",
    "references": "References",
}
_PLACEHOLDER_PATTERNS = (
    (r"\[citation needed\]", "[citation needed]"),
    (r"\[add your references", "[Add your references ...]"),
    (r"\[insert[^\]]*\]", "[insert ...]"),
    (r"\bTODO\b|\bTBD\b", "TODO / TBD"),
    (r"lorem ipsum", "lorem ipsum"),
    (r"\bX{2,}\b", "XX placeholder"),
    (r"\?\?", "?? marker"),
)
# Abbreviations IEEE lets authors use without definition, plus words that are often written in caps.
_KNOWN_ACRONYMS = {
    "IEEE", "ACM", "SI", "MKS", "CGS", "AC", "DC", "RMS", "USA", "UK", "EU", "OK", "TABLE", "FIG", "AND", "THE",
    "OF", "IN", "PDF", "URL", "PC", "ID", "AI", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
}
_AI_DISCLOSURE = re.compile(r"\b(chatgpt|gpt-?\d|claude|gemini|copilot|large language model|language model|generative ai|ai[- ]assisted|ai tool|artificial intelligence)\b", re.IGNORECASE)


def _normalize_heading(text: str) -> str:
    stripped = _HEADING_NUMBER.sub("", text.strip())
    return re.sub(r"[\s:.—–-]+$", "", stripped).strip().lower()


def _match_section(text: str) -> str | None:
    """Return the section key when ``text`` is a heading (or an inline 'Abstract—...' lead-in)."""
    candidate = text.strip()
    lowered = candidate.lower()
    for key in ("abstract", "keywords"):
        for alias in _SECTION_ALIASES[key]:
            if re.match(rf"^{alias}\s*[—–:-]", lowered) or _normalize_heading(candidate) == alias:
                return key
    if len(candidate.split()) > 8:
        return None
    normalized = _normalize_heading(candidate)
    for key, aliases in _SECTION_ALIASES.items():
        if normalized in aliases:
            return key
    return None


def _inline_body(text: str, key: str) -> str:
    for alias in _SECTION_ALIASES[key]:
        match = re.match(rf"^\s*{alias}\s*[—–:-]+\s*(.*)$", text, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).strip()
    return ""


def _words(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


def _expand_citations(text: str) -> list[int]:
    """Numbers cited in text, in order of appearance: [1], [1, 3], [2-4], [1]-[3]."""
    numbers: list[int] = []
    pattern = re.compile(r"\[(\d+)\]\s*[–-]\s*\[(\d+)\]|\[(\d+(?:\s*[,–-]\s*\d+)*)\]")
    for match in pattern.finditer(text):
        if match.group(1):
            start, end = int(match.group(1)), int(match.group(2))
            numbers.extend(range(start, end + 1) if 0 < end - start < 50 else [start, end])
            continue
        for part in re.split(r"\s*,\s*", match.group(3)):
            bounds = re.split(r"\s*[–-]\s*", part)
            if len(bounds) == 2 and bounds[0].isdigit() and bounds[1].isdigit() and 0 < int(bounds[1]) - int(bounds[0]) < 50:
                numbers.extend(range(int(bounds[0]), int(bounds[1]) + 1))
            else:
                numbers.extend(int(bound) for bound in bounds if bound.isdigit())
    return numbers


def _check(check_id: str, label: str, status: str, message: str, details: list[str] | None = None) -> dict[str, Any]:
    return {"id": check_id, "label": label, "status": status, "message": message, "details": details or []}


def check_paper(paragraphs: list[dict[str, Any]], publisher_format: str = "ieee", max_pages: int | None = None) -> dict[str, Any]:
    spec = FORMAT_SPECS.get(publisher_format, FORMAT_SPECS["ieee"])
    numbered = spec["citation_style"] == "numbered_brackets"
    is_ieee = publisher_format == "ieee"
    texts = [str(paragraph.get("text", "")).strip() for paragraph in paragraphs if str(paragraph.get("text", "")).strip()]

    # Locate sections.
    found: dict[str, int] = {}
    section_of: list[str | None] = []
    current: str | None = None
    heading_rows: set[int] = set()
    for row, text in enumerate(texts):
        key = _match_section(text)
        if key and key not in found:
            found[key] = row
            current = key
            if not _inline_body(text, key):
                heading_rows.add(row)
        elif key is None and len(text.split()) <= 8 and _HEADING_NUMBER.match(text) and not text.rstrip().endswith("."):
            heading_rows.add(row)
            if current not in (None, "references"):
                current = "body"
        section_of.append(current)

    def section_text(key: str) -> str:
        if key not in found:
            return ""
        start = found[key]
        parts = [_inline_body(texts[start], key)] if _inline_body(texts[start], key) else []
        for row in range(start + 1, len(texts)):
            if row in heading_rows or _match_section(texts[row]):
                break
            parts.append(texts[row])
        return "\n\n".join(part for part in parts if part)

    abstract = section_text("abstract")
    keywords_text = section_text("keywords")
    reference_rows = [row for row, key in enumerate(section_of) if key == "references" and row != found.get("references")]
    reference_blob = "\n".join(texts[row] for row in reference_rows)
    body_rows = [
        row for row, key in enumerate(section_of)
        if key not in ("references", "abstract", "keywords") and row not in heading_rows and row > 0
    ]
    caption_pattern = re.compile(r"^\s*(fig(?:ure)?\.?)\s*(\d+)\s*[.:]", re.IGNORECASE)
    table_pattern = re.compile(r"^\s*table\s+([IVXLC]+|\d+)\b", re.IGNORECASE)
    caption_rows = {row for row in body_rows if caption_pattern.match(texts[row]) or table_pattern.match(texts[row])}
    body_text = "\n\n".join(texts[row] for row in body_rows if row not in caption_rows)

    checks: list[dict[str, Any]] = []

    # 1. Title
    title = texts[0] if texts else ""
    if not title or _match_section(title):
        checks.append(_check("title", "Title", "fail", "No title found at the top of the paper."))
    elif _words(title) > 20:
        checks.append(_check("title", "Title", "warn", f"The title is {_words(title)} words long; keep it concise (about 10-15 words)."))
    elif title.endswith("."):
        checks.append(_check("title", "Title", "warn", "Titles should not end with a period."))
    else:
        checks.append(_check("title", "Title", "pass", f"Title found: “{title[:90]}”."))

    # 2. Required and recommended sections
    missing = [_LABELS[key] for key in _REQUIRED if key not in found]
    checks.append(_check(
        "required_sections", "Required sections",
        "fail" if missing else "pass",
        f"Missing: {', '.join(missing)}." if missing else "Abstract, keywords, introduction, conclusion and references are all present.",
    ))
    missing_recommended = [_LABELS[key] for key in _RECOMMENDED if key not in found]
    if missing_recommended:
        checks.append(_check("recommended_sections", "Recommended sections", "warn", f"Consider adding: {', '.join(missing_recommended)}."))
    else:
        checks.append(_check("recommended_sections", "Recommended sections", "pass", "Related work, methodology and results sections are present."))

    # 3. Section order
    order = [key for key in ("abstract", "introduction", "conclusion", "references") if key in found]
    if order != sorted(order, key=lambda key: found[key]):
        checks.append(_check("section_order", "Section order", "warn", "Expected order: Abstract, Introduction, ..., Conclusion, References."))
    elif len(order) >= 3:
        checks.append(_check("section_order", "Section order", "pass", "Main sections appear in the expected order."))

    # 4. Heading numbering
    if is_ieee:
        arabic = [texts[row] for row in sorted(heading_rows) if _ARABIC_HEADING.match(texts[row])]
        if arabic:
            checks.append(_check("heading_numbering", "Heading numbering", "warn", "IEEE numbers main headings with Roman numerals (I. INTRODUCTION), and subheadings with letters (A., B.).", arabic[:6]))
        else:
            checks.append(_check("heading_numbering", "Heading numbering", "pass", "No Arabic-numbered main headings found."))

    # 5. Abstract
    low, high = spec.get("abstract_words", [150, 250])
    abstract_words = _words(abstract)
    if not abstract:
        checks.append(_check("abstract_length", "Abstract length", "fail", "No abstract text found."))
    elif low <= abstract_words <= high:
        checks.append(_check("abstract_length", "Abstract length", "pass", f"{abstract_words} words (recommended {low}-{high})."))
    else:
        checks.append(_check("abstract_length", "Abstract length", "warn", f"{abstract_words} words; {spec['label']} recommends {low}-{high}."))
    if abstract and numbered and _expand_citations(abstract):
        checks.append(_check("abstract_citations", "Citations in abstract", "warn", "Avoid citations, figures and equations in the abstract."))

    # 6. Keywords
    keyword_list = [part.strip() for part in re.split(r"[,;]", keywords_text) if part.strip()]
    k_low, k_high = spec.get("keyword_count", [3, 10])
    if not keyword_list:
        checks.append(_check("keywords", "Index terms / keywords", "fail", "No keywords found."))
    elif k_low <= len(keyword_list) <= k_high:
        alphabetical = [kw.lower() for kw in keyword_list] == sorted(kw.lower() for kw in keyword_list)
        if is_ieee and not alphabetical:
            checks.append(_check("keywords", "Index terms / keywords", "warn", f"{len(keyword_list)} terms; IEEE lists index terms in alphabetical order."))
        else:
            checks.append(_check("keywords", "Index terms / keywords", "pass", f"{len(keyword_list)} terms."))
    else:
        checks.append(_check("keywords", "Index terms / keywords", "warn", f"{len(keyword_list)} terms; aim for {k_low}-{k_high}."))

    # 7. References and citations
    reference_entries: list[tuple[int | None, str]] = []
    raw_entries = re.split(r"(?=\[\d+\])", reference_blob) if numbered else [texts[row] for row in reference_rows]
    for chunk in raw_entries:
        chunk = chunk.strip()
        if not chunk:
            continue
        match = re.match(r"^\[(\d+)\]", chunk)
        reference_entries.append((int(match.group(1)) if match else None, chunk))
    citation_sequence = _expand_citations(body_text) if numbered else []
    stats_citations = len(citation_sequence) if numbered else len(re.findall(r"\([A-Z][A-Za-z-]+(?: et al\.| (?:&|and) [A-Z][A-Za-z-]+)?,? \d{4}[a-z]?\)", body_text))

    if not reference_entries:
        checks.append(_check("references", "Reference list", "fail", "No reference entries found after the References heading."))
    elif numbered:
        numbers = [number for number, _ in reference_entries if number is not None]
        unnumbered = [entry[:80] for number, entry in reference_entries if number is None]
        expected = list(range(1, len(numbers) + 1))
        if unnumbered:
            checks.append(_check("references", "Reference list", "warn", f"{len(unnumbered)} entries are not numbered like [1].", unnumbered[:5]))
        elif numbers != expected:
            checks.append(_check("references", "Reference list", "warn", "Reference numbers should run 1, 2, 3, ... without gaps or repeats."))
        else:
            checks.append(_check("references", "Reference list", "pass", f"{len(numbers)} numbered references."))

        reference_numbers = set(numbers)
        cited = set(citation_sequence)
        dangling = sorted(cited - reference_numbers)
        uncited = sorted(reference_numbers - cited)
        if dangling:
            checks.append(_check("citations_resolve", "Citations match references", "fail", f"Cited but not in the reference list: {', '.join(f'[{n}]' for n in dangling[:15])}."))
        elif not cited:
            checks.append(_check("citations_resolve", "Citations match references", "warn", "No numbered citations like [1] were found in the text."))
        else:
            checks.append(_check("citations_resolve", "Citations match references", "pass", "Every citation has a matching reference."))
        if uncited:
            checks.append(_check("uncited_references", "Uncited references", "warn", f"Listed but never cited: {', '.join(f'[{n}]' for n in uncited[:15])}."))
        elif reference_numbers:
            checks.append(_check("uncited_references", "Uncited references", "pass", "Every reference is cited in the text."))

        first_seen: list[int] = []
        for number in citation_sequence:
            if number not in first_seen:
                first_seen.append(number)
        out_of_order = [n for i, n in enumerate(first_seen) if n != i + 1]
        if first_seen:
            if out_of_order:
                checks.append(_check("citation_order", "Citation order", "warn", f"IEEE numbers references in order of first citation. First out-of-order citation: [{out_of_order[0]}].", [f"Order of first appearance: {', '.join(map(str, first_seen[:20]))}"]))
            else:
                checks.append(_check("citation_order", "Citation order", "pass", "References are numbered in order of first citation."))

        if is_ieee:
            no_quotes = [entry[:90] for _, entry in reference_entries if not re.search(r"[“\"].+[”\"]", entry)]
            no_year = [entry[:90] for _, entry in reference_entries if not re.search(r"\b(19|20)\d{2}\b", entry)]
            problems = [f"Title not in quotation marks: {entry}" for entry in no_quotes[:4]] + [f"No year: {entry}" for entry in no_year[:4]]
            if problems:
                checks.append(_check("reference_style", "IEEE reference style", "warn", "Some entries don't follow: A. Author, “Title,” Venue, vol., no., pp., year.", problems))
            else:
                checks.append(_check("reference_style", "IEEE reference style", "pass", "Entries have quoted titles and years."))
    else:
        checks.append(_check("references", "Reference list", "pass", f"{len(reference_entries)} reference entries."))

    # 8. Figures and tables
    figure_captions = [(caption_pattern.match(texts[row]).group(1), int(caption_pattern.match(texts[row]).group(2))) for row in sorted(caption_rows) if caption_pattern.match(texts[row])]
    figure_numbers = [number for _, number in figure_captions]
    figure_mentions = {int(n) for n in re.findall(r"\bFig(?:ure)?s?\.?\s*(\d+)", body_text, re.IGNORECASE)}
    if figure_captions:
        problems = []
        if figure_numbers != list(range(1, len(figure_numbers) + 1)):
            problems.append(f"Figure numbers run {figure_numbers}; expected 1..{len(figure_numbers)}.")
        unreferenced = [n for n in figure_numbers if n not in figure_mentions]
        if unreferenced:
            problems.append(f"Not referred to in the text: {', '.join(f'Fig. {n}' for n in unreferenced)}.")
        if is_ieee and any(prefix.lower().startswith("figure") for prefix, _ in figure_captions):
            problems.append("IEEE captions use the abbreviation “Fig. 1.”, not “Figure 1”.")
        checks.append(_check("figures", "Figures", "warn" if problems else "pass", f"{len(figure_captions)} figure captions." if not problems else "Figure captions need attention.", problems))
    table_captions = [table_pattern.match(texts[row]).group(1) for row in sorted(caption_rows) if table_pattern.match(texts[row])]
    if table_captions and is_ieee:
        arabic_tables = [label for label in table_captions if label.isdigit()]
        if arabic_tables:
            checks.append(_check("tables", "Tables", "warn", "IEEE numbers tables with Roman numerals in capitals (TABLE I, TABLE II).", [f"TABLE {label}" for label in arabic_tables[:6]]))
        else:
            checks.append(_check("tables", "Tables", "pass", f"{len(table_captions)} table captions."))

    # 9. Placeholders left in the text
    full_text = "\n".join(texts)
    leftovers = []
    for pattern, label in _PLACEHOLDER_PATTERNS:
        count = len(re.findall(pattern, full_text, re.IGNORECASE))
        if count:
            leftovers.append(f"{label} ×{count}")
    checks.append(_check("placeholders", "Leftover placeholders", "fail" if leftovers else "pass", "Remove or fill these before submitting." if leftovers else "No placeholders or TODO markers found.", leftovers))

    # 10. Acronyms defined on first use
    undefined = []
    seen_acronyms: set[str] = set()
    for match in re.finditer(r"\b([A-Z]{2,6})s?\b", body_text):
        acronym = match.group(1)
        if acronym in seen_acronyms or acronym in _KNOWN_ACRONYMS or re.fullmatch(ROMAN, acronym):
            continue
        seen_acronyms.add(acronym)
        before = body_text[max(0, match.start() - 1):match.start()]
        if before != "(" and f"({acronym})" not in body_text:
            undefined.append(acronym)
    if undefined:
        checks.append(_check("acronyms", "Acronyms", "warn", "Define each acronym the first time it is used, e.g. “convolutional neural network (CNN)”.", undefined[:12]))
    elif seen_acronyms:
        checks.append(_check("acronyms", "Acronyms", "pass", f"{len(seen_acronyms)} acronyms, all defined."))

    # 11. Length
    content_words = _words(abstract) + _words(body_text)
    visuals = len(figure_captions) + len(table_captions)
    estimated_pages = round(content_words / spec["words_per_page"] + 0.25 * visuals + 0.03 * len(reference_entries), 1)
    limit = max_pages or spec.get("typical_page_limit", 6)
    if estimated_pages > limit:
        checks.append(_check("length", "Length", "warn", f"About {estimated_pages} pages; the limit you set is {limit}."))
    else:
        checks.append(_check("length", "Length", "pass", f"About {estimated_pages} pages (limit {limit})."))

    # 12. AI-use disclosure (advice only)
    acknowledgment = section_text("acknowledgment")
    if acknowledgment and _AI_DISCLOSURE.search(acknowledgment):
        checks.append(_check("ai_disclosure", "AI-use disclosure", "info", "An AI-use disclosure was found in the Acknowledgment section."))
    else:
        checks.append(_check(
            "ai_disclosure", "AI-use disclosure", "info",
            "If AI tools helped write, edit or code any part of this work, IEEE requires saying so in the Acknowledgment "
            "section (name the tool and which sections it was used in). Check your college's policy too.",
        ))

    scored = [check for check in checks if check["status"] != "info"]
    summary = {status: sum(1 for check in checks if check["status"] == status) for status in ("pass", "warn", "fail", "info")}
    score = round(100 * (summary["pass"] + 0.5 * summary["warn"]) / len(scored)) if scored else 0
    return {
        "publisher_format": publisher_format if publisher_format in FORMAT_SPECS else "ieee",
        "format_label": spec["label"],
        "score": score,
        "summary": summary,
        "checks": checks,
        "stats": {
            "word_count": content_words,
            "abstract_words": abstract_words,
            "keyword_count": len(keyword_list),
            "reference_count": len(reference_entries),
            "citation_count": stats_citations,
            "figure_count": len(figure_captions),
            "table_count": len(table_captions),
            "estimated_pages": estimated_pages,
            "page_limit": limit,
        },
    }
