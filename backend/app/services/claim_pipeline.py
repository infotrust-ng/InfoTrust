"""Traceable document/submission to candidate claim persistence."""

import hashlib
import logging
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Claim, Document, Submission
from app.modules.ai import TextInput, TextPipeline, evaluate_triage_escalation
from app.modules.ai.providers.base import ProviderError
from app.services.deduplication import record_cluster
from app.services.extraction import extract_candidate_claims, visible_text
from app.services.fetcher import fetch_url
from app.services.media_extraction import (
    EXTRACTION_METHOD as MEDIA_EXTRACTION_METHOD,
    PROMPT_VERSION,
    TEXT_EXTRACTION_METHOD,
    TEXT_KIND,
    MediaClaim,
    MediaExtraction,
    MediaExtractionError,
    MediaInput,
    build_structure,
    context_window,
    normalise_whitespace,
)
from app.schemas.submissions import SubmissionType
from app.services.submission_gateway import MEDIA_VALIDATED_EVENT, SubmissionValidationError, detect_media
from app.services.normalisation import NORMALISATION_VERSION, claim_hash, normalise_claim, normalise_text

logger = logging.getLogger(__name__)

STRUCTURE_EVENT = "claim.structure"
TEXT_EXTRACTION_EVENT = "submission.text_extraction"
DEFAULT_MAX_CLAIMS = 12
_BOILERPLATE = re.compile(
    r"all rights reserved|privacy policy|cookie|quick links|terms of (?:use|service)|terms and conditions|"
    r"copyright|©|\beditor\s*:|\breporter\s*:|\bphoto\s*:|\bcredit\s*:|subscribe|sign up|log ?in\b|"
    r"follow us|share this|read more|click here|skip to (?:main )?content|related posts|newsletter",
    re.IGNORECASE,
)
_WORD = re.compile(r"[^\W\d_][\w'’-]*", re.UNICODE)
_FUNCTION_WORDS = frozenset(
    "a an the of in on at to for and or but by with from as is are was were be been will would has have "
    "had that this which who not no its it their his her".split()
)


def is_boilerplate(sentence: str) -> bool:
    """Navigation, footer, credit and heading runs are page furniture, not claims."""
    if _BOILERPLATE.search(sentence):
        return True
    words = _WORD.findall(sentence)
    content = [w for w in words if w.casefold() not in _FUNCTION_WORDS]
    if len(content) < 4:
        return False
    titled = sum(1 for w in content if w[:1].isupper())
    ratio = titled / len(content)
    ends_like_sentence = sentence.rstrip().endswith((".", "!", "?", '"', "”"))
    # Menus and headings: almost every content word capitalised, typically unpunctuated.
    return ratio >= 0.9 or (ratio >= 0.7 and not ends_like_sentence)


def claim_structure(db: Session, claim_id: uuid.UUID) -> dict | None:
    """Structure of a claim: the persisted ``claim.structure`` payload, or None if no claim.

    Claims from structured (Gemini) extraction carry a validated, persisted
    structure. Claims from the rule-based or legacy triage extractors have no
    model structure; for those a deterministic one is derived from the stored
    quote and document (``source: "rules"``), so callers always get the contract.
    """
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == STRUCTURE_EVENT,
            AuditEvent.entity_type == "claim",
            AuditEvent.entity_id == claim_id,
        ).order_by(AuditEvent.created_at.desc()).limit(1)
    )
    payload = event.event_payload_json if event is not None else None
    if isinstance(payload, dict):
        return dict(payload)
    claim = db.get(Claim, claim_id)
    if claim is None:
        return None
    document = db.get(Document, claim.document_id)
    structure = _rule_structure(
        (document.text_content if document is not None else None) or claim.claim_text,
        normalise_whitespace(claim.claim_text), claim.claim_language,
    )
    return {**structure, "extraction_method": claim.extraction_method, "prompt_version": None}


