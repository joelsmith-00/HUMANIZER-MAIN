"""Paper Integrity Report: one PDF that combines

- AI-likelihood per paragraph (estimates, from the existing scorer)
- similarity to the sources the user uploaded (similarity.py)
- the publisher format checklist (format_checker.py)
- writing feedback: missing citations, readability, consistency, abstract (writing_checks.py)
- optional reference verification (citations.py)
- a highlighted copy of the paper: AI-like paragraphs in yellow, uncredited matches in red,
  credited (quoted/cited) matches in blue

The report explains where the problems are. It never rewrites the paper.
"""

from __future__ import annotations

import io
import os
import re
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from format_checker import _HEADING_NUMBER, _match_section

AI_THRESHOLD = 60
MIXED_THRESHOLD = 40
INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#5f6b7a")
LINE = colors.HexColor("#d9dee5")
ACCENT = colors.HexColor("#2f6f4f")
AI_FILL = colors.HexColor("#fff3bf")
MATCH_FILL = "#ffc9c9"
CREDITED_FILL = "#d0ebff"
STATUS_COLORS = {"pass": "#2b8a3e", "warn": "#e67700", "fail": "#c92a2a", "info": "#1971c2"}
STATUS_LABELS = {"pass": "Pass", "warn": "Check", "fail": "Fix", "info": "Note"}

_FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
_FONTS_READY = False


def _register_fonts() -> tuple[str, str]:
    """Use the bundled Arimo (Arial-compatible) font for Unicode text; fall back to Helvetica."""
    global _FONTS_READY
    if not _FONTS_READY:
        try:
            pdfmetrics.registerFont(TTFont("Arimo", os.path.join(_FONT_DIR, "Arimo.ttf")))
            pdfmetrics.registerFont(TTFont("Tinos-Bold", os.path.join(_FONT_DIR, "Tinos-Bold.ttf")))
            _FONTS_READY = True
        except Exception:
            _FONTS_READY = None  # type: ignore[assignment]
    return ("Arimo", "Helvetica-Bold") if _FONTS_READY else ("Helvetica", "Helvetica-Bold")


def assign_sections(paragraphs: list[dict[str, Any]]) -> list[str]:
    """Name of the section each paragraph belongs to, based on headings in the paper."""
    current = "Front matter"
    names = []
    for position, paragraph in enumerate(paragraphs):
        text = str(paragraph.get("text", "")).strip()
        key = _match_section(text)
        is_heading = bool(paragraph.get("is_heading")) or (
            len(text.split()) <= 8 and _HEADING_NUMBER.match(text) is not None and not text.endswith(".")
        )
        if position == 0 and not key and not text.endswith((".", "?", "!")):
            current = "Title"
        elif key in {"abstract", "keywords"}:
            current = "Abstract" if key == "abstract" else "Keywords"
        elif key == "references":
            current = "References"
        elif key or is_heading:
            current = _HEADING_NUMBER.sub("", text).strip().rstrip(":") or text
        names.append(current)
    return names


def is_heading(paragraph: dict[str, Any]) -> bool:
    """Headings and other very short lines are not prose, so they get no AI-likelihood."""
    text = str(paragraph.get("text", "")).strip()
    words = len(text.split())
    if words <= 3:
        return True
    if words > 10 or text.endswith((".", "?", "!")):
        return False
    return bool(paragraph.get("is_heading")) or _HEADING_NUMBER.match(text) is not None or _match_section(text) is not None


_UNSCORED_SECTIONS = {"title", "keywords", "references", "bibliography", "reference"}


