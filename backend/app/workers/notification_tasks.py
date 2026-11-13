"""Retry-safe notification and blockchain outbox consumers."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.db.models import OutboxEvent, Report, ReportVersion
from app.db.session import SessionLocal
from app.integrations.blockchain import (
    AnchorRequest,
    BlockchainAnchorAdapter,
    DeterministicBlockchainAdapter,
)
from app.services.notification import (
    process_notification_event,
    record_outbox_failure,
)
from app.workers.celery_app import celery_app


def _blockchain_adapter() -> BlockchainAnchorAdapter:
    # The live chain contract is owned by the blockchain workstream and is not
    # silently guessed here. This adapter is deterministic and replaceable.
    return DeterministicBlockchainAdapter()


def process_anchor_event(
    db,
    event_id: uuid.UUID,
    adapter: BlockchainAnchorAdapter,
) -> dict[str, object]:
    """Anchor one stored canonical digest and emit a PII-free confirmation."""

    try:
        event = db.scalar(select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update())
        if event is None:
            raise LookupError("Outbox event not found")
        if event.event_type != "integrity.anchor_requested" or event.aggregate_type != "report_version":
            raise ValueError("Unsupported integrity event")
        if event.published_at is not None:
            return {"event_id": str(event.id), "status": "already_processed"}

        version = db.get(ReportVersion, event.aggregate_id)
        report = db.get(Report, version.report_id) if version is not None else None
        if version is None or report is None or report.publication_status != "published":
            raise ValueError("Anchor target is not a published report version")

        request = AnchorRequest(
            report_id=report.id,
            report_version_id=version.id,
            version=version.version_number,
            canonical_hash=version.canonical_hash,
        )
        receipt = adapter.anchor(request)
        confirmation = {
            **request.payload(),
            **receipt.public_payload(),
        }
        existing = db.scalar(select(OutboxEvent).where(
            OutboxEvent.event_type == "integrity.anchor_confirmed",
            OutboxEvent.aggregate_type == "report_version",
            OutboxEvent.aggregate_id == version.id,
        ).limit(1))
        if existing is None:
            db.add(OutboxEvent(
                event_type="integrity.anchor_confirmed",
                aggregate_type="report_version",
                aggregate_id=version.id,
                payload_json=confirmation,
            ))
        from datetime import datetime, timezone

        event.attempt_count += 1
        event.last_error = None
        event.published_at = datetime.now(timezone.utc)
        db.commit()
        return {
            "event_id": str(event.id),
            "status": "confirmed",
            "transaction_hash": receipt.transaction_hash,
        }
    except Exception:
        db.rollback()
        raise


@celery_app.task(
    name="notifications.process",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
    rate_limit="60/m",
)
def process_notification_outbox(event_id: str) -> dict[str, object]:
    identifier = uuid.UUID(event_id)
    with SessionLocal() as db:
        try:
            return process_notification_event(db, identifier)
        except Exception:
            record_outbox_failure(db, identifier, "NOTIFICATION_DELIVERY_FAILED")
            raise


@celery_app.task(
    name="integrity.anchor",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
    rate_limit="30/m",
)
def process_integrity_outbox(event_id: str) -> dict[str, object]:
    identifier = uuid.UUID(event_id)
    with SessionLocal() as db:
        try:
            return process_anchor_event(db, identifier, _blockchain_adapter())
        except Exception:
            record_outbox_failure(db, identifier, "ANCHOR_FAILED")
            raise


@celery_app.task(name="outbox.dispatch", rate_limit="120/m")
def dispatch_pending_outbox(limit: int = 100) -> dict[str, int]:
    """Queue independent consumers without making either block publication."""

    with SessionLocal() as db:
        rows = db.execute(
            select(OutboxEvent.id, OutboxEvent.event_type)
            .where(
                OutboxEvent.published_at.is_(None),
                OutboxEvent.event_type.in_(("notification.requested", "integrity.anchor_requested")),
            )
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(max(1, min(limit, 500)))
        ).all()
    notifications = 0
    anchors = 0
    for event_id, event_type in rows:
        if event_type == "notification.requested":
            process_notification_outbox.delay(str(event_id))
            notifications += 1
        else:
            process_integrity_outbox.delay(str(event_id))
            anchors += 1
    return {"notifications": notifications, "anchors": anchors}
