"""Upload parsing (FR-AIM-1). Uploads are untrusted data: size-capped, type-sniffed by magic
bytes (never by name or declared type), and only their text is kept."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import structlog

log = structlog.get_logger()

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 300
MAX_TEXT_CHARS = 2_000_000


class UploadError(ValueError):
    """Safe to show to the learner."""


@dataclass(slots=True)
class Section:
    heading: str
    text: str


@dataclass(slots=True)
class Document:
    title: str
    kind: str  # "pdf" | "markdown" | "text" | "wikipedia"
    sections: list[Section]
    url: str | None = None
    headings: list[str] = field(default_factory=list)


def storable(text: str) -> str:
    """Text that Postgres accepts: no NUL and no lone surrogates (broken PDF font maps give
    both). One such character would fail the whole compile (D-102)."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")


def sniff(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if b"\x00" in data[:8192]:
        raise UploadError("Only PDF, Markdown and plain text files are supported.")
    try:
        data[:65536].decode("utf-8")
    except UnicodeDecodeError as exc:
        # A cut multi-byte character at the boundary is fine; anything else is not text.
        if exc.start < 65530:
            raise UploadError("Only PDF, Markdown and plain text files are supported.") from exc
    return "text"


def parse_upload(filename: str, data: bytes) -> Document:
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError("Files can be at most 10 MB.")
    if not data.strip():
        raise UploadError("The file is empty.")
    kind = sniff(data)
    title = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", filename.rsplit("/", 1)[-1])[:120] or "Upload"
    if kind == "pdf":
        return _parse_pdf(title, data)
    text = storable(data.decode("utf-8", "replace")[:MAX_TEXT_CHARS])
    if filename.lower().endswith((".md", ".markdown")) or re.search(r"^#{1,6} \S", text, re.M):
        return _parse_markdown(title, text)
    return Document(title, "text", [Section(title, text)], headings=[])


def _parse_markdown(title: str, text: str) -> Document:
    sections: list[Section] = []
    heading = title
    buf: list[str] = []
    headings: list[str] = []
    in_code = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^(#{1,3})\s+(.+?)\s*#*\s*$", line)
        if m:
            if "".join(buf).strip():
                sections.append(Section(heading, "\n".join(buf).strip()))
            heading, buf = m.group(2)[:200], []
            headings.append(heading)
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append(Section(heading, "\n".join(buf).strip()))
    return Document(title, "markdown", sections, headings=headings)


def _parse_pdf(title: str, data: bytes) -> Document:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise UploadError("Encrypted PDFs are not supported.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise UploadError(f"PDFs can have at most {MAX_PDF_PAGES} pages.")
        headings = _outline_titles(reader.outline)
        sections: list[Section] = []
        total = 0
        for i, page in enumerate(reader.pages):
            text = storable(page.extract_text() or "").strip()
            total += len(text)
            if text:
                sections.append(Section(f"{title}, page {i + 1}", text))
            if total > MAX_TEXT_CHARS:
                break
    except UploadError:
        raise
    except Exception as exc:  # a damaged file can break the parser anywhere
        log.warning("upload.pdf_unreadable", error=type(exc).__name__)
        raise UploadError("This PDF could not be read.") from exc
    if not sections:
        raise UploadError("No text found in this PDF (scanned PDFs are not supported yet).")
    return Document(title, "pdf", sections, headings=headings)


def _outline_titles(outline: object, depth: int = 0) -> list[str]:
    out: list[str] = []
    if depth > 2 or not isinstance(outline, list):
        return out
    for item in outline:
        if isinstance(item, list):
            out.extend(_outline_titles(item, depth + 1))
        else:
            title = getattr(item, "title", None)
            if isinstance(title, str) and title.strip():
                out.append(storable(title).strip()[:200])
    return out[:200]
