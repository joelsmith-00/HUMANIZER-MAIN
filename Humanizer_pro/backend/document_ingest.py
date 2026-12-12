import io
import re
from pathlib import Path
from typing import Any, TypedDict

from docx import Document

from pdf_layout import extract_blocks


MAX_CHUNK_WORDS = 300
TARGET_CHUNK_WORDS = 225


class Chunk(TypedDict, total=True):
    index: int
    source_index: int
    source_block_id: int
    chunk_index: int
    text: str
    kind: str
    page: int | None
    bbox: list[float] | None


def make_chunk(
    paragraph: dict[str, Any],
    *,
    index: int,
    source_index: int | None = None,
    chunk_index: int = 0,
) -> Chunk:
    resolved_source_index = int(
        paragraph.get("source_index", paragraph.get("index", source_index if source_index is not None else index))
    )
    source_block_id = int(paragraph.get("source_block_id", paragraph.get("id", resolved_source_index)))
    return {
        **paragraph,
        "index": int(index),
        "source_index": resolved_source_index,
        "source_block_id": source_block_id,
        "chunk_index": int(chunk_index),
        "text": str(paragraph.get("text", "")).strip(),
        "kind": str(paragraph.get("kind", "body")),
        "page": paragraph.get("page"),
        "bbox": paragraph.get("bbox"),
    }


def _chunk_text(text: str, max_words: int = MAX_CHUNK_WORDS) -> list[str]:
    words = text.split()
    if len(words) <= max_words:
        return [text.strip()]

    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks = []
    current: list[str] = []
    current_words = 0
    for sentence in sentences:
        sentence_words = sentence.split()
        if current and current_words + len(sentence_words) > TARGET_CHUNK_WORDS:
            chunks.append(" ".join(current).strip())
            current = []
            current_words = 0
        current.append(sentence)
        current_words += len(sentence_words)
    if current:
        chunks.append(" ".join(current).strip())
    return chunks


def chunk_paragraphs(paragraphs: list[dict[str, Any]]) -> list[Chunk]:
    chunks = []
    for source_index, paragraph in enumerate(paragraphs):
        for chunk_index, text in enumerate(_chunk_text(str(paragraph["text"]))):
            chunks.append(make_chunk(
                {**paragraph, "text": text},
                index=len(chunks),
                source_index=int(paragraph.get("source_index", paragraph.get("index", source_index))),
                chunk_index=chunk_index,
            ))
    return chunks


def _extract_pdf_paragraphs(file_bytes: bytes) -> list[dict[str, Any]]:
    try:
        blocks = extract_blocks(file_bytes)
        degraded = False
    except Exception:
        import pdfplumber
        degraded = True
        blocks = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                text = (page.extract_text() or "").strip()
                if text:
                    blocks.append({
                        "id": len(blocks),
                        "page": page_number,
                        "bbox": [0, 0, 1, 1],
                        "column": "full",
                        "text": re.sub(r"\s+", " ", text),
                        "font_family": "",
                        "font_size": 0,
                        "bold": False,
                        "italic": False,
                        "kind": "body",
                    })
    if not blocks:
        raise ValueError("No extractable text found in the PDF.")
    return [
        {
            **block,
            "source_index": block["id"],
            "source_block_id": block["id"],
            "index": block["id"],
            "style": "Heading 1" if block["kind"] == "heading" else "Normal",
            "is_heading": block["kind"] == "heading",
            "rewritable": block["kind"] in {"body", "label_paragraph"},
            "analysis_degraded": degraded,
        }
        for block in blocks
    ]


def extract_paragraphs(file_bytes: bytes, filename: str) -> list[dict[str, Any]]:
    """Extract normalized paragraphs from DOCX, text-based PDF, or TXT content."""
    extension = Path(filename).suffix.lower()

    if extension == ".docx":
        document = Document(io.BytesIO(file_bytes))
        paragraphs = []
        for index, paragraph in enumerate(document.paragraphs):
            text = paragraph.text.strip()
            if not text:
                continue
            style = paragraph.style.name if paragraph.style else "Normal"
            is_heading = "heading" in style.lower() or "title" in style.lower()
            paragraphs.append({
                "index": index,
                "text": text,
                "style": style,
                "is_heading": is_heading,
            })
        return paragraphs

    if extension == ".pdf":
        return _extract_pdf_paragraphs(file_bytes)

    if extension == ".txt":
        try:
            text = file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = file_bytes.decode("latin-1")
        blocks = [block.strip() for block in re.split(r"\r?\n\s*\r?\n+", text) if block.strip()]
        if not blocks:
            raise ValueError("No extractable text found in the TXT file.")
        return [
            {"index": index, "text": block, "style": "Normal", "is_heading": False}
            for index, block in enumerate(blocks)
        ]

    raise ValueError("Unsupported file type. Supported formats are .docx, .pdf, and .txt.")


def build_docx(paragraphs: list[dict[str, Any]]) -> io.BytesIO:
    document = Document()
    for paragraph in paragraphs:
        style = "Heading 1" if paragraph.get("is_heading", False) else "Normal"
        document.add_paragraph(str(paragraph.get("text", "")), style=style)
    output = io.BytesIO()
    document.save(output)
    output.seek(0)
    return output