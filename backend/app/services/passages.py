"""Deterministic, offset-preserving passage extraction for evidence retrieval.

Passages are derived from an immutable Document version. This module deliberately
uses no model: punctuation/paragraph boundaries are reproducible, and the source
text is never rewritten. The persisted offsets are the basis for citation checks.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Document, DocumentPassage

PASSAGE_EXTRACTOR_VERSION = "passage-v2"
_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class PassageChunk:
    ordinal: int
    char_start: int
    char_end: int
    text: str
    text_hash: str


def _trim_spans(text: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for start, end in spans:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start < end:
            result.append((start, end))
    return result


def _units(text: str) -> list[tuple[int, int]]:
    """Sentence/paragraph units with exact source offsets."""
    spans: list[tuple[int, int]] = []
    cursor = 0
    for match in _BOUNDARY.finditer(text):
        spans.append((cursor, match.start()))
        cursor = match.end()
    spans.append((cursor, len(text)))
    return _trim_spans(text, spans)


def _split_long(text: str, span: tuple[int, int], max_chars: int) -> list[tuple[int, int]]:
    start, end = span
    if end - start <= max_chars:
        return [span]
    result: list[tuple[int, int]] = []
    cursor = start
    while end - cursor > max_chars:
        window_end = cursor + max_chars
        cut = text.rfind(" ", cursor, window_end)
        if cut <= cursor:
            cut = text.rfind("\n", cursor, window_end)
        if cut <= cursor:
            cut = window_end
        result.extend(_trim_spans(text, [(cursor, cut)]))
        cursor = cut
        while cursor < end and text[cursor].isspace():
            cursor += 1
    result.extend(_trim_spans(text, [(cursor, end)]))
    return result


def extract_passages(
    text: str | None,
    *,
    max_chars: int = 800,
    overlap_chars: int = 80,
) -> list[PassageChunk]:
    """Split text into ordered, non-empty passages that preserve source offsets."""
    if not text or not text.strip():
        return []
    max_chars = max(200, int(max_chars))
    overlap_chars = max(0, min(int(overlap_chars), max_chars // 2))

    units: list[tuple[int, int]] = []
    for span in _units(text):
        units.extend(_split_long(text, span, max_chars))
    if not units:
        return []

    chunks: list[PassageChunk] = []
    ends = [end for _, end in units]
    start = units[0][0]
    while True:
        # End at the last sentence that fits, or at a word if none does.
        fitting = [end for end in ends if start < end <= start + max_chars]
        end = fitting[-1] if fitting else _word_start(text, start + max_chars, start)
        while end > start and text[end - 1].isspace():
            end -= 1
        if chunks and end <= chunks[-1].char_end:
            # The next sentence does not fit beside the overlap: cut it at a word.
            end = min(start + max_chars, ends[-1])
            cut = text.rfind(" ", chunks[-1].char_end + 1, end)
            end = cut if cut > 0 and end < ends[-1] else end
        body = text[start:end]
        chunks.append(PassageChunk(
            ordinal=len(chunks), char_start=start, char_end=end, text=body,
            text_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
        ))
        if end >= ends[-1]:
            return chunks
        # Every chunk repeats the end of the one before, from a whole word.
        start = _word_start(text, end - overlap_chars, start)
        while start < len(text) and text[start].isspace():
            start += 1


def _word_start(text: str, at: int, floor: int) -> int:
    """The start of the word at ``at``, or ``at`` itself inside one very long word."""
    if at <= floor:
        return floor + 1
    cut = max(text.rfind(" ", floor + 1, at), text.rfind("\n", floor + 1, at))
    return cut + 1 if cut > floor and at - cut <= 60 else at


def passage_context(document: Document) -> str:
    """Which document a chunk belongs to, kept with the chunk for search."""
    parts = [document.title, document.publisher, document.jurisdiction,
             f"{document.election_type} election" if document.election_type else None]
    return " - ".join(" ".join(part.split()) for part in parts if part)[:400]


def ensure_document_passages(
    db: Session,
    document: Document,
    settings: Settings,
    *,
    language: str | None = None,
) -> list[DocumentPassage]:
    """Create passages once for a document version; return the existing rows otherwise."""
    existing = list(
        db.scalars(
            select(DocumentPassage)
            .where(DocumentPassage.document_id == document.id)
            .order_by(DocumentPassage.ordinal)
        ).all()
    )
    if existing:
        return existing
    chunks = extract_passages(
        document.text_content,
        max_chars=settings.passage_max_chars,
        overlap_chars=settings.passage_overlap_chars,
    )
    rows = [
        DocumentPassage(
            document_id=document.id,
            ordinal=chunk.ordinal,
            char_start=chunk.char_start,
            char_end=chunk.char_end,
            text=chunk.text,
            text_hash=chunk.text_hash,
            language=language or document.language,
        )
        for chunk in chunks
    ]
    db.add_all(rows)
    db.flush()
    return rows
