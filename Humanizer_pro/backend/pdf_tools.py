"""PDF page operations: merge, remove, extract, split, add pages, rotate, reorder,
images to PDF, page numbers, watermark and compress. Built on PyMuPDF."""

from __future__ import annotations

import io
import re
import zipfile

import pymupdf

MAX_PDF_PAGES = 2000
MAX_MERGE_FILES = 20
MAX_IMAGES = 60
PAGE_SIZES = {"a4": pymupdf.paper_rect("a4"), "letter": pymupdf.paper_rect("letter")}


class PdfToolError(ValueError):
    """A problem with the user's input, shown to them as is."""


def open_pdf(data: bytes, name: str = "PDF") -> pymupdf.Document:
    if not data:
        raise PdfToolError(f"{name} is empty.")
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfToolError(f"{name} could not be read. Make sure it is a valid PDF.") from exc
    if document.needs_pass:
        document.close()
        raise PdfToolError(f"{name} is password protected. Remove the password and try again.")
    if document.page_count == 0:
        document.close()
        raise PdfToolError(f"{name} has no pages.")
    if document.page_count > MAX_PDF_PAGES:
        document.close()
        raise PdfToolError(f"{name} has more than {MAX_PDF_PAGES} pages.")
    return document


def parse_pages(spec: str, page_count: int) -> list[int]:
    """'1,3-5,8-' -> zero-based page numbers in the order written. Pages are 1-based in the spec."""
    spec = (spec or "").strip()
    if not spec:
        raise PdfToolError("Enter the pages, for example 1, 3-5 or 8-.")
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip().lower().replace("–", "-").replace(" ", "")
        if not part:
            continue
        if part in {"all", "*"}:
            pages.extend(range(page_count))
            continue
        if part == "last":
            pages.append(page_count - 1)
            continue
        match = re.fullmatch(r"(\d+)?-(\d+|last)?", part)
        if match and (match.group(1) or match.group(2)):
            start = int(match.group(1) or 1)
            end = page_count if match.group(2) in (None, "last") else int(match.group(2))
        elif part.isdigit():
            start = end = int(part)
        else:
            raise PdfToolError(f"'{part}' is not a page or range. Use numbers like 2, 4-6 or 8-.")
        if start < 1 or end < 1 or start > page_count or end > page_count:
            raise PdfToolError(f"Page {max(start, end) if max(start, end) > page_count else min(start, end)} does not exist. This PDF has {page_count} pages.")
        step = 1 if end >= start else -1
        pages.extend(range(start - 1, end - 1 + step, step))
    if not pages:
        raise PdfToolError("Enter at least one page.")
    return pages


def _save(document: pymupdf.Document, compress: bool = False) -> bytes:
    data = document.tobytes(garbage=4 if compress else 3, deflate=True, clean=compress)
    document.close()
    return data


def merge(files: list[tuple[str, bytes]]) -> bytes:
    if len(files) < 2:
        raise PdfToolError("Choose at least two PDFs to merge.")
    if len(files) > MAX_MERGE_FILES:
        raise PdfToolError(f"You can merge up to {MAX_MERGE_FILES} PDFs at a time.")
    result = pymupdf.open()
    for name, data in files:
        source = open_pdf(data, name)
        result.insert_pdf(source)
        source.close()
        if result.page_count > MAX_PDF_PAGES:
            result.close()
            raise PdfToolError(f"The merged PDF would have more than {MAX_PDF_PAGES} pages.")
    return _save(result)


def remove_pages(data: bytes, spec: str) -> bytes:
    document = open_pdf(data)
    pages = sorted(set(parse_pages(spec, document.page_count)))
    if len(pages) >= document.page_count:
        document.close()
        raise PdfToolError("You can't remove every page. Leave at least one.")
    document.delete_pages(pages)
    return _save(document)


def extract_pages(data: bytes, spec: str) -> bytes:
    document = open_pdf(data)
    pages = parse_pages(spec, document.page_count)
    document.select(pages)
    return _save(document)


