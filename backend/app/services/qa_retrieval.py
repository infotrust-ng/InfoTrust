"""Retrieval service producing QAEvidence from approved official sources and published reports."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Assessment, Claim, Document, Report, ReportVersion, Source
from app.modules.ai.qa_schemas import QAEvidence, RetrievalRequest

logger = logging.getLogger(__name__)

_TERM = re.compile(r"\w{3,}", re.UNICODE)
_VALID_LANGS = {"en", "pcm", "ha", "yo", "ig"}


def _safe_terms(queries: list[str]) -> list[str]:
    combined = " ".join(queries).casefold()
    terms = list(dict.fromkeys(_TERM.findall(combined)))
    return terms[:10]


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _safe_http_url(url: str | None, default_path: str) -> str:
    if url:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc:
            return url
    return f"https://election-platform.ng{default_path}"


def _excerpt(text: str | None, terms: list[str], max_chars: int = 600) -> str:
    if not text:
        return "Official verified electoral reference document."
    cleaned = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text).strip()
    if not cleaned:
        return "Official verified electoral reference document."
    lowered = cleaned.casefold()
    found = [lowered.find(t) for t in terms if lowered.find(t) >= 0]
    start = max(0, min(found) - 100) if found else 0
    excerpt = cleaned[start:start + max_chars].strip()
    return excerpt or cleaned[:max_chars]


def retrieve_qa_evidence(
    db: Session,
    request: RetrievalRequest,
) -> list[QAEvidence]:
    """Retrieve grounded QAEvidence strictly constrained to approved sources and published reports.

    Pending claims under review may be retrieved as unreviewed_assessment status indicators,
    with excerpts withheld and report_label set to None.
    """
    terms = _safe_terms([q.text for q in request.queries])
    max_results = min(request.max_results or 12, 20)
    evidence_items: list[QAEvidence] = []
    seen_ids: set[uuid.UUID] = set()

    is_pg = False
    try:
        bind = db.get_bind()
        is_pg = bind is not None and bind.dialect.name == "postgresql"
    except Exception:
        is_pg = False

    # 1. Official Sources Scope
    if "official_source" in request.scopes:
        query = (
            select(Document, Source)
            .join(Source, Document.source_id == Source.id)
            .where(
                Document.is_public.is_(True),
                Document.canonical_url.is_not(None),
                Document.text_content.is_not(None),
                Source.is_enabled.is_(True),
                Source.approved_at.is_not(None),
            )
        )
        if terms:
            if is_pg:
                vector = func.to_tsvector("simple", func.coalesce(Document.text_content, ""))
                tsq = func.to_tsquery("simple", " | ".join(terms))
                query = query.where(vector.op("@@")(tsq))
            else:
                clauses = [Document.text_content.ilike(f"%{t}%") for t in terms[:5]]
                query = query.where(or_(*clauses))

        docs = db.execute(query.order_by(Document.retrieved_at.desc()).limit(max_results)).all()
        for doc, source in docs:
            if doc.id in seen_ids:
                continue
            seen_ids.add(doc.id)
            lang = doc.language.lower() if doc.language and doc.language.lower() in _VALID_LANGS else None
            evidence_items.append(
                QAEvidence(
                    evidence_id=doc.id,
                    kind="official_source",
                    review_status="approved_source",
                    publisher=(source.name or doc.publisher or "Official Electoral Registry")[:255],
                    url=_safe_http_url(doc.canonical_url, f"/sources/{doc.id}"),
                    excerpt=_excerpt(doc.text_content, terms, 600),
                    language=lang,
                    published_at=_ensure_aware(doc.published_at),
                    retrieved_at=_ensure_aware(doc.retrieved_at) or datetime.now(timezone.utc),
                    superseded=False,
                    report_label=None,
                    claim_id=None,
                )
            )

    # 2. Published Reports Scope
    if "published_report" in request.scopes and len(evidence_items) < max_results:
        rem = max_results - len(evidence_items)
        rep_query = (
            select(ReportVersion, Report, Claim)
            .join(Report, ReportVersion.report_id == Report.id)
            .join(Claim, Report.claim_id == Claim.id)
            .where(
                Report.publication_status == "published",
                Report.visibility == "public",
            )
        )
        if terms:
            clauses = [
                or_(
                    Claim.claim_text.ilike(f"%{t}%"),
                    Claim.normalised_claim.ilike(f"%{t}%"),
                )
                for t in terms[:5]
            ]
            rep_query = rep_query.where(or_(*clauses))

        reports = db.execute(rep_query.order_by(ReportVersion.published_at.desc()).limit(rem)).all()
        for rv, rep, claim in reports:
            if rv.id in seen_ids:
                continue
            seen_ids.add(rv.id)
            payload = rv.public_payload_json or {}
            label = payload.get("label")
            if not label or label == "REVIEW_REQUIRED":
                continue
            summary = payload.get("summary") or claim.claim_text
            evidence_items.append(
                QAEvidence(
                    evidence_id=rv.id,
                    kind="published_report",
                    review_status="published",
                    publisher="Verified Electoral Fact-Checking Consortium",
                    url=_safe_http_url(None, f"/reports/{rep.id}"),
                    excerpt=_excerpt(summary, terms, 600),
                    language="en",
                    published_at=_ensure_aware(rv.published_at),
                    retrieved_at=_ensure_aware(rv.published_at) or datetime.now(timezone.utc),
                    superseded=False,
                    report_label=label,
                    claim_id=claim.id,
                )
            )

    # 3. Unreviewed Status Scope (withheld excerpts)
    if request.include_review_status and len(evidence_items) < max_results:
        rem = max_results - len(evidence_items)
        sub_query = (
            select(Claim, Assessment)
            .join(Assessment, Assessment.claim_id == Claim.id)
            .outerjoin(Report, Report.claim_id == Claim.id)
            .where(
                or_(Report.id.is_(None), Report.publication_status != "published"),
            )
        )
        if terms:
            clauses = [Claim.claim_text.ilike(f"%{t}%") for t in terms[:5]]
            sub_query = sub_query.where(or_(*clauses))

        unreviewed = db.execute(sub_query.order_by(Claim.created_at.desc()).limit(rem)).all()
        for claim, assessment in unreviewed:
            if claim.id in seen_ids:
                continue
            seen_ids.add(claim.id)
            evidence_items.append(
                QAEvidence(
                    evidence_id=claim.id,
                    kind="unreviewed_assessment",
                    review_status="unreviewed",
                    publisher="Citizen Submission Under Verification",
                    url=_safe_http_url(None, f"/submissions/claims/{claim.id}"),
                    excerpt="Claim under review by human fact-checkers; content withheld until published.",
                    language="en",
                    published_at=None,
                    retrieved_at=_ensure_aware(claim.created_at) or datetime.now(timezone.utc),
                    superseded=False,
                    report_label=None,
                    claim_id=claim.id,
                )
            )

    return evidence_items