def _record_structure(
    db: Session, claim: Claim, correlation: uuid.UUID, structure: dict, *, method: str, prompt_version: str | None,
) -> None:
    db.add(AuditEvent(
        actor_type="system", event_type=STRUCTURE_EVENT, entity_type="claim", entity_id=claim.id,
        correlation_id=str(correlation),
        event_payload_json={**structure, "extraction_method": method, "prompt_version": prompt_version},
    ))


def _rule_structure(text: str, quote: str, language: str | None, *, proposition: str | None = None,
                    kind: str = "factual", speaker: str | None = None) -> dict:
    """Deterministic structure for claims that did not come from structured extraction."""
    haystack = normalise_whitespace(text)
    position = haystack.find(quote)
    context = context_window(haystack, position, position + len(quote)) if position >= 0 else quote[:300]
    return build_structure(
        {"proposition": proposition, "kind": kind, "speaker": speaker},
        quote, context, language or "en", source="rules",
    )


def ingest_document(
    db: Session, document_id: uuid.UUID, *, pipeline: TextPipeline | None = None,
    max_claims: int | None = None,
) -> list[Claim]:
    """Create candidate claims once per document and hash, preserving provenance."""
    document = db.get(Document, document_id)
    if document is None:
        raise LookupError("document not found")
    if not document.text_content:
        return []
    if db.scalar(select(Claim.id).where(Claim.document_id == document.id).limit(1)) is not None:
        return []
    if db.bind.dialect.name == "postgresql" and db.scalar(select(AuditEvent.id).where(
        AuditEvent.event_type == "document.triaged", AuditEvent.entity_id == document.id,
    ).limit(1)) is not None:
        return []
    candidates = extract_candidate_claims(document.text_content)
    triage = None
    if pipeline is not None and 0 < len(document.text_content) <= 20_000:
        try:
            # One provider call. The model's source spans have already been checked
            # against the original text by TextPipeline.
            triage = pipeline.run_with_metadata(
                TextInput(content_id=document.id, text=document.text_content)
            )
        except (ProviderError, ValueError) as error:
            logger.warning("text triage fallback document_id=%s reason=%s", document.id, type(error).__name__)
    if triage is not None:
        result = triage.result
        execution_metadata = triage.event_metadata()
        document.language = result.triage.language.primary
        escalation = evaluate_triage_escalation(result)

        # Invariant: If triage abstained or requires unextracted submission review,
        # never fabricate claims. Route to human review without fake claims.
        if result.triage.abstained or escalation.unextracted_submission_review:
            candidates = []
        else:
            candidates = [
                candidate for candidate in result.triage.claims
                if candidate.kind == "factual" and candidate.requires_verification
            ]

        if db.bind.dialect.name == "postgresql":
            db.add(AuditEvent(
                actor_type="system", event_type="document.triaged", entity_type="document",
                entity_id=document.id, correlation_id=str(document.submission_id or document.id),
                event_payload_json={
                    "language": result.triage.language.model_dump(),
                    "topics": result.triage.relevance.topics,
                    "abstained": result.triage.abstained,
                    "escalation": escalation.model_dump(mode="json"),
                    **execution_metadata,
                },
            ))
            if escalation.should_escalate:
                target_entity = "submission" if document.submission_id else "document"
                target_id = document.submission_id or document.id
                db.add(AuditEvent(
                    actor_type="system",
                    event_type="submission.escalated" if document.submission_id else "document.escalated",
                    entity_type=target_entity,
                    entity_id=target_id,
                    correlation_id=str(document.id),
                    event_payload_json=escalation.model_dump(mode="json"),
                ))
    is_submission = document.submission_id is not None
    if is_submission:
        # User submissions: page furniture is never a claim and every claim costs an
        # assessment call, so the candidate list is filtered and capped.
        candidates = [
            candidate for candidate in candidates
            if not is_boilerplate(candidate.original_quote if triage is not None else candidate.text)
        ][: max_claims or DEFAULT_MAX_CLAIMS]
    created: list[Claim] = []
    for candidate in candidates:
        text = candidate.original_quote if triage is not None else candidate.text
        normalised = normalise_claim(text)
        digest = claim_hash(text)
        existing = db.scalar(select(Claim).where(
            Claim.document_id == document.id, Claim.claim_hash == digest,
        ))
        if existing is not None:
            continue
        claim = Claim(
            document_id=document.id, submission_id=document.submission_id,
            claim_text=text,
            claim_language=document.language if triage is not None else candidate.language,
            normalised_claim=normalised, claim_hash=digest,
            topic=triage.result.triage.relevance.topics[0] if triage else None,
            impact_level="medium",
            extraction_method="ai-text-triage-v1" if triage else f"rules-{NORMALISATION_VERSION}",
        )
        db.add(claim)
        db.flush()
        record_cluster(db, claim.id, normalised)
        if triage is not None and db.bind.dialect.name == "postgresql":
            db.add(AuditEvent(
                actor_type="system", event_type="claim.triaged", entity_type="claim",
                entity_id=claim.id, correlation_id=str(document.id),
                event_payload_json={
                    "start": candidate.start, "end": candidate.end,
                    "original_quote": candidate.original_quote,
                    "kind": candidate.kind,
                    "requires_verification": candidate.requires_verification,
                    "language": triage.result.triage.language.model_dump(),
                    "topics": triage.result.triage.relevance.topics,
                    **execution_metadata,
                },
            ))
        created.append(claim)
    db.commit()
    return created