def ai_summary(scored: list[dict[str, Any]], sections: list[str]) -> dict[str, Any]:
    def words(text: str) -> int:
        return len(re.findall(r"\b[\w'-]+\b", text))

    # The title, keyword list and reference list are not prose, so they are left out of the AI summary.
    pairs = [(p, s) for p, s in zip(scored, sections) if s.lower() not in _UNSCORED_SECTIONS and not is_heading(p)]
    scored = [p for p, _ in pairs]
    sections = [s for _, s in pairs]

    total = sum(words(str(p.get("text", ""))) for p in scored) or 1
    ai_words = sum(words(str(p.get("text", ""))) for p in scored if int(p.get("ai_likelihood", 0)) >= AI_THRESHOLD)
    mixed_words = sum(words(str(p.get("text", ""))) for p in scored if MIXED_THRESHOLD <= int(p.get("ai_likelihood", 0)) < AI_THRESHOLD)
    by_section: dict[str, dict[str, float]] = {}
    for paragraph, section in zip(scored, sections):
        count = words(str(paragraph.get("text", "")))
        entry = by_section.setdefault(section, {"words": 0, "weighted": 0.0, "ai_words": 0, "paragraphs": 0})
        entry["words"] += count
        entry["weighted"] += count * int(paragraph.get("ai_likelihood", 0))
        entry["paragraphs"] += 1
        if int(paragraph.get("ai_likelihood", 0)) >= AI_THRESHOLD:
            entry["ai_words"] += count
    sections_out = [
        {
            "section": name,
            "paragraphs": int(entry["paragraphs"]),
            "average_likelihood": round(entry["weighted"] / entry["words"]) if entry["words"] else 0,
            "ai_like_percent": round(100 * entry["ai_words"] / entry["words"]) if entry["words"] else 0,
        }
        for name, entry in by_section.items()
    ]
    flagged = [
        {
            "index": p.get("index"),
            "section": section,
            "ai_likelihood": int(p.get("ai_likelihood", 0)),
            "reason": p.get("reason", ""),
            "excerpt": str(p.get("text", ""))[:260],
        }
        for p, section in zip(scored, sections)
        if int(p.get("ai_likelihood", 0)) >= AI_THRESHOLD
    ]
    return {
        "ai_like_percent": round(100 * ai_words / total, 1),
        "mixed_percent": round(100 * mixed_words / total, 1),
        "sections": sections_out,
        "flagged_paragraphs": sorted(flagged, key=lambda item: -item["ai_likelihood"]),
        "note": "AI-likelihood scores are approximate style-based estimates, not proof of how a text was written.",
    }


def next_steps(report: dict[str, Any]) -> list[str]:
    steps = []
    flagged = len(report["ai"]["flagged_paragraphs"])
    if flagged:
        steps.append(
            "Review the paragraph highlighted in yellow and make sure it is in your own words and voice."
            if flagged == 1 else f"Review the {flagged} paragraphs highlighted in yellow and make sure they are in your own words and voice."
        )
    uncredited = [m for m in report["similarity"]["matches"] if not m["credited"]] if report.get("similarity") else []
    if uncredited:
        steps.append(f"{len(uncredited)} sentence{'s' if len(uncredited) != 1 else ''} closely match your sources without a citation (red). Quote and cite them, or rewrite them in your own words and cite the source.")
    fails = [c for c in report["format"]["checks"] if c["status"] == "fail"]
    warns = [c for c in report["format"]["checks"] if c["status"] == "warn"]
    if fails or warns:
        parts = []
        if fails:
            parts.append(f"fix {len(fails)} format problem{'s' if len(fails) != 1 else ''}")
        if warns:
            parts.append(f"check {len(warns)} warning{'s' if len(warns) != 1 else ''}")
        steps.append(" and ".join(parts).capitalize() + " in the format checklist.")
    missing = report["writing"]["missing_citations"]
    if missing:
        steps.append(
            "Add a citation to the sentence that states a fact or refers to earlier work."
            if len(missing) == 1 else f"Add citations to {len(missing)} sentences that state facts or refer to earlier work."
        )
    refs = report.get("references")
    if refs:
        unverified = [r for r in refs if r["status"] in {"not_found", "error"}]
        if unverified:
            steps.append(
                "1 reference could not be found on Crossref. Check that it is real and correctly written."
                if len(unverified) == 1 else f"{len(unverified)} references could not be found on Crossref. Check that they are real and correctly written."
            )
    disclosure = next((c for c in report["format"]["checks"] if c["id"] == "ai_disclosure"), None)
    if disclosure and "found" not in disclosure["message"]:
        steps.append("If AI tools helped with any part of the work, say which and how in the Acknowledgment.")
    if not steps:
        steps.append("No major problems found. Compare the paper with your conference's official template before submitting.")
    return steps


# ------------------------------------------------------------------------------- PDF