def split(data: bytes, mode: str, value: str, base_name: str = "document") -> bytes:
    """Return a zip of PDFs: one per `every` N pages, or one per comma-separated range."""
    document = open_pdf(data)
    total = document.page_count
    groups: list[list[int]] = []
    if mode == "every":
        try:
            size = int(value or "1")
        except ValueError as exc:
            raise PdfToolError("Enter how many pages each part should have.") from exc
        if size < 1:
            raise PdfToolError("Each part needs at least one page.")
        groups = [list(range(start, min(start + size, total))) for start in range(0, total, size)]
    else:
        for part in (value or "").split(","):
            if part.strip():
                groups.append(parse_pages(part, total))
        if not groups:
            raise PdfToolError("Enter the ranges to split into, for example 1-3, 4-6, 7-.")
    if len(groups) > 200:
        raise PdfToolError("That would make more than 200 files. Use bigger parts.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for index, pages in enumerate(groups, start=1):
            part = pymupdf.open()
            for page in pages:
                part.insert_pdf(document, from_page=page, to_page=page)
            label = f"{pages[0] + 1}-{pages[-1] + 1}" if len(pages) > 1 else f"{pages[0] + 1}"
            archive.writestr(f"{base_name}_part{index:02d}_pages_{label}.pdf", _save(part))
    document.close()
    return buffer.getvalue()


def insert_pages(data: bytes, after: int, other: bytes | None = None, blank_count: int = 0) -> bytes:
    """Insert another PDF's pages, or blank pages, after page `after` (0 = at the start)."""
    document = open_pdf(data)
    if after < 0 or after > document.page_count:
        total = document.page_count
        document.close()
        raise PdfToolError(f"Choose a position from 0 (start) to {total} (end).")
    if other:
        source = open_pdf(other, "The PDF to add")
        document.insert_pdf(source, start_at=after)
        source.close()
    elif blank_count > 0:
        if blank_count > 50:
            document.close()
            raise PdfToolError("Add up to 50 blank pages at a time.")
        reference = document[max(0, min(after, document.page_count) - 1)].rect
        for offset in range(blank_count):
            document.new_page(pno=after + offset, width=reference.width, height=reference.height)
    else:
        document.close()
        raise PdfToolError("Choose a PDF to add, or a number of blank pages.")
    if document.page_count > MAX_PDF_PAGES:
        document.close()
        raise PdfToolError(f"The result would have more than {MAX_PDF_PAGES} pages.")
    return _save(document)


def rotate_pages(data: bytes, spec: str, angle: int) -> bytes:
    if angle not in (90, 180, 270):
        raise PdfToolError("Rotate by 90, 180 or 270 degrees.")
    document = open_pdf(data)
    for index in set(parse_pages(spec or "all", document.page_count)):
        page = document[index]
        page.set_rotation((page.rotation + angle) % 360)
    return _save(document)


def reorder_pages(data: bytes, order: str) -> bytes:
    document = open_pdf(data)
    pages = parse_pages(order, document.page_count)
    if sorted(pages) != list(range(document.page_count)):
        missing = sorted(set(range(document.page_count)) - set(pages))
        repeated = sorted({page for page in pages if pages.count(page) > 1})
        document.close()
        problems = []
        if missing:
            problems.append("missing " + ", ".join(str(page + 1) for page in missing[:10]))
        if repeated:
            problems.append("repeated " + ", ".join(str(page + 1) for page in repeated[:10]))
        raise PdfToolError("List every page exactly once (" + "; ".join(problems) + ").")
    document.select(pages)
    return _save(document)


def images_to_pdf(images: list[tuple[str, bytes]], page_size: str = "a4", margin_mm: float = 10) -> bytes:
    if not images:
        raise PdfToolError("Choose at least one image.")
    if len(images) > MAX_IMAGES:
        raise PdfToolError(f"You can convert up to {MAX_IMAGES} images at a time.")
    result = pymupdf.open()
    margin = max(0.0, min(float(margin_mm), 40.0)) * 72 / 25.4
    for name, data in images:
        try:
            image = pymupdf.open(stream=data)
            rect = image[0].rect
            image.close()
        except Exception as exc:
            result.close()
            raise PdfToolError(f"{name} is not an image this tool can read (use JPG or PNG).") from exc
        if page_size == "fit":
            page = result.new_page(width=rect.width + 2 * margin, height=rect.height + 2 * margin)
        else:
            paper = PAGE_SIZES.get(page_size, PAGE_SIZES["a4"])
            landscape = rect.width > rect.height
            page = result.new_page(width=paper.height if landscape else paper.width, height=paper.width if landscape else paper.height)
        area = pymupdf.Rect(margin, margin, page.rect.width - margin, page.rect.height - margin)
        page.insert_image(area, stream=data, keep_proportion=True)
    return _save(result)


def _position_point(page: pymupdf.Page, position: str, text_width: float, size: float) -> pymupdf.Point:
    rect = page.rect
    margin = 28
    y = margin + size if position.startswith("top") else rect.height - margin
    if position.endswith("left"):
        x = margin
    elif position.endswith("right"):
        x = rect.width - margin - text_width
    else:
        x = (rect.width - text_width) / 2
    return pymupdf.Point(x, y)


def add_page_numbers(data: bytes, position: str = "bottom-center", start: int = 1, skip_first: bool = False, template: str = "{n}") -> bytes:
    if position not in {"bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left"}:
        raise PdfToolError("Choose where the page numbers go.")
    if "{n}" not in template:
        template = "{n}"
    document = open_pdf(data)
    total = document.page_count
    size = 10
    number = start
    for index in range(total):
        if skip_first and index == 0:
            continue
        page = document[index]
        text = template.replace("{n}", str(number)).replace("{total}", str(total))[:40]
        width = pymupdf.get_text_length(text, fontname="helv", fontsize=size)
        point = _position_point(page, position, width, size) * page.derotation_matrix
        page.insert_text(point, text, fontname="helv", fontsize=size, color=(0.25, 0.25, 0.25), rotate=page.rotation)
        number += 1
    return _save(document)


def add_watermark(data: bytes, text: str, opacity: float = 0.15, diagonal: bool = True) -> bytes:
    text = (text or "").strip()[:60]
    if not text:
        raise PdfToolError("Enter the watermark text.")
    opacity = max(0.05, min(float(opacity), 0.8))
    document = open_pdf(data)
    for page in document:
        rect = page.rect
        size = max(24, min(rect.width, rect.height) / max(4, len(text) * 0.55))
        width = pymupdf.get_text_length(text, fontname="hebo", fontsize=size)
        center = pymupdf.Point(rect.width / 2, rect.height / 2)
        start = pymupdf.Point(center.x - width / 2, center.y + size / 3)
        morph = (center, pymupdf.Matrix(-45 if diagonal else 0)) if diagonal else None
        page.insert_text(start, text, fontname="hebo", fontsize=size, color=(0.5, 0.5, 0.5), fill_opacity=opacity, stroke_opacity=opacity, morph=morph, overlay=True)
    return _save(document)


def compress(data: bytes, image_quality: int = 70) -> bytes:
    document = open_pdf(data)
    if hasattr(document, "rewrite_images"):
        try:
            document.rewrite_images(dpi_threshold=160, dpi_target=130, quality=max(30, min(image_quality, 95)))
        except Exception:
            pass
    output = _save(document, compress=True)
    return output if len(output) < len(data) else data
