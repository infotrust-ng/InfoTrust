"""Stuck submissions must be recovered, not left in processing forever."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import AuditEvent, Submission, User
from app.workers.maintenance_tasks import requeue_stuck_submissions


def _session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[User.__table__, Submission.__table__, AuditEvent.__table__])
    return Session(engine)


def _submission(db: Session, user: User, status: str, updated_at: datetime) -> Submission:
    row = Submission(
        user_id=user.id, submission_type="text", text_input="synthetic test claim",
        status=status, idempotency_key=f"key-{status}-{updated_at.timestamp()}",
        consent_version="v1", updated_at=updated_at,
    )
    db.add(row)
    db.commit()
    return row


def test_stale_processing_and_queued_submissions_are_requeued():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=30)
    db = _session()
    user = User(external_subject="reaper-test", role="public_user", status="active")
    db.add(user)
    db.commit()
    stale_processing = _submission(db, user, "processing", now - timedelta(hours=2))
    stale_queued = _submission(db, user, "queued", now - timedelta(hours=1))
    fresh = _submission(db, user, "processing", now)

    enqueued: list[str] = []
    result = requeue_stuck_submissions(db, cutoff, enqueued.append)

    assert result == {"requeued": 2, "enqueued": 2}
    assert set(enqueued) == {str(stale_processing.id), str(stale_queued.id)}
    db.refresh(stale_processing)
    db.refresh(stale_queued)
    db.refresh(fresh)
    assert stale_processing.status == "queued"
    assert stale_queued.status == "queued"
    assert fresh.status == "processing"
    audits = db.query(AuditEvent).filter(AuditEvent.event_type == "submission.requeued_stalled").all()
    assert len(audits) == 2


def test_broker_failure_does_not_lose_the_row():
    now = datetime.now(timezone.utc)
    db = _session()
    user = User(external_subject="reaper-broker", role="public_user", status="active")
    db.add(user)
    db.commit()
    stale = _submission(db, user, "processing", now - timedelta(hours=2))

    def broken_enqueue(_id: str) -> None:
        raise RuntimeError("broker down")

    result = requeue_stuck_submissions(db, now - timedelta(minutes=30), broken_enqueue)
    assert result == {"requeued": 1, "enqueued": 0}
    db.refresh(stale)
    assert stale.status == "queued", "the row stays queued for the next sweep"


def test_reaper_is_scheduled():
    from app.workers import maintenance_tasks  # noqa: F401 - registers the task
    from app.workers.celery_app import celery_app

    entries = [e for e in celery_app.conf.beat_schedule.values() if e["task"] == "maintenance.requeue_stuck"]
    assert entries, "stuck-submission recovery missing from beat schedule"
    assert entries[0]["schedule"] <= 15 * 60
    assert "maintenance.requeue_stuck" in celery_app.tasks
