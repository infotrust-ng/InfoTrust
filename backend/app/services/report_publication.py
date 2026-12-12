"""Human review and transactional, append-only report publication."""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.security import Principal
from app.services.temporal_eligibility import current_document
from app.db.models import Assessment, AuditEvent, Claim, Document, EvidenceItem, OutboxEvent, Report, ReportVersion, Source, Submission, User
from app.schemas.reports import ReviewDecision
from app.schemas.submissions import SubmissionStatus
from app.schemas.common import VerificationLabel
from app.services.claim_matching import match_published_reports
from app.services.claim_triage import triage_claim
from app.services.deduplication import cluster_key, cluster_occurrences
from app.services.integrity import anchor_hash, build_manifest, canonical_hash, utc_ts


class PublicationError(ValueError):
    pass


def _reviewer(db: Session, principal: Principal) -> User:
    user = db.scalar(select(User).where(User.external_subject == principal.subject).with_for_update())
    if user is None:
        user = User(external_subject=principal.subject, role=principal.role.value, status="active")
        db.add(user)
        db.flush()
    elif user.status != "active":
        raise PublicationError("Reviewer account is inactive")
    return user


def _audit(db: Session, user: User, event: str, entity: str, entity_id: uuid.UUID, payload: dict, request_id: str) -> None:
    db.add(AuditEvent(actor_type="user", actor_id=user.id, event_type=event,
                      entity_type=entity, entity_id=entity_id, correlation_id=request_id,
                      event_payload_json=payload))


REVIEW_QUEUE_WINDOW = 200
WAITING_BONUS_HOURS = 6   # +1 ordering point per 6 hours waiting
WAITING_BONUS_CAP = 30    # an item waiting 7.5 days outranks a fresh "high" item


