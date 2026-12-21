"""Split documents into overlapping chunks on paragraph boundaries (FR-AIM-1)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .documents import Document

MAX_CHARS = 1000
OVERLAP = 150


@dataclass(frozen=True, slots=True)
class Chunk:
    id: str  # stable: hash of document title, heading and text
    heading: str
    text: str
    ordinal: int


def chunk_document(
    doc: Document, max_chars: int = MAX_CHARS, overlap: int = OVERLAP
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section in doc.sections:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", section.text) if p.strip()]
        buf = ""
        for para in paragraphs:
            while len(para) > max_chars:  # a very long paragraph: hard split on spaces
                cut = para.rfind(" ", 0, max_chars)
                cut = cut if cut > max_chars // 2 else max_chars
                pieces = (buf + "\n\n" + para[:cut]).strip() if buf else para[:cut]
                chunks.append(_make(doc, section.heading, pieces, len(chunks)))
                buf, para = "", para[max(cut - overlap, 1) :].lstrip()
            if buf and len(buf) + len(para) + 2 > max_chars:
                chunks.append(_make(doc, section.heading, buf, len(chunks)))
                buf = buf[-overlap:].split(" ", 1)[-1] if overlap else ""
            buf = f"{buf}\n\n{para}".strip() if buf else para
        if buf.strip():
            chunks.append(_make(doc, section.heading, buf, len(chunks)))
    return chunks


def _make(doc: Document, heading: str, text: str, ordinal: int) -> Chunk:
    digest = hashlib.sha256(f"{doc.title}\x1f{heading}\x1f{text}".encode()).hexdigest()[:24]
    return Chunk(digest, heading, text.strip(), ordinal)