def _styles() -> dict[str, ParagraphStyle]:
    body_font, bold_font = _register_fonts()
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName=bold_font, fontSize=20, textColor=INK, spaceAfter=2, alignment=0),
        "subtitle": ParagraphStyle("subtitle", fontName=body_font, fontSize=9, textColor=MUTED, leading=12),
        "h2": ParagraphStyle("h2", fontName=bold_font, fontSize=13, textColor=ACCENT, spaceBefore=12, spaceAfter=6),
        "h3": ParagraphStyle("h3", fontName=bold_font, fontSize=10, textColor=INK, spaceBefore=8, spaceAfter=3),
        "body": ParagraphStyle("body", fontName=body_font, fontSize=9, leading=12.5, textColor=INK),
        "small": ParagraphStyle("small", fontName=body_font, fontSize=7.5, leading=10, textColor=MUTED),
        "cell": ParagraphStyle("cell", fontName=body_font, fontSize=8, leading=10.5, textColor=INK),
        "cell_bold": ParagraphStyle("cell_bold", fontName=bold_font, fontSize=8, leading=10.5, textColor=INK),
        "big": ParagraphStyle("big", fontName=bold_font, fontSize=22, leading=26, alignment=TA_CENTER),
        "card_label": ParagraphStyle("card_label", fontName=body_font, fontSize=8, leading=10, textColor=MUTED, alignment=TA_CENTER),
        "paper": ParagraphStyle("paper", fontName=body_font, fontSize=9, leading=13, textColor=INK),
        "paper_heading": ParagraphStyle("paper_heading", fontName=bold_font, fontSize=9.5, leading=13, textColor=INK, spaceBefore=6),
        "bullet": ParagraphStyle("bullet", fontName=body_font, fontSize=9, leading=12.5, textColor=INK, leftIndent=10, bulletIndent=0),
    }


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def _table(rows: list[list[Any]], widths: list[float], header: bool = True) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f5")))
    table.setStyle(TableStyle(commands))
    return table


def _score_color(value: float, reverse: bool = False) -> str:
    good, mid, bad = "#2b8a3e", "#e67700", "#c92a2a"
    if reverse:  # higher is better
        return good if value >= 85 else mid if value >= 60 else bad
    return good if value < 15 else mid if value < 35 else bad


def _highlighted_paragraph(paragraph: dict[str, Any], similarity_paragraph: dict[str, Any] | None, styles) -> str:
    if not similarity_paragraph:
        return escape(str(paragraph.get("text", "")))
    parts = []
    for sentence in similarity_paragraph["sentences"]:
        text = escape(sentence["text"])
        match = sentence.get("match")
        if match:
            fill = CREDITED_FILL if match["credited"] else MATCH_FILL
            text = f'<span backColor="{fill}">{text}</span>'
        parts.append(text)
    return " ".join(parts)