MEDIA_KINDS = frozenset({"image", "pdf", "audio", "video"})
MEDIA_EXTRACTION_EVENT = "submission.media_extraction"
MEDIA_PROVENANCE_EVENT = "claim.media_provenance"
MediaExtractor = Callable[[MediaInput], MediaExtraction]


def _audit(db: Session, event_type: str, entity_type: str, entity_id: uuid.UUID, correlation: uuid.UUID, payload: dict) -> None:
    db.add(AuditEvent(
        actor_type="system", event_type=event_type, entity_type=entity_type,
        entity_id=entity_id, correlation_id=str(correlation), event_payload_json=payload,
    ))


def _media_validation(db: Session, submission_id: uuid.UUID) -> dict:
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.event_type == MEDIA_VALIDATED_EVENT,
            AuditEvent.entity_id == submission_id,
        ).order_by(AuditEvent.created_at.desc()).limit(1)
    )
    payload = event.event_payload_json if event is not None else None
    return payload if isinstance(payload, dict) else {}


def _finish_media(
    db: Session, submission: Submission, status: str, note: str | None, details: dict,
    *, escalate: bool,
) -> None:
    _audit(db, MEDIA_EXTRACTION_EVENT, "submission", submission.id, submission.id, {
        "status": status, "note": note, "media_kind": submission.submission_type, **details,
    })
    if escalate:
        _audit(db, "submission.escalated", "submission", submission.id, submission.id, {
            "reason": f"media_extraction_{status}",
            "unextracted_submission_review": True,
            "should_escalate": True,
        })
    db.commit()


