"""Export a generated paper as an IEEEtran LaTeX project (paper.tex + figures) in a zip.

The output compiles with the standard IEEEtran class that Overleaf and TeX Live ship
(\\documentclass[conference]{IEEEtran}). Only IEEE gets IEEEtran; ACM and Springer drafts
use a plain two/one-column article so they still compile, with a comment pointing to the
official class (acmart / llncs) to switch to.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any

from paper_builder import ACKNOWLEDGMENT_HEADING, FRONT_MATTER_HEADINGS

_SPECIALS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_SPECIAL_PATTERN = re.compile("|".join(re.escape(char) for char in _SPECIALS))
_UNICODE = {"\u2014": "---", "\u2013": "--", "\u2018": "`", "\u2019": "'", "\u201c": "``", "\u201d": "''", "\u2026": r"\ldots{}", "\u00a0": "~"}
_HEADING_PREFIX = re.compile(r"^\s*(?:[IVXLC]+\.|\d+(?:\.\d+)*\.?)\s+")
_LATEX_MATH_HINT = re.compile(r"\\[A-Za-z]+|[\^_{}]")


def escape(text: str) -> str:
    escaped = _SPECIAL_PATTERN.sub(lambda match: _SPECIALS[match.group(0)], text)
    for char, replacement in _UNICODE.items():
        escaped = escaped.replace(char, replacement)
    return re.sub(r'"([^"\n]*)"', lambda match: "``" + match.group(1) + "''", escaped)


def _cite(text: str) -> str:
    """Turn [1], [2, 3] and [4]-[6] into \\cite{ref1,ref2,...} after escaping."""
    def numbers(chunk: str) -> list[str]:
        result = []
        for part in re.split(r"\s*,\s*", chunk):
            bounds = re.split(r"\s*[-\u2013]+\s*", part)
            if len(bounds) == 2 and bounds[0].isdigit() and bounds[1].isdigit() and int(bounds[0]) < int(bounds[1]) <= int(bounds[0]) + 30:
                result.extend(str(n) for n in range(int(bounds[0]), int(bounds[1]) + 1))
            elif part.isdigit():
                result.append(part)
        return result

    def replace(match: re.Match) -> str:
        keys = numbers(match.group(1))
        return r"\cite{" + ",".join(f"ref{n}" for n in keys) + "}" if keys else match.group(0)

    text = re.sub(r"\[(\d+)\]\s*[-\u2013]+\s*\[(\d+)\]", lambda m: f"[{m.group(1)}-{m.group(2)}]", text)
    return re.sub(r"\[(\d+(?:\s*(?:,|[-\u2013]+)\s*\d+)*)\]", replace, text)


def _equation_body(text: str) -> str:
    # LaTeX math is passed through; plain text is wrapped in \text so it still compiles.
    if _LATEX_MATH_HINT.search(text) or re.fullmatch(r"[\w\s=+\-*/().,<>|]+", text):
        return text
    return r"\text{" + escape(text) + "}"


def _paragraphs(content: str) -> list[str]:
    return [block.strip() for block in content.split("\n\n") if block.strip()]


def _reference_items(content: str) -> list[str]:
    items = []
    for block in _paragraphs(content):
        items.append(re.sub(r"^\s*\[\d+\]\s*", "", block))
    return items


def _author_blocks(authors: list[dict[str, str]], author_lines: list[str] | None) -> str:
    if authors:
        blocks = []
        for author in authors:
            location = ", ".join(part.strip() for part in (author.get("city", ""), author.get("country", "")) if part and part.strip())
            details = [author.get("department", ""), author.get("university", ""), location]
            lines = [r"\IEEEauthorblockN{" + escape(author.get("name", "").strip()) + "}"]
            affiliation = r" \\ ".join(r"\textit{" + escape(d.strip()) + "}" for d in details if d and d.strip())
            email = author.get("email", "").strip()
            if email:
                affiliation = (affiliation + r" \\ " if affiliation else "") + escape(email)
            if affiliation:
                lines.append(r"\IEEEauthorblockA{" + affiliation + "}")
            blocks.append("\n".join(lines))
        return "\n\\and\n".join(blocks)
    if author_lines:
        return r"\IEEEauthorblockN{" + escape(author_lines[0]) + "}" + (
            "\n" + r"\IEEEauthorblockA{" + r" \\ ".join(escape(line) for line in author_lines[1:]) + "}" if len(author_lines) > 1 else ""
        )
    return r"\IEEEauthorblockN{Author Name}"


def build_latex_project(
    title: str,
    authors: list[dict[str, str]],
    sections: list[dict[str, str]],
    spec: dict[str, Any],
    images: list[dict[str, Any]],
    tables: list[dict[str, Any]] | None = None,
    equations: list[dict[str, str]] | None = None,
    author_lines: list[str] | None = None,
) -> bytes:
    """Return the bytes of a zip with paper.tex, figures/ and a README."""
    is_ieee = spec.get("heading_style") == "roman_numeral_small_caps"
    figure_files: list[tuple[str, bytes]] = []
    image_by_section: dict[str, list[dict[str, Any]]] = {}
    for image in images:
        image_by_section.setdefault(image["section"], []).append(image)
    table_by_section: dict[str, list[dict[str, Any]]] = {}
    for table in tables or []:
        table_by_section.setdefault(table["section"], []).append(table)
    equation_by_section: dict[str, list[dict[str, str]]] = {}
    for equation in equations or []:
        equation_by_section.setdefault(equation["section"], []).append(equation)

    lines: list[str] = []
    if is_ieee:
        lines += [r"\documentclass[conference]{IEEEtran}", r"\IEEEoverridecommandlockouts"]
    else:
        official = "acmart" if spec.get("label") == "ACM" else "llncs"
        lines += [f"% Draft layout. For submission, move this text into the official {official} class.",
                  r"\documentclass[10pt,twocolumn]{article}" if spec.get("layout") == "two_column" else r"\documentclass[10pt]{article}",
                  r"\usepackage[margin=1in]{geometry}", r"\usepackage{authblk}"]
    lines += [
        r"\usepackage{cite}",
        r"\usepackage{amsmath,amssymb,amsfonts}",
        r"\usepackage{graphicx}",
        r"\usepackage{textcomp}",
        r"\usepackage{xcolor}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[utf8]{inputenc}",
        "",
        r"\begin{document}",
        "",
        r"\title{" + escape(title) + "}",
        "",
    ]
    if is_ieee:
        lines += [r"\author{", _author_blocks(authors, author_lines), "}", ""]
    else:
        names = [a.get("name", "") for a in authors] or (author_lines[:1] if author_lines else ["Author Name"])
        lines += [r"\author{" + r" \and ".join(escape(name) for name in names) + "}", ""]
    lines += [r"\maketitle", ""]

    references: list[str] = []
    figure_number = 0
    for section in sections:
        heading = section["heading"]
        content = section.get("content", "")
        if heading == "Abstract":
            lines += [r"\begin{abstract}", _cite(escape(content.strip())), r"\end{abstract}", ""]
            continue
        if heading in FRONT_MATTER_HEADINGS:
            if is_ieee:
                lines += [r"\begin{IEEEkeywords}", escape(content.strip().rstrip(".")), r"\end{IEEEkeywords}", ""]
            else:
                lines += [r"\noindent\textbf{" + escape(heading) + r":} " + escape(content.strip()), ""]
            continue
        if heading == "References":
            references = _reference_items(content)
            continue
        if heading == ACKNOWLEDGMENT_HEADING:
            if content.strip():
                lines += [r"\section*{Acknowledgment}", _cite(escape(content.strip())), ""]
            continue
        lines += [r"\section{" + escape(_HEADING_PREFIX.sub("", heading)) + "}", ""]
        for image in image_by_section.get(heading, []):
            figure_number += 1
            extension = ".png" if (image.get("filename", "").lower().endswith(".png") or image["bytes"][:4] == b"\x89PNG") else ".jpg"
            name = f"figures/fig{figure_number}{extension}"
            figure_files.append((name, image["bytes"]))
            lines += [
                r"\begin{figure}[htbp]",
                r"\centerline{\includegraphics[width=\columnwidth]{" + name + "}}",
                r"\caption{" + escape(image.get("caption", "")) + "}",
                r"\label{fig" + str(figure_number) + "}",
                r"\end{figure}",
                "",
            ]
        for block in _paragraphs(content):
            lines += [_cite(escape(block)), ""]
        for equation in equation_by_section.get(heading, []):
            lines += [r"\begin{equation}", _equation_body(equation["text"]), r"\end{equation}", ""]
        for table in table_by_section.get(heading, []):
            columns = len(table["rows"][0])
            lines += [r"\begin{table}[htbp]", r"\caption{" + escape(table.get("caption", "")) + "}", r"\begin{center}",
                      r"\begin{tabular}{|" + "|".join(["c"] * columns) + "|}", r"\hline"]
            for row_index, row in enumerate(table["rows"]):
                cells = [escape(cell) for cell in row]
                if row_index == 0:
                    cells = [r"\textbf{" + cell + "}" for cell in cells]
                lines.append(" & ".join(cells) + r" \\")
                lines.append(r"\hline")
            lines += [r"\end{tabular}", r"\end{center}", r"\end{table}", ""]

    if references:
        lines += [r"\begin{thebibliography}{00}"]
        for number, entry in enumerate(references, start=1):
            lines.append(r"\bibitem{ref" + str(number) + "} " + escape(entry))
        lines += [r"\end{thebibliography}", ""]
    lines += [r"\end{document}", ""]

    readme = (
        "How to compile\n"
        "==============\n"
        "Overleaf: New Project > Upload Project > choose this zip. Set the main file to paper.tex.\n"
        "Local TeX Live: pdflatex paper.tex (run it twice so citations resolve).\n\n"
        "Check before you submit: the conference's own template, page limit and copyright notice.\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("paper.tex", "\n".join(lines))
        archive.writestr("README.txt", readme)
        for name, data in figure_files:
            archive.writestr(name, data)
    return buffer.getvalue()
