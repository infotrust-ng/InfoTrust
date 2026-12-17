"""Durable, privacy-aware observability for grounded question answering.

The QA response already exposes diagnostics to the caller. This module records
the same evidence decisions for reviewers and post-incident analysis without
storing evidence excerpts or (by default) question text. A persistence failure
must never change the answer the citizen receives.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.metrics import QA_RETRIEVAL_DURATION, QA_RETRIEVAL_RUNS, QA_TRACE_FAILURES
from app.db.models import RetrievalCandidate, RetrievalRun
from app.modules.ai.qa_schemas import QAEvidence

logger = logging.getLogger(__name__)
_CORRELATION_SAFE = re.compile(r"[A-Za-z0-9._:\-]{1,128}")


def question_hash(question: str) -> str:
    normalised = re.sub(r"\s+", " ", (question or "").strip().casefold())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def _correlation(value: str | None) -> str | None:
    if not value or not _CORRELATION_SAFE.fullmatch(value):
        return None
    return value


def record_retrieval_run(
    db: Session,
    *,
    settings: Settings,
    correlation_id: str | None,
    question_id: uuid.UUID | None,
    question_text: str,
    language: str | None,
    outcome: str | None,
    candidates: Sequence[QAEvidence],
    selection: Any | None,
    retrieval_ms: float | None = None,
    selection_ms: float | None = None,
    error_code: str | None = None,
    response_diagnostics: Any | None = None,
    retriever: str = "fts",
    ranking: dict[str, dict[str, Any]] | None = None,
) -> uuid.UUID | None:
    """Persist one retrieval attempt and its candidates.

    Returns the run id, or ``None`` when tracing is disabled or persistence
    fails. The caller must not treat ``None`` as a QA failure.
    """
    if not settings.qa_trace_enabled:
        return None

    run: RetrievalRun | None = None
    try:
        decisions = list(selection.decisions) if selection is not None else []
        selected_ids = (
            {str(item.evidence_id) for item in selection.selected}
            if selection is not None
            else set()
        )
        diagnostics: dict[str, Any] = {}
        if selection is not None:
            diagnostics["evidence_gate"] = selection.to_dict()
        if response_diagnostics is not None:
            diagnostics["response"] = response_diagnostics.model_dump(mode="json")

        run = RetrievalRun(
            id=uuid.uuid4(),
            correlation_id=_correlation(correlation_id),
            question_id=question_id,
            question_hash=question_hash(question_text),
            question_text=(
                question_text[:2000] if settings.qa_trace_store_text else None
            ),
            language=language,
            outcome=outcome,
            retriever=retriever,
            candidate_count=len(candidates),
            selected_count=len(selected_ids),
            retrieval_ms=retrieval_ms,
            selection_ms=selection_ms,
            error_code=error_code,
            diagnostics_json=diagnostics or None,
            config_json={
                "retriever": retriever,
                "store_text": settings.qa_trace_store_text,
                "candidate_limit": settings.retrieval_candidate_limit,
                "text_retention_days": settings.qa_trace_text_retention_days,
                "diagnostics_retention_days": settings.qa_trace_diagnostics_retention_days,
            },
        )
        db.add(run)
        db.flush()

        for rank, evidence in enumerate(candidates, start=1):
            decision = decisions[rank - 1] if rank - 1 < len(decisions) else None
            gate = decision.to_dict() if decision is not None else None
            scores: dict[str, Any] | None = None
            if ranking and str(evidence.evidence_id) in ranking:
                scores = dict(ranking[str(evidence.evidence_id)])
            if gate is not None:
                scores = {**(scores or {}), "gate": gate}

            metadata: dict[str, Any] = {
                "kind": evidence.kind,
                "publisher": evidence.publisher,
                "url": evidence.url,
                "series_key": evidence.series_key,
                "version_number": evidence.version_number,
                "content_hash": evidence.content_hash,
                "temporal_status": evidence.temporal_status,
                "report_label": evidence.report_label,
                "source_name": evidence.source_name,
                "source_authority": evidence.source_authority,
                "independence_group": evidence.independence_group,
                "publisher_owner": evidence.publisher_owner,
                "is_syndicated": evidence.is_syndicated,
                "original_document_id": (
                    str(evidence.original_document_id)
                    if evidence.original_document_id
                    else None
                ),
            }
            db.add(
                RetrievalCandidate(
                    id=uuid.uuid4(),
                    run_id=run.id,
                    evidence_id=evidence.evidence_id,
                    rank=rank,
                    kind=evidence.kind,
                    eligible=bool(decision.eligible) if decision is not None else False,
                    selected=str(evidence.evidence_id) in selected_ids,
                    score=decision.score if decision is not None else None,
                    scores_json=scores,
                    reasons_json=list(decision.reasons) if decision is not None else [],
                    metadata_json=metadata,
                )
            )
        db.commit()
        QA_RETRIEVAL_RUNS.labels(
            outcome=outcome or "unknown", retriever=retriever
        ).inc()
        if retrieval_ms is not None:
            QA_RETRIEVAL_DURATION.labels(retriever=retriever).observe(
                max(0.0, float(retrieval_ms) / 1000.0)
            )
        return run.id
    except Exception as exc:  # noqa: BLE001 - tracing must never break QA
        db.rollback()
        QA_TRACE_FAILURES.inc()
        logger.error(
            "qa.trace.persist_failed",
            extra={"qa": {
                "correlation_id": _correlation(correlation_id),
                "error_type": type(exc).__name__,
            }},
        )
        return None


def purge_expired_traces(
    db: Session,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Apply the configured retention policy; intended for a scheduled job.

    Text is removed after the shorter text-retention window while the
    de-identified diagnostics remain for the longer window.
    """
    from app.core.config import get_settings

    settings = get_settings()
    instant = now or datetime.now(timezone.utc)
    text_cutoff = instant.timestamp() - settings.qa_trace_text_retention_days * 86400
    diagnostics_cutoff = instant.timestamp() - settings.qa_trace_diagnostics_retention_days * 86400
    text_cleared = 0
    runs_deleted = 0

    from datetime import datetime as _dt

    runs = db.query(RetrievalRun).all()
    for run in runs:
        created = run.created_at
        if created is None:
            continue
        timestamp = created if isinstance(created, _dt) else _dt.fromisoformat(str(created))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        if timestamp.timestamp() <= diagnostics_cutoff:
            db.delete(run)
            runs_deleted += 1
        elif run.question_text is not None and timestamp.timestamp() <= text_cutoff:
            run.question_text = None
            text_cleared += 1
    db.commit()
    return {"runs_deleted": runs_deleted, "text_cleared": text_cleared}