def ingest_media_submission(
    db: Session,
    submission: Submission,
    *,
    media_content: bytes | None,
    media_extractor: MediaExtractor | None,
) -> list[Claim]:
    """Extract claims from private media via the multimodal extractor.

    Claims are created only from quotes verified against the extracted text.
    Abstention, no claims or provider failure create no claims and route the
    submission to human review with an escalation audit event.
    """
    if db.scalar(select(Document.id).where(Document.submission_id == submission.id).limit(1)) is not None:
        return []
    if db.scalar(select(AuditEvent.id).where(
        AuditEvent.event_type == MEDIA_EXTRACTION_EVENT, AuditEvent.entity_id == submission.id,
    ).limit(1)) is not None:
        return []
    if media_content is None or media_extractor is None:
        _finish_media(db, submission, "unsupported", "Automated media extraction is not configured.", {}, escalate=True)
        return []

    validation = _media_validation(db, submission.id)
    try:
        detected = detect_media(media_content, SubmissionType(submission.submission_type))
    except SubmissionValidationError:
        _finish_media(db, submission, "unsupported", "Stored media format is not supported.", {}, escalate=True)
        return []
    duration = validation.get("duration_ms")
    pages = validation.get("page_count")
    media = MediaInput(
        data=media_content, mime_type=detected.media_type, kind=submission.submission_type,
        duration_ms=duration if isinstance(duration, int) and duration > 0 else None,
        page_count=pages if isinstance(pages, int) and pages > 0 else None,
    )
    base_details = {
        "media_type": detected.media_type,
        "duration_ms": media.duration_ms,
        "duration_verified": bool(validation.get("duration_verified")),
    }
    try:
        extraction = media_extractor(media)
    except MediaExtractionError as error:
        logger.warning("media extraction failed submission_id=%s code=%s", submission.id, error.code)
        _finish_media(
            db, submission, "failed", "Automated extraction was unavailable; a reviewer will check this submission.",
            {**base_details, "error_code": error.code}, escalate=True,
        )
        return []

    details = {
        **base_details,
        "language": extraction.language,
        "model": extraction.model,
        "prompt_version": PROMPT_VERSION,
        "text_chars": len(extraction.extracted_text),
        "claims_kept": len(extraction.claims),
        "claims_dropped": extraction.dropped,
        "abstained": extraction.abstained,
    }
    created: list[Claim] = []
    if extraction.extracted_text.strip():
        source_kind = "transcript" if submission.submission_type in {"audio", "video"} else "media-text"
        document = Document(
            submission_id=submission.id, canonical_url=None,
            retrieved_at=datetime.now(timezone.utc),
            content_type=f"text/x-{source_kind}; source={detected.media_type}",
            text_content=extraction.extracted_text,
            content_hash=hashlib.sha256(media_content).hexdigest(),
            normalisation_version="document-v1", is_public=False,
            language=extraction.language,
        )
        db.add(document)
        db.flush()
        created = _persist_structured_claims(
            db, document, submission.id, extraction, extraction.claims,
            method=MEDIA_EXTRACTION_METHOD, media_kind=submission.submission_type,
            media_type=detected.media_type,
        )
    if extraction.abstained:
        status, note = "abstained", extraction.abstain_reason or "No intelligible speech or text was found."
    elif not created:
        status, note = "no_claims", "No checkable factual claims were found in the media."
    else:
        status, note = "ok", None
    details["factual_claims"] = sum(1 for claim in extraction.claims if claim.kind == "factual")
    _finish_media(db, submission, status, note, details, escalate=not created)
    return created


def _text_span(text: str, quote: str) -> dict | None:
    """Exact character offsets of a whitespace-normalised quote in the original text."""
    positions: list[int] = []
    collapsed: list[str] = []
    previous_space = True
    for index, char in enumerate(text):
        if char.isspace():
            if not previous_space:
                collapsed.append(" ")
                positions.append(index)
            previous_space = True
        else:
            collapsed.append(char)
            positions.append(index)
            previous_space = False
    found = "".join(collapsed).find(quote)
    if found < 0 or not quote:
        return None
    return {"kind": "text_span", "start": positions[found], "end": positions[found + len(quote) - 1] + 1}


