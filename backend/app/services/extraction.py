"""Deterministic candidate extraction. Candidates are not verified facts."""

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from app.services.normalisation import claim_hash, normalise_claim, normalise_text


_SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|$)", re.UNICODE)
_WORD = re.compile(r"\b[\w'-]+\b", re.UNICODE)
_ELECTION_TERMS = re.compile(
    r"\b(?:election|vote|voter|voting|ballot|polling|candidate|result|inec|pvc|bvas|registration|governor|president|senator|constituency|party)\b",
    re.IGNORECASE,
)
_INSTRUCTION_START = re.compile(r"^(?:ignore|disregard|click|share|forward|subscribe|follow|prompt|system|assistant)\b", re.IGNORECASE)


@dataclass(frozen=True)
class CandidateClaim:
    text: str
    normalised: str
    hash: str
    start: int
    end: int
    language: str | None = None


def extract_candidate_claims(text: str, *, max_claims: int = 50) -> list[CandidateClaim]:
    """Extract election-related declarative sentences with stable source offsets."""
    if max_claims < 1 or max_claims > 200:
        raise ValueError("max_claims must be between 1 and 200")
    candidates: list[CandidateClaim] = []
    seen: set[str] = set()
    for match in _SENTENCE.finditer(text):
        raw = match.group()
        sentence = normalise_text(raw)
        words = _WORD.findall(sentence)
        if not (5 <= len(words) <= 120) or len(sentence) > 2_000:
            continue
        if sentence.endswith("?") or _INSTRUCTION_START.match(sentence) or not _ELECTION_TERMS.search(sentence):
            continue
        normalised = normalise_claim(sentence)
        if normalised in seen:
            continue
        seen.add(normalised)
        leading = len(raw) - len(raw.lstrip())
        candidates.append(CandidateClaim(sentence, normalised, claim_hash(sentence), match.start() + leading, match.end()))
        if len(candidates) >= max_claims:
            break
    return candidates


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "template"}:
            self.ignored += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "template"} and self.ignored:
            self.ignored -= 1

    def handle_data(self, data: str) -> None:
        if not self.ignored:
            self.parts.append(data)


def visible_text(body: bytes, content_type: str | None) -> str:
    """Decode bounded fetched content as data; never execute page scripts."""
    decoded = body.decode("utf-8", errors="replace")
    mime = (content_type or "").split(";", 1)[0].lower()
    if mime == "text/html":
        parser = _VisibleText()
        parser.feed(decoded)
        return normalise_text(" ".join(parser.parts))
    if mime == "application/json":
        try:
            payload = json.loads(decoded)
        except ValueError:
            return normalise_text(decoded)
        return normalise_text(json.dumps(payload, ensure_ascii=False))
    return normalise_text(decoded)


def isolated_evidence_payload(text: str, provenance: dict[str, Any]) -> dict[str, Any]:
    """Keep source content in a data field, never an instruction or role field."""
    return {
        "content_role": "untrusted_evidence",
        "provenance": {key: str(value) for key, value in provenance.items() if key in {"document_id", "submission_id", "source_url"}},
        "text": text[:20_000],
    }