def _waiting_bonus(created_at: datetime, now: datetime) -> int:
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    hours = max(0.0, (now - created_at).total_seconds() / 3600)
    return min(WAITING_BONUS_CAP, int(hours // WAITING_BONUS_HOURS))


def review_queue(db: Session, limit: int = 20, *, now: datetime | None = None) -> list[dict]:
    """Pending assessments ordered by transparent triage priority plus waiting time.

    Bounded work per request: the window is the ``REVIEW_QUEUE_WINDOW`` oldest
    *and* the ``REVIEW_QUEUE_WINDOW`` newest pending items, so a new urgent
    claim is visible during a backlog and the oldest items are always
    considered. A capped waiting bonus lets long-waiting items rise, so a
    low-priority item is not starved by a steady flow of higher ones. Priority
    never changes a label, and the reasons are returned to the reviewer.
    """
    now = now or datetime.now(timezone.utc)
    newer = aliased(Assessment)
    pending = select(Assessment).where(
        Assessment.status.in_(("awaiting_review", "assessed")),
        ~select(newer.id).where(newer.claim_id == Assessment.claim_id,
                                newer.version > Assessment.version).exists(),
    )
    oldest = db.scalars(pending.order_by(Assessment.created_at, Assessment.id)
                        .limit(REVIEW_QUEUE_WINDOW)).all()
    newest = db.scalars(pending.order_by(Assessment.created_at.desc(), Assessment.id.desc())
                        .limit(REVIEW_QUEUE_WINDOW)).all()
    # Oldest first, then the newer items not already in the oldest window
    # (both lists come from the same ordering, so this stays in arrival order).
    seen = {a.id for a in oldest}
    assessments = [*oldest, *(a for a in reversed(newest) if a.id not in seen)]
    claims = {c.id: c for c in db.scalars(select(Claim).where(
        Claim.id.in_([a.claim_id for a in assessments])))} if assessments else {}
    counts = cluster_occurrences(db, [c.normalised_claim for c in claims.values()])
    rows = []
    for position, a in enumerate(assessments):
        claim = claims.get(a.claim_id)
        triage = triage_claim(
            claim.claim_text if claim else "",
            impact_level=claim.impact_level if claim else None,
            language=claim.claim_language if claim else None,
            occurrences=counts.get(cluster_key(claim.normalised_claim), 1) if claim else 1,
        )
        priority = triage.as_dict()
        bonus = _waiting_bonus(a.created_at, now)
        priority["waiting_bonus"] = bonus
        if bonus:
            priority["reasons"] = [*priority["reasons"],
                                   f"+{bonus} ordering points for time waiting (not part of the priority score)"]
        rows.append((-(triage.score + bonus), position, {
            "assessment_id": str(a.id), "claim_id": str(a.claim_id), "label": a.label,
            "status": a.status, "created_at": a.created_at.isoformat(),
            "priority": priority,
        }))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in rows[:limit]]


def unextracted_submission_queue(db: Session, limit: int = 20) -> list[dict]:
    """List submissions awaiting human review that have no extracted claims."""
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    submissions = db.scalars(
        select(Submission)
        .where(
            Submission.status == SubmissionStatus.AWAITING_REVIEW.value,
            ~select(Claim.id).where(Claim.submission_id == Submission.id).exists(),
        )
        .order_by(Submission.updated_at.desc(), Submission.id)
        .limit(limit)
    ).all()
    queue = []
    for s in submissions:
        doc = db.scalar(select(Document).where(Document.submission_id == s.id).limit(1))
        escalation_event = None
        if db.bind.dialect.name == "postgresql":
            escalation_event = db.scalar(
                select(AuditEvent)
                .where(
                    AuditEvent.entity_type == "submission",
                    AuditEvent.entity_id == s.id,
                    AuditEvent.event_type == "submission.escalated",
                )
                .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
                .limit(1)
            )
        queue.append({
            "submission_id": str(s.id),
            "submission_type": s.submission_type,
            "status": s.status,
            "text": s.text_input,
            "url": s.original_url,
            "language": doc.language if doc else None,
            "escalation": escalation_event.event_payload_json if escalation_event else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        })
    return queue


def claim_detail(db: Session, claim_id: uuid.UUID) -> dict:
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise LookupError("Claim not found")
    assessments = db.scalars(select(Assessment).where(Assessment.claim_id == claim_id)
                             .order_by(Assessment.version.desc())).all()
    evidence = db.scalars(select(EvidenceItem).where(EvidenceItem.claim_id == claim_id)
                          .order_by(EvidenceItem.created_at, EvidenceItem.id)).all()
    own_reports = {str(r) for r in db.scalars(select(Report.id).where(Report.claim_id == claim.id))}
    occurrences = cluster_occurrences(db, [claim.normalised_claim]).get(cluster_key(claim.normalised_claim), 1)
    return {"claim_id": str(claim.id), "claim": claim.claim_text,
            "priority": triage_claim(claim.claim_text, impact_level=claim.impact_level,
                                     language=claim.claim_language, occurrences=occurrences).as_dict(),
            "previous_fact_checks": match_published_reports(
                db, claim.claim_text, claim_language=claim.claim_language, exclude_report_ids=own_reports),
            "assessments": [{"id": str(a.id), "version": a.version, "label": a.label,
                             "summary": a.summary, "uncertainty": a.uncertainty,
                             "status": a.status} for a in assessments],
            "evidence": [{"id": str(e.id), "url": e.url, "publisher": e.publisher,
                          "excerpt": e.relevant_excerpt, "direction": e.evidence_direction}
                         for e in evidence]}


def decide(db: Session, assessment_id: uuid.UUID, decision: ReviewDecision,
           principal: Principal, request_id: str, reason: str | None = None,
           final_label: VerificationLabel | None = None) -> dict:
    try:
        assessment = db.scalar(select(Assessment).where(Assessment.id == assessment_id).with_for_update())
        if assessment is None:
            raise LookupError("Assessment not found")
        if assessment.status not in {"awaiting_review", "assessed"}:
            raise PublicationError("Assessment has already been reviewed")
        latest_assessment = db.scalar(select(Assessment).where(Assessment.claim_id == assessment.claim_id)
                                      .order_by(Assessment.version.desc()).limit(1))
        if latest_assessment.id != assessment.id:
            raise PublicationError("Only the latest assessment can be reviewed")
        if decision != ReviewDecision.APPROVE and not reason:
            raise PublicationError("A reason is required for rejection or requested changes")
        if decision == ReviewDecision.APPROVE and assessment.label == "REVIEW_REQUIRED":
            if not final_label or final_label == VerificationLabel.REVIEW_REQUIRED:
                raise PublicationError("A final_label (e.g. SUPPORTED, CONTRADICTED) is required when approving a REVIEW_REQUIRED assessment")
            assessment.label = final_label.value
        elif decision == ReviewDecision.APPROVE and final_label is not None:
            assessment.label = final_label.value
        user = _reviewer(db, principal)
        assessment.status = {ReviewDecision.APPROVE: "approved", ReviewDecision.REJECT: "rejected",
                             ReviewDecision.REQUEST_CHANGES: "changes_requested"}[decision]
        assessment.reviewer_id = user.id
        assessment.reviewed_at = datetime.now(timezone.utc).replace(microsecond=0)
        db.scalar(select(Claim).where(Claim.id == assessment.claim_id).with_for_update())
        report = db.scalar(select(Report).where(Report.claim_id == assessment.claim_id)
                           .order_by(Report.created_at).with_for_update())
        if decision == ReviewDecision.APPROVE and report is None:
            report = Report(claim_id=assessment.claim_id, current_assessment_id=None,
                            visibility="private", publication_status="draft")
            db.add(report)
            db.flush()
        _audit(db, user, f"assessment.{assessment.status}", "assessment", assessment.id,
               {"decision": decision.value, "reason": reason, "final_label": final_label.value if final_label else None}, request_id)
        db.commit()
        return {"assessment_id": str(assessment.id), "status": assessment.status,
                "label": assessment.label, "report_id": str(report.id) if report else None}
    except Exception:
        db.rollback()
        raise


def propose_correction(db: Session, claim_id: uuid.UUID, principal: Principal,
                       request_id: str, label: VerificationLabel, summary: str,
                       uncertainty: str | None, reason: str) -> dict:
    try:
        claim = db.scalar(select(Claim).where(Claim.id == claim_id).with_for_update())
        if claim is None:
            raise LookupError("Claim not found")
        report = db.scalar(select(Report).where(Report.claim_id == claim_id,
                           Report.publication_status == "published"))
        if report is None:
            raise PublicationError("Only published reports can be corrected")
        current = db.scalar(select(Assessment).where(Assessment.claim_id == claim_id)
                            .order_by(Assessment.version.desc()).limit(1))
        if current is None or current.status not in {"approved", "rejected", "changes_requested"}:
            raise PublicationError("Resolve the pending assessment before proposing a correction")
        user = _reviewer(db, principal)
        correction = Assessment(
            claim_id=claim_id, version=current.version + 1, label=label.value,
            confidence=None, summary=summary, reasoning_summary=None,
            uncertainty=uncertainty, evidence_coverage=current.evidence_coverage,
            model_provider="human", model_name="reviewer-correction", model_version=None,
            prompt_version="human-correction-v1", jev_version=None,
            status="awaiting_review",
        )
        db.add(correction)
        db.flush()
        _audit(db, user, "assessment.correction_proposed", "assessment", correction.id,
               {"previous_assessment_id": str(current.id), "reason": reason}, request_id)
        db.commit()
        return {"assessment_id": str(correction.id), "claim_id": str(claim_id),
                "status": correction.status, "version": correction.version}
    except Exception:
        db.rollback()
        raise


def _approved_evidence(db: Session, claim_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(EvidenceItem, Document, Source)
                      .join(Document, EvidenceItem.document_id == Document.id)
                      .join(Source, Document.source_id == Source.id)
                      .where(EvidenceItem.claim_id == claim_id, Document.is_public.is_(True),
                             EvidenceItem.content_hash == Document.content_hash, EvidenceItem.url == Document.canonical_url,
                             current_document(datetime.now(timezone.utc)),
                             Source.is_enabled.is_(True), Source.approved_at.is_not(None))
                      .order_by(EvidenceItem.created_at, EvidenceItem.id)).all()
    return [{"id": str(e.id), "url": e.url, "publisher": e.publisher, "excerpt": e.relevant_excerpt,
             "direction": e.evidence_direction,
             "published_at": utc_ts(e.published_at) if e.published_at else None,
             "retrieved_at": utc_ts(e.retrieved_at),
             "content_hash": getattr(e, "content_hash", None)} for e, _, _ in rows]


def publish(db: Session, report_id: uuid.UUID, principal: Principal,
            request_id: str, change_reason: str | None = None) -> dict:
    try:
        report = db.scalar(select(Report).where(Report.id == report_id).with_for_update())
        if report is None:
            raise LookupError("Report not found")
        assessment = db.scalar(select(Assessment).where(
            Assessment.claim_id == report.claim_id)
            .order_by(Assessment.version.desc()).limit(1))
        if assessment is None or assessment.status != "approved":
            raise PublicationError("No approved assessment is available")
        latest = db.scalar(select(ReportVersion).where(ReportVersion.report_id == report.id)
                           .order_by(ReportVersion.version_number.desc()).limit(1))
        if latest and latest.assessment_id == assessment.id:
            raise PublicationError("A correction requires a new approved assessment")
        if latest and not change_reason:
            raise PublicationError("A correction reason is required")
        claim = db.get(Claim, report.claim_id)
        evidence = _approved_evidence(db, report.claim_id)
        if not evidence:
            raise PublicationError("At least one approved public evidence item is required")
        user = _reviewer(db, principal)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        number = latest.version_number + 1 if latest else 1
        reviewed_at = utc_ts(assessment.reviewed_at or now)
        payload = {"report_id": str(report.id), "version": number, "claim": claim.claim_text,
                   "label": assessment.label, "summary": assessment.summary,
                   "context": assessment.reasoning_summary, "evidence": evidence,
                   "uncertainty": assessment.uncertainty, "published_at": utc_ts(now),
                   "last_checked_at": utc_ts(now), "reviewed_at": reviewed_at,
                   "review_status": "approved",
                   "previous_version": latest.version_number if latest else None,
                   "change_reason": change_reason, "integrity": {"status": "pending"}}
        digest = canonical_hash(build_manifest(payload))
        version = ReportVersion(report_id=report.id, version_number=number,
                                assessment_id=assessment.id, public_payload_json=payload,
                                canonical_hash=digest, change_reason=change_reason,
                                published_by=user.id, published_at=now)
        db.add(version)
        db.flush()
        report.current_assessment_id = assessment.id
        report.visibility = "public"
        report.publication_status = "published"
        report.published_at = now
        report.updated_at = now
        event_type = "report.corrected" if latest else "report.published"
        event_payload = {"report_id": str(report.id), "version_id": str(version.id),
                         "version": number, "hash": digest}
        _audit(db, user, event_type, "report", report.id, event_payload, request_id)
        anchor_payload = {
            "event_id": str(uuid.uuid4()),
            "schema_version": 1,
            "report_id": str(report.id),
            "report_version_id": str(version.id),
            "report_version": number,
            "report_hash": anchor_hash(digest),
            "manifest_schema_version": "1.0",
            "canonicalisation_version": "jcs-rfc8785-v1",
            "hash_algorithm": "sha256",
            "occurred_at": utc_ts(now),
            "correlation_id": request_id,
        }
        for kind in (event_type, "notification.requested", "integrity.anchor_requested"):
            db.add(OutboxEvent(event_type=kind, aggregate_type="report_version",
                               aggregate_id=version.id,
                               payload_json=anchor_payload if kind == "integrity.anchor_requested" else event_payload))
        db.commit()
        return public_version(version)
    except Exception:
        db.rollback()
        raise


def public_version(version: ReportVersion) -> dict:
    payload = dict(version.public_payload_json)
    payload["integrity"] = {**payload["integrity"], "hash": version.canonical_hash}
    return payload


def _published_report(db: Session, report_id: uuid.UUID) -> Report:
    report = db.scalar(select(Report).where(Report.id == report_id,
                    Report.visibility == "public", Report.publication_status == "published"))
    if report is None:
        raise LookupError("Report not found")
    return report


def get_public_report(db: Session, report_id: uuid.UUID) -> dict:
    _published_report(db, report_id)
    version = db.scalar(select(ReportVersion).where(ReportVersion.report_id == report_id)
                        .order_by(ReportVersion.version_number.desc()).limit(1))
    if version is None:
        raise LookupError("Report not found")
    return public_version(version)


def get_public_versions(db: Session, report_id: uuid.UUID) -> list[dict]:
    _published_report(db, report_id)
    versions = db.scalars(select(ReportVersion).where(ReportVersion.report_id == report_id)
                          .order_by(ReportVersion.version_number.desc())).all()
    return [public_version(version) for version in versions]


def _encode_cursor(updated_at: datetime, report_id: uuid.UUID) -> str:
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    raw = json.dumps([updated_at.isoformat(), str(report_id)], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        timestamp, identifier = json.loads(raw)
        parsed = datetime.fromisoformat(timestamp)
        if parsed.tzinfo is None:
            raise ValueError
        return parsed, uuid.UUID(identifier)
    except (ValueError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
        raise PublicationError("Invalid feed cursor") from exc


def feed_page(db: Session, *, limit: int = 20, updated_since: datetime | None = None,
              cursor: str | None = None, topic: str | None = None,
              location: str | None = None) -> dict:
    statement = select(Report).join(Claim, Report.claim_id == Claim.id).where(
        Report.visibility == "public", Report.publication_status == "published")
    if updated_since:
        statement = statement.where(Report.updated_at > updated_since)
    if topic:
        statement = statement.where(Claim.topic == topic)
    if location:
        statement = statement.where(Claim.location_scope == location)
    if cursor:
        timestamp, identifier = _decode_cursor(cursor)
        statement = statement.where(or_(Report.updated_at > timestamp,
                                        and_(Report.updated_at == timestamp, Report.id > identifier)))
    rows = db.scalars(statement.order_by(Report.updated_at, Report.id).limit(limit + 1)).all()
    page = rows[:limit]
    items = [get_public_report(db, row.id) for row in page]
    next_cursor = _encode_cursor(page[-1].updated_at, page[-1].id) if len(rows) > limit else None
    return {"items": items, "next_cursor": next_cursor,
            "updated_since": updated_since.isoformat() if updated_since else None}