def _persist_structured_claims(
    db: Session, document: Document, submission_id: uuid.UUID, extraction: MediaExtraction,
    items: list[MediaClaim], *, method: str, media_kind: str, media_type: str,
) -> list[Claim]:
    """One Claim per validated structured claim; claim_text is the verbatim quote.

    Atomic decomposition can yield several claims sharing one quote, so identity
    (normalised_claim/claim_hash) is the checkable proposition.
    """
    created: list[Claim] = []
    for item in items:
        proposition = item.structure.get("proposition") or item.claim_text
        normalised = normalise_claim(proposition)
        digest = claim_hash(proposition)
        if db.scalar(select(Claim.id).where(
            Claim.document_id == document.id, Claim.claim_hash == digest,
        ).limit(1)) is not None:
            continue
        claim = Claim(
            document_id=document.id, submission_id=submission_id,
            claim_text=item.claim_text, claim_language=extraction.language,
            normalised_claim=normalised, claim_hash=digest, topic=None,
            impact_level="medium", extraction_method=method,
        )
        db.add(claim)
        db.flush()
        record_cluster(db, claim.id, normalised)
        provenance = item.provenance
        if media_kind == TEXT_KIND:
            provenance = _text_span(document.text_content or "", item.claim_text)
        if provenance is not None or media_kind != TEXT_KIND:
            _audit(db, MEDIA_PROVENANCE_EVENT, "claim", claim.id, submission_id, {
                "provenance": provenance,
                "kind": item.kind,
                "media_kind": media_kind,
                "media_type": media_type,
                "model": extraction.model,
            })
        _record_structure(db, claim, submission_id, item.structure, method=method, prompt_version=PROMPT_VERSION)
        created.append(claim)
    return created


def _ingest_text_structured(
    db: Session, submission: Submission, document: Document, extractor: MediaExtractor,
) -> list[Claim] | None:
    """Structured extraction for text/URL submissions; None means "fall back to rules"."""
    text = document.text_content or ""
    details: dict = {"media_kind": submission.submission_type, "text_chars": len(text)}
    try:
        extraction = extractor(MediaInput(data=text.encode("utf-8"), mime_type="text/plain", kind=TEXT_KIND))
    except MediaExtractionError as error:
        logger.warning("text extraction failed submission_id=%s code=%s", submission.id, error.code)
        _audit(db, TEXT_EXTRACTION_EVENT, "submission", submission.id, submission.id, {
            **details, "status": "failed_fallback_rules", "error_code": error.code,
            "prompt_version": PROMPT_VERSION,
        })
        db.commit()
        return None
    document.language = extraction.language
    created = [] if extraction.abstained else _persist_structured_claims(
        db, document, submission.id, extraction, extraction.claims,
        method=TEXT_EXTRACTION_METHOD, media_kind=TEXT_KIND, media_type=document.content_type or "text/plain",
    )
    status = "abstained" if extraction.abstained else ("ok" if created else "no_claims")
    _audit(db, TEXT_EXTRACTION_EVENT, "submission", submission.id, submission.id, {
        **details, "status": status, "language": extraction.language, "model": extraction.model,
        "prompt_version": PROMPT_VERSION, "claims_kept": len(created),
        "factual_claims": sum(1 for claim in extraction.claims if claim.kind == "factual"),
        "claims_dropped": extraction.dropped,
    })
    if not created:
        _audit(db, "submission.escalated", "submission", submission.id, submission.id, {
            "reason": f"text_extraction_{status}",
            "unextracted_submission_review": True,
            "should_escalate": True,
        })
    db.commit()
    return created


_SKIP_TAGS = frozenset({
    "script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form", "svg",
    "button", "select", "iframe", "menu", "dialog", "figure",
})
_SKIP_MARKERS = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|navigation|menu|footer|header|sidebar|breadcrumbs?|share|social|"
    r"cookie|related|widget|newsletter|comments?|byline|credits?|tags)(?:$|[\s_-])",
    re.IGNORECASE,
)
_BLOCK_TAGS = frozenset({
    "p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "main", "blockquote",
    "dd", "dt", "figcaption", "pre", "ul", "ol", "table", "tr", "td", "th", "br", "hr", "title",
})
_VOID_TAGS = frozenset({"br", "hr", "img", "meta", "link", "input", "wbr", "source", "area", "base", "col", "embed", "track"})