def build_report_pdf(report: dict[str, Any]) -> bytes:
    styles = _styles()
    output = io.BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
                            title="Paper Integrity Report", author="Humanizer Pro")
    width = A4[0] - 32 * mm
    story: list[Any] = []

    generated = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    story.append(_p("Paper Integrity Report", styles["title"]))
    story.append(_p(f"{report.get('filename', 'document')}  ·  {report['format']['format_label']} format  ·  generated {generated}", styles["subtitle"]))
    story.append(Spacer(1, 8))

    ai_pct = report["ai"]["ai_like_percent"]
    sim = report.get("similarity")
    refs = report.get("references")
    cards = [
        (f"{ai_pct}%", "of words in AI-like paragraphs", _score_color(ai_pct)),
        (f"{sim['similarity_percent']}%" if sim else "–", "similarity to your sources" if sim else "no sources uploaded", _score_color(sim["similarity_percent"]) if sim else "#868e96"),
        (f"{report['format']['score']}", f"{report['format']['format_label']} format score / 100", _score_color(report["format"]["score"], reverse=True)),
        (f"{sum(1 for r in refs if r['status'] == 'verified')}/{len(refs)}" if refs else "–", "references verified" if refs else "references not checked", "#1971c2" if refs else "#868e96"),
    ]
    card_cells = [[Paragraph(f'<font color="{color}">{escape(value)}</font>', styles["big"]), _p(label, styles["card_label"])] for value, label, color in cards]
    card_table = Table([[Table([[c[0]], [c[1]]], colWidths=[width / 4 - 8]) for c in card_cells]], colWidths=[width / 4] * 4)
    card_table.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.6, LINE),
                                    ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fafbfc"))]))
    story.append(card_table)
    story.append(Spacer(1, 6))
    story.append(_p(report["ai"]["note"] + " " + (sim["note"] if sim else ""), styles["small"]))

    story.append(_p("What to fix", styles["h2"]))
    for step in report["next_steps"]:
        story.append(Paragraph(escape(step), styles["bullet"], bulletText="•"))

    # AI-like writing
    story.append(_p("AI-like writing by section", styles["h2"]))
    rows = [[_p("Section", styles["cell_bold"]), _p("Paragraphs", styles["cell_bold"]), _p("Average AI-likelihood", styles["cell_bold"]), _p("Words in AI-like paragraphs", styles["cell_bold"])]]
    for section in report["ai"]["sections"]:
        rows.append([_p(section["section"], styles["cell"]), _p(section["paragraphs"], styles["cell"]),
                     Paragraph(f'<font color="{_score_color(section["average_likelihood"] - 20)}">{section["average_likelihood"]}</font>', styles["cell"]),
                     _p(f"{section['ai_like_percent']}%", styles["cell"])])
    story.append(_table(rows, [width * 0.46, width * 0.14, width * 0.2, width * 0.2]))
    flagged = report["ai"]["flagged_paragraphs"][:20]
    if flagged:
        story.append(_p("Paragraphs that read as AI-like (score 60 or more)", styles["h3"]))
        rows = [[_p("#", styles["cell_bold"]), _p("Section", styles["cell_bold"]), _p("Score", styles["cell_bold"]), _p("Excerpt and reason", styles["cell_bold"])]]
        for item in flagged:
            rows.append([_p(item["index"], styles["cell"]), _p(item["section"], styles["cell"]), _p(item["ai_likelihood"], styles["cell"]),
                         Paragraph(f"{escape(item['excerpt'])}…<br/><font color='#5f6b7a'><i>{escape(item['reason'])}</i></font>", styles["cell"])])
        story.append(_table(rows, [width * 0.06, width * 0.2, width * 0.08, width * 0.66]))

    # Similarity
    story.append(_p("Similarity to your sources", styles["h2"]))
    if not sim:
        story.append(_p("No source documents were uploaded, so similarity was not checked. Upload the papers you used to compare against them.", styles["body"]))
    else:
        story.append(_p(f"{sim['similarity_percent']}% of words match the uploaded sources without credit; {sim['credited_percent']}% match but are quoted or cited.", styles["body"]))
        rows = [[_p("Source", styles["cell_bold"]), _p("Uncredited match", styles["cell_bold"])]]
        for source in sim["sources"]:
            rows.append([_p(source["name"], styles["cell"]), _p(f"{source['percent']}%", styles["cell"])])
        story.append(Spacer(1, 4))
        story.append(_table(rows, [width * 0.75, width * 0.25]))
        if sim["matches"]:
            story.append(_p("Matching sentences", styles["h3"]))
            rows = [[_p("Your text", styles["cell_bold"]), _p("Source text", styles["cell_bold"]), _p("Match", styles["cell_bold"])]]
            for match in sim["matches"][:30]:
                credit = f"credited ({match['credit_reason']})" if match["credited"] else "not credited"
                rows.append([_p(match["text"], styles["cell"]),
                             Paragraph(f"{escape(match['source_text'])}<br/><font color='#5f6b7a'>{escape(match['source_name'])}</font>", styles["cell"]),
                             Paragraph(f"<b>{match['score']}%</b> {match['type']}<br/><font color='{'#1971c2' if match['credited'] else '#c92a2a'}'>{credit}</font>", styles["cell"])])
            story.append(_table(rows, [width * 0.42, width * 0.42, width * 0.16]))

    # Format checklist
    story.append(_p(f"{report['format']['format_label']} format checklist", styles["h2"]))
    rows = [[_p("Check", styles["cell_bold"]), _p("Result", styles["cell_bold"]), _p("Details", styles["cell_bold"])]]
    order = {"fail": 0, "warn": 1, "info": 2, "pass": 3}
    for check in sorted(report["format"]["checks"], key=lambda c: order[c["status"]]):
        rows.append([_p(check["label"], styles["cell"]),
                     Paragraph(f'<font color="{STATUS_COLORS[check["status"]]}"><b>{STATUS_LABELS[check["status"]]}</b></font>', styles["cell"]),
                     Paragraph(escape(check["message"]) + ("<br/>" + "<br/>".join(f"– {escape(d)}" for d in check["details"][:6]) if check["details"] else ""), styles["cell"])])
    story.append(_table(rows, [width * 0.24, width * 0.1, width * 0.66]))

    # Writing feedback
    writing = report["writing"]
    story.append(_p("Writing feedback", styles["h2"]))
    r = writing["readability"]
    story.append(_p(
        f"Reading ease {r['flesch_reading_ease']} (grade {r['grade_level']}) · average sentence {r['average_sentence_words']} words · "
        f"{r['long_sentence_count']} sentences over 30 words · passive voice in {r['passive_percent']}% of sentences. {r['guidance']}",
        styles["body"]))
    if writing["abstract"]["issues"]:
        story.append(_p("Abstract", styles["h3"]))
        for issue in writing["abstract"]["issues"]:
            story.append(Paragraph(escape(issue), styles["bullet"], bulletText="•"))
    if writing["missing_citations"]:
        story.append(_p("Sentences that may need a citation", styles["h3"]))
        for item in writing["missing_citations"][:15]:
            story.append(Paragraph(f"{escape(item['sentence'])} <font color='#5f6b7a'>({escape(item['reason'])})</font>", styles["bullet"], bulletText="•"))
    if writing["consistency"]:
        story.append(_p("Inconsistent terms", styles["h3"]))
        for item in writing["consistency"][:10]:
            forms = ", ".join(f"“{k}” ×{v}" for k, v in item["forms"].items())
            story.append(Paragraph(f"{escape(item['issue'])}: {escape(forms)}. {escape(item['advice'])}", styles["bullet"], bulletText="•"))
    if r["wordy_phrases"]:
        story.append(_p("Wordy phrases", styles["h3"]))
        story.append(_p(", ".join(f"“{w['phrase']}” → {w['suggestion']} (×{w['count']})" for w in r["wordy_phrases"][:12]), styles["body"]))

    # References
    if refs:
        story.append(_p("Reference verification (Crossref)", styles["h2"]))
        rows = [[_p("Reference", styles["cell_bold"]), _p("Status", styles["cell_bold"]), _p("Closest published work", styles["cell_bold"])]]
        status_text = {"verified": ("#2b8a3e", "Found"), "likely": ("#e67700", "Probably"), "not_found": ("#c92a2a", "Not found"), "error": ("#868e96", "Not checked")}
        for item in refs:
            color, label = status_text[item["status"]]
            match = item.get("match") or {}
            closest = f"{match.get('title', '')} ({match.get('year', '')}) {('doi: ' + match['doi']) if match.get('doi') else ''}" if match else ""
            rows.append([_p(item["reference"][:300], styles["cell"]), Paragraph(f'<font color="{color}"><b>{label}</b></font><br/>{item["confidence"]}%', styles["cell"]), _p(closest, styles["cell"])])
        story.append(_table(rows, [width * 0.5, width * 0.12, width * 0.38]))

    # Highlighted copy
    story.append(PageBreak())
    story.append(_p("Highlighted copy of your paper", styles["h2"]))
    legend = Table([[
        Paragraph('<span backColor="#fff3bf">&nbsp;AI-like paragraph (score ≥ 60)&nbsp;</span>', styles["small"]),
        Paragraph(f'<span backColor="{MATCH_FILL}">&nbsp;matches a source, not credited&nbsp;</span>', styles["small"]),
        Paragraph(f'<span backColor="{CREDITED_FILL}">&nbsp;matches a source, quoted or cited&nbsp;</span>', styles["small"]),
    ]], colWidths=[width / 3] * 3)
    story.append(legend)
    story.append(Spacer(1, 6))
    similarity_by_index = {p["index"]: p for p in sim["paragraphs"]} if sim else {}
    for paragraph, section, previous in zip(report["paragraphs"], report["sections"], [None] + report["sections"][:-1]):
        likelihood = int(paragraph.get("ai_likelihood", 0))
        text = str(paragraph.get("text", ""))
        heading_line = section != previous and text.strip().rstrip(":").endswith(section) and len(text.split()) <= 8
        if heading_line:
            story.append(_p(text, styles["paper_heading"]))
            continue
        if is_heading(paragraph):
            paragraph = {**paragraph, "ai_likelihood": 0}  # short lines are never highlighted as AI-like
        markup = _highlighted_paragraph(paragraph, similarity_by_index.get(paragraph.get("index")), styles)
        label = f'<font color="#5f6b7a" size="7">[{paragraph.get("index")} · AI {likelihood}]</font> '
        cell = Paragraph(label + markup, styles["paper"])
        box = Table([[cell]], colWidths=[width])
        box_style = [("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if likelihood >= AI_THRESHOLD:
            box_style += [("BACKGROUND", (0, 0), (-1, -1), AI_FILL), ("LINEBEFORE", (0, 0), (0, -1), 2, colors.HexColor("#f59f00"))]
        box.setStyle(TableStyle(box_style))
        story.append(KeepTogether([box, Spacer(1, 3)]))

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(_register_fonts()[0], 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 9 * mm, "Humanizer Pro · AI scores are estimates; similarity covers only the sources you uploaded.")
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
