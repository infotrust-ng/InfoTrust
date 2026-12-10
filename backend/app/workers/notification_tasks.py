"""Retry-safe notification and blockchain outbox consumers."""

from __future__ import annotations

import uuid
import os
from datetime import datetime, timezone

from sqlalchemy import select

try:
    from integrity import build_batch, build_proof_package
except ImportError:
    from blockchain.integrity import build_batch, build_proof_package

from app.db.models import OutboxEvent, Report, ReportVersion
from app.db.session import SessionLocal
from app.integrations.blockchain import (
    AnchorRequest,
    BlockchainAnchorAdapter,
)
from app.integrations.blockchain.adapter import LiveBatchAnchorAdapter
from app.services.integrity import build_manifest, canonical_hash
from app.services.notification import (
    process_notification_event,
    record_outbox_failure,
)
from app.workers.celery_app import celery_app


BATCH_MAX_LEAVES = 100
BATCH_MAX_WAIT_SECONDS = 300


def _status(value) -> str:
    return getattr(value, "value", value)


def _utc_timestamp(value: datetime) -> str:
    """Format an instant as whole-second UTC (the integrity metadata contract)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _anchor_target(db, event: OutboxEvent) -> tuple[ReportVersion, dict]:
    version = db.get(ReportVersion, event.aggregate_id)
    report = db.get(Report, version.report_id) if version else None
    if not version or not report or report.publication_status != "published":
        raise ValueError("Anchor target is not a published report version")
    manifest = build_manifest(version.public_payload_json)
    if canonical_hash(manifest) != version.canonical_hash:
        raise ValueError("Stored report manifest does not match published hash")
    if event.payload_json.get("report_hash") != "0x" + version.canonical_hash:
        raise ValueError("Anchor request does not match published hash")
    return version, manifest


def sweep_anchor_batches(db, adapter, *, now: datetime | None = None,
                         max_leaves: int = BATCH_MAX_LEAVES,
                         max_wait_seconds: int = BATCH_MAX_WAIT_SECONDS) -> dict[str, int]:
    """Submit due batches and finalize confirmed batches under outbox row locks."""
    now = now or datetime.now(timezone.utc)
    if not 1 <= max_leaves <= 100 or max_wait_seconds < 0:
        raise ValueError("Invalid batching thresholds")
    try:
        events = db.scalars(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "integrity.anchor_requested",
                OutboxEvent.aggregate_type == "report_version",
                OutboxEvent.published_at.is_(None),
            ).order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(1000).with_for_update(skip_locked=True)
        ).all()
        submitted: dict[str, list[OutboxEvent]] = {}
        waiting: list[OutboxEvent] = []
        for event in events:
            batch_state = event.payload_json.get("batch") or {}
            if batch_state.get("status") == "submitted":
                submitted.setdefault(batch_state["batch_id"], []).append(event)
            else:
                waiting.append(event)

        confirmed = 0
        for batch_id, members in submitted.items():
            state = members[0].payload_json["batch"]
            confirmation = adapter.check(state["transaction_hash"])
            status = _status(confirmation.status)
            if status == "REORGED":
                for event in members:
                    payload = dict(event.payload_json)
                    payload.pop("batch", None)
                    event.payload_json = payload
                    event.last_error = "ANCHOR_REORGED"
                    version = db.get(ReportVersion, event.aggregate_id)
                    if version:
                        public = dict(version.public_payload_json)
                        public["integrity"] = {"status": "PENDING"}
                        version.public_payload_json = public
                continue
            if status == "FAILED":
                for event in members:
                    event.last_error = "ANCHOR_TRANSACTION_FAILED"
                    version = db.get(ReportVersion, event.aggregate_id)
                    if version:
                        public = dict(version.public_payload_json)
                        public["integrity"] = {"status": "FAILED"}
                        version.public_payload_json = public
                continue
            if status != "CONFIRMED":
                continue
            ordered = sorted(members, key=lambda e: (e.payload_json["report_id"], e.payload_json["report_version"]))
            targets = [_anchor_target(db, event) for event in ordered]
            batch = build_batch(["0x" + version.canonical_hash for version, _ in targets])
            if batch.batch_id != batch_id or len(ordered) != state["leaf_count"]:
                raise ValueError("Submitted batch membership changed before confirmation")
            for index, (event, (version, manifest)) in enumerate(zip(ordered, targets)):
                package = build_proof_package(
                    manifest=manifest, batch=batch, leaf_index=index,
                    chain_id=adapter.chain_id, contract_address=adapter.contract_address,
                    transaction_hash=state["transaction_hash"],
                    block_number=confirmation.block_number, block_hash=confirmation.block_hash,
                    confirmation_status="CONFIRMED", confirmed_at=_utc_timestamp(now),
                )
                payload = dict(version.public_payload_json)
                payload["integrity"] = {"status": "CONFIRMED", "proof_package": package}
                version.public_payload_json = payload
                event.published_at = now
                event.last_error = None
                event.attempt_count += 1
                db.add(OutboxEvent(
                    event_type="integrity.anchor_confirmed", aggregate_type="report_version",
                    aggregate_id=version.id, payload_json=package,
                ))
                confirmed += 1

        # A repeated request for one version must not put the same hash twice in a tree.
        unique_waiting = []
        seen_versions = set()
        for event in waiting:
            version = db.get(ReportVersion, event.aggregate_id)
            if version and str(version.public_payload_json.get("integrity", {}).get("status", "")).upper() == "CONFIRMED":
                event.published_at = now
                continue
            if event.aggregate_id not in seen_versions:
                unique_waiting.append(event)
                seen_versions.add(event.aggregate_id)
        waiting = unique_waiting
        batches = 0
        while waiting:
            group = sorted(waiting[:max_leaves], key=lambda e: (
                e.payload_json.get("report_id", ""), e.payload_json.get("report_version", 0)))
            oldest = min(e.created_at.replace(tzinfo=timezone.utc) if e.created_at.tzinfo is None else e.created_at for e in group)
            if len(group) < max_leaves and (now - oldest).total_seconds() < max_wait_seconds:
                break
            targets = [_anchor_target(db, event) for event in group]
            batch = build_batch(["0x" + version.canonical_hash for version, _ in targets])
            result = adapter.submit(batch.batch_id, batch.merkle_root, batch.leaf_count)
            if _status(result.status) != "SUBMITTED" or not result.transaction_hash:
                for event in group:
                    event.attempt_count += 1
                    event.last_error = result.reason_code or "ANCHOR_SUBMIT_FAILED"
                break
            for event, (version, _) in zip(group, targets):
                event.payload_json = {**event.payload_json, "batch": {
                    "status": "submitted", "batch_id": batch.batch_id,
                    "merkle_root": batch.merkle_root, "leaf_count": batch.leaf_count,
                    "transaction_hash": result.transaction_hash,
                }}
                event.attempt_count += 1
                event.last_error = None
                payload = dict(version.public_payload_json)
                payload["integrity"] = {"status": "SUBMITTED", "batch_id": batch.batch_id,
                                        "transaction_hash": result.transaction_hash}
                version.public_payload_json = payload
            batches += 1
            waiting = waiting[max_leaves:]
        db.commit()
        return {"submitted_batches": batches, "confirmed_reports": confirmed}
    except Exception:
        db.rollback()
        raise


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
    # Drain legacy one-event queue messages through the batch sweep. Never issue
    # a synthetic confirmation from the retired single-report adapter.
    uuid.UUID(event_id)
    return sweep_integrity_outbox()


@celery_app.task(name="integrity.batch_sweep", rate_limit="4/m")
def sweep_integrity_outbox() -> dict[str, int]:
    with SessionLocal() as db:
        return sweep_anchor_batches(
            db, LiveBatchAnchorAdapter(),
            max_leaves=int(os.environ.get("BATCH_MAX_LEAVES", "100")),
            max_wait_seconds=int(os.environ.get("BATCH_MAX_WAIT_SECONDS", "300")),
        )


@celery_app.task(name="outbox.dispatch", rate_limit="120/m")
def dispatch_pending_outbox(limit: int = 100) -> dict[str, int]:
    """Queue independent consumers without making either block publication."""

    with SessionLocal() as db:
        rows = db.execute(
            select(OutboxEvent.id, OutboxEvent.event_type)
            .where(
                OutboxEvent.published_at.is_(None),
                OutboxEvent.event_type == "notification.requested",
            )
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(max(1, min(limit, 500)))
        ).all()
    notifications = 0
    for event_id, _ in rows:
        process_notification_outbox.delay(str(event_id))
        notifications += 1
    return {"notifications": notifications, "anchors": 0}