class _ArticleText(HTMLParser):
    """Block-aware visible text that drops navigation, header, footer and widgets."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool, bool]] = []  # tag, skipped, main content
        self.all_parts: list[str] = []
        self.main_parts: list[str] = []

    def _skipping(self) -> bool:
        return any(skip for _, skip, _ in self.stack)

    def _in_main(self) -> bool:
        return any(main for _, _, main in self.stack)

    def _newline(self) -> None:
        self.all_parts.append("\n")
        if self._in_main():
            self.main_parts.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self._newline()
        if tag in _VOID_TAGS:
            return
        markers = " ".join(value or "" for name, value in attrs if name in {"class", "id", "role"})
        skip = tag in _SKIP_TAGS or bool(markers and _SKIP_MARKERS.search(markers))
        self.stack.append((tag, skip, tag in {"article", "main"}))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self._newline()

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCK_TAGS:
            self._newline()
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._skipping():
            return
        self.all_parts.append(data)
        if self._in_main():
            self.main_parts.append(data)


def _lines(parts: list[str]) -> str:
    lines = (normalise_text(line) for line in "".join(parts).split("\n"))
    return "\n".join(line for line in lines if line)


def article_text(body: bytes, content_type: str | None) -> str:
    """Readable text of a fetched submission page (data only; scripts never run)."""
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime not in {"text/html", "application/xhtml+xml"}:
        return visible_text(body, content_type)
    parser = _ArticleText()
    try:
        parser.feed(body.decode("utf-8", errors="replace"))
        parser.close()
    except Exception:  # noqa: BLE001 - malformed markup falls back to the plain extractor
        return visible_text(body, content_type)
    main = _lines(parser.main_parts)
    text = main if len(main) >= 200 else _lines(parser.all_parts)
    return text or visible_text(body, content_type)


def ingest_submission(
    db: Session, submission_id: uuid.UUID, *, pipeline: TextPipeline | None = None,
    media_content: bytes | None = None, media_extractor: MediaExtractor | None = None,
    text_extractor: MediaExtractor | None = None, max_claims: int = DEFAULT_MAX_CLAIMS,
) -> list[Claim]:
    """Build a private document from text, a revalidated public URL, or media.

    Text and fetched URL text go through the same structured extraction as media
    when ``text_extractor`` is configured; otherwise (or when the provider fails)
    the deterministic rule-based extractor is used.
    """
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise LookupError("submission not found")
    if submission.submission_type in MEDIA_KINDS and submission.object_key:
        return ingest_media_submission(
            db, submission, media_content=media_content, media_extractor=media_extractor,
        )
    document = db.scalar(select(Document).where(Document.submission_id == submission.id))
    if document is None:
        if submission.text_input:
            raw = submission.text_input.encode("utf-8")
            text = submission.text_input
            content_type = "text/plain"
            canonical_url = None
        elif submission.original_url:
            host = urlsplit(submission.original_url).hostname
            if not host:
                raise ValueError("submission URL has no host")
            # SSRF-safe fetch: pinned resolution, public addresses only, same host.
            result = fetch_url(submission.original_url, allowed_domains=[host])
            if result.status != 200:
                raise ValueError("submission URL did not return content")
            raw = result.body
            text = article_text(raw, result.content_type)
            content_type = result.content_type
            canonical_url = result.final_url
        else:
            # Nothing extractable (e.g. media whose private object was purged).
            return []
        document = Document(
            submission_id=submission.id, canonical_url=canonical_url,
            retrieved_at=datetime.now(timezone.utc), content_type=content_type,
            text_content=text, content_hash=hashlib.sha256(raw).hexdigest(),
            normalisation_version="document-v1", is_public=False,
        )
        db.add(document)
        db.flush()
        db.commit()
    if (
        text_extractor is not None and document.text_content
        and db.scalar(select(Claim.id).where(Claim.document_id == document.id).limit(1)) is None
    ):
        attempt = db.scalar(select(AuditEvent).where(
            AuditEvent.event_type == TEXT_EXTRACTION_EVENT, AuditEvent.entity_id == submission.id,
        ).order_by(AuditEvent.created_at.desc()).limit(1))
        if attempt is None:
            created = _ingest_text_structured(db, submission, document, text_extractor)
            if created is not None:
                return created
        elif (attempt.event_payload_json or {}).get("status") != "failed_fallback_rules":
            return []  # extraction already ran: never a second provider call
    return ingest_document(db, document.id, pipeline=pipeline, max_claims=max_claims)
