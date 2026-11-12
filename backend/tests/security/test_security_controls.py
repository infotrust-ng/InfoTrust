"""Red-team regression checks for high-risk backend boundaries."""

import base64
import logging
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.logging import JSONFormatter
from app.core.security import Principal, Role
from app.db.base import Base
from app.db.models import NotificationDelivery, User
from app.integrations.blockchain import AnchorRequest
from app.schemas.submissions import SubmissionCreate
from app.services.notification import IN_APP_CHANNEL, notification_history
from app.services.submission_gateway import SubmissionValidationError, validate_media, validate_public_url
from app.workers.notification_tasks import process_notification_outbox


def test_ssrf_rejects_private_and_mixed_dns_answers():
    with pytest.raises(SubmissionValidationError, match="not public"):
        validate_public_url("https://example.test/path", resolver=lambda _host, _port: ["203.0.113.10", "127.0.0.1"])


def test_mime_spoofing_is_rejected_by_magic_bytes():
    body = SubmissionCreate.model_validate({
        "type": "image",
        "filename": "claim.png",
        "media_type": "image/png",
        "content_base64": base64.b64encode(b"%PDF-1.7\nprivate").decode(),
    })
    with pytest.raises(SubmissionValidationError, match="image"):
        validate_media(body, 1024)


def test_anchor_contract_cannot_carry_pii():
    request = AnchorRequest(
        report_id=uuid.uuid4(),
        report_version_id=uuid.uuid4(),
        version=1,
        canonical_hash="a" * 64,
    )
    assert set(request.payload()) == {"report_id", "report_version_id", "version", "canonical_hash"}
    with pytest.raises(TypeError):
        AnchorRequest(
            report_id=uuid.uuid4(), report_version_id=uuid.uuid4(), version=1,
            canonical_hash="a" * 64, user_email="private@example.test",
        )


def test_notification_task_has_bounded_retry_and_rate_limit():
    assert process_notification_outbox.rate_limit == "60/m"
    assert process_notification_outbox.max_retries == 3
    assert IN_APP_CHANNEL == "in_app"


def test_notification_history_is_owner_scoped_against_bola():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[User.__table__, NotificationDelivery.__table__])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        owner = User(external_subject="owner", role="public_user", status="active")
        other = User(external_subject="other", role="public_user", status="active")
        db.add_all([owner, other])
        db.flush()
        db.add_all([
            NotificationDelivery(
                user_id=owner.id, report_id=uuid.uuid4(), channel="in_app", status="sent"
            ),
            NotificationDelivery(
                user_id=other.id, report_id=uuid.uuid4(), channel="in_app", status="sent"
            ),
        ])
        db.commit()
    with sessions() as db:
        history = notification_history(
            db, Principal(subject="owner", role=Role.PUBLIC_USER)
        )
        assert len(history) == 1
        assert history[0]["report_id"] != str(
            db.query(NotificationDelivery).join(User).filter(User.external_subject == "other").one().report_id
        )
    engine.dispose()


def test_structured_log_does_not_add_exception_arguments_or_secrets():
    record = logging.LogRecord(
        name="security-test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="Outbox processing failed",
        args=(),
        exc_info=None,
    )
    rendered = JSONFormatter().format(record)
    assert "Outbox processing failed" in rendered
    assert "private@example.test" not in rendered
    assert "token=" not in rendered
