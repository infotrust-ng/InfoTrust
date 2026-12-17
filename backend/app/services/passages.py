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

PASSAGE_EXTRACTOR_VERSION = "passage-v1"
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
    max_chars: int = 1200,
    overlap_chars: int = 150,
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
    index = 0
    while index < len(units):
        start = units[index][0]
        end = units[index][1]
        next_index = index + 1
        while next_index < len(units) and units[next_index][1] - start <= max_chars:
            end = units[next_index][1]
            next_index += 1
        body = text[start:end].strip()
        if body:
            chunks.append(
                PassageChunk(
                    ordinal=len(chunks),
                    char_start=start,
                    char_end=end,
                    text=body,
                    text_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
                )
            )
        if next_index >= len(units):
            break
        if overlap_chars:
            overlap_start = max(start + 1, end - overlap_chars)
            candidate = next_index
            while candidate > index + 1 and units[candidate - 1][0] >= overlap_start:
                candidate -= 1
            index = max(candidate, index + 1)
        else:
            index = next_index
    return chunks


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
