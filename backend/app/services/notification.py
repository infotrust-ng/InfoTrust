"""User preferences and idempotent in-app notification delivery."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.security import Principal
from app.db.models import (
    Claim,
    NotificationDelivery,
    NotificationSubscription,
    OutboxEvent,
    Report,
    ReportVersion,
    User,
)
from app.schemas.notifications import NotificationPreferenceInput


IN_APP_CHANNEL = "in_app"
NOTIFICATION_RATE_LIMIT = timedelta(minutes=5)


class NotificationError(ValueError):
    """Raised when a preference or outbox event cannot be processed safely."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _user(db: Session, principal: Principal, *, create: bool) -> User | None:
    statement = select(User).where(User.external_subject == principal.subject)
    if create:
        statement = statement.with_for_update()
    user = db.scalar(statement)
    if user is None and create:
        user = User(
            external_subject=principal.subject,
            display_name=None,
            role=principal.role.value,
            status="active",
        )
        db.add(user)
        db.flush()
    if user is not None and user.status != "active":
        raise NotificationError("User account is inactive")
    if user is not None and user.role != principal.role.value:
        user.role = principal.role.value
    return user


def _preference_payload(item: NotificationSubscription) -> dict[str, object]:
    return {
        "id": str(item.id),
        "topic": item.topic,
        "location_scope": item.location_scope,
        "channel": item.channel,
        "enabled": item.is_enabled,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def update_preferences(
    db: Session,
    principal: Principal,
    requested: list[NotificationPreferenceInput],
) -> list[dict[str, object]]:
    """Upsert the authenticated user's in-app topic preferences."""

    try:
        user = _user(db, principal, create=True)
        assert user is not None
        current = db.scalars(
            select(NotificationSubscription)
            .where(
                NotificationSubscription.user_id == user.id,
                NotificationSubscription.channel == IN_APP_CHANNEL,
            )
            .with_for_update()
        ).all()
        by_key = {(row.topic.casefold(), (row.location_scope or "").casefold()): row for row in current}
        for preference in requested:
            key = (preference.topic.casefold(), (preference.location_scope or "").casefold())
            row = by_key.get(key)
            if row is None:
                row = NotificationSubscription(
                    user_id=user.id,
                    topic=preference.topic,
                    location_scope=preference.location_scope,
                    channel=IN_APP_CHANNEL,
                    is_enabled=preference.enabled,
                )
                db.add(row)
                current.append(row)
                by_key[key] = row
            else:
                row.topic = preference.topic
                row.location_scope = preference.location_scope
                row.is_enabled = preference.enabled
        db.commit()
        return [_preference_payload(row) for row in sorted(
            current, key=lambda value: (value.topic.casefold(), (value.location_scope or "").casefold())
        )]
    except Exception:
        db.rollback()
        raise


def notification_history(
    db: Session,
    principal: Principal,
    *,
    limit: int = 50,
) -> list[dict[str, object]]:
    """Return only deliveries owned by the authenticated user."""

    user = _user(db, principal, create=False)
    if user is None:
        return []
    from app.services.accounts import ensure_active

    ensure_active(user)
    rows = db.scalars(
        select(NotificationDelivery)
        .where(NotificationDelivery.user_id == user.id)
        .order_by(NotificationDelivery.created_at.desc(), NotificationDelivery.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": str(row.id),
            "report_id": str(row.report_id),
            "channel": row.channel,
            "status": row.status,
            "sent_at": row.sent_at,
            "created_at": row.created_at,
        }
        for row in rows
    ]


def _matching_subscriptions(db: Session, claim: Claim) -> list[NotificationSubscription]:
    topic = claim.topic or "general"
    return list(db.scalars(
        select(NotificationSubscription).where(
            NotificationSubscription.channel == IN_APP_CHANNEL,
            NotificationSubscription.is_enabled.is_(True),
            or_(
                NotificationSubscription.topic == "*",
                func.lower(NotificationSubscription.topic) == topic.casefold(),
            ),
            or_(
                NotificationSubscription.location_scope.is_(None),
                func.lower(NotificationSubscription.location_scope)
                == (claim.location_scope.casefold() if claim.location_scope else None),
            ),
        )
    ).all())


def process_notification_event(
    db: Session,
    event_id: uuid.UUID,
    *,
    now: datetime | None = None,
    rate_limit: timedelta = NOTIFICATION_RATE_LIMIT,
) -> dict[str, object]:
    """Consume one ``notification.requested`` event exactly once logically."""

    moment = now or _utcnow()
    try:
        event = db.scalar(select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update())
        if event is None:
            raise LookupError("Outbox event not found")
        if event.event_type != "notification.requested" or event.aggregate_type != "report_version":
            raise NotificationError("Unsupported notification event")
        if event.published_at is not None:
            return {"event_id": str(event.id), "status": "already_processed", "deliveries": 0}

        version = db.get(ReportVersion, event.aggregate_id)
        if version is None:
            raise NotificationError("Report version not found")
        report = db.get(Report, version.report_id)
        claim = db.get(Claim, report.claim_id) if report is not None else None
        if report is None or claim is None or report.publication_status != "published":
            raise NotificationError("Notification target is not a published report")

        created = 0
        seen_users: set[uuid.UUID] = set()
        message_key = f"in-app:{version.id}"
        for subscription in _matching_subscriptions(db, claim):
            if subscription.user_id in seen_users:
                continue
            seen_users.add(subscription.user_id)
            existing = db.scalar(select(NotificationDelivery.id).where(
                NotificationDelivery.user_id == subscription.user_id,
                NotificationDelivery.channel == IN_APP_CHANNEL,
                NotificationDelivery.provider_message_id == message_key,
            ))
            if existing is not None:
                continue
            recent = db.scalar(select(NotificationDelivery.id).where(
                NotificationDelivery.user_id == subscription.user_id,
                NotificationDelivery.report_id == report.id,
                NotificationDelivery.channel == IN_APP_CHANNEL,
                NotificationDelivery.status == "sent",
                NotificationDelivery.sent_at >= moment - rate_limit,
            ).limit(1))
            delivery = NotificationDelivery(
                user_id=subscription.user_id,
                report_id=report.id,
                channel=IN_APP_CHANNEL,
                status="rate_limited" if recent is not None else "sent",
                provider_message_id=message_key,
                attempt_count=1,
                last_error_code="RATE_LIMITED" if recent is not None else None,
                sent_at=None if recent is not None else moment,
            )
            db.add(delivery)
            created += 1

        event.attempt_count += 1
        event.last_error = None
        event.published_at = moment
        db.commit()
        return {"event_id": str(event.id), "status": "processed", "deliveries": created}
    except Exception:
        db.rollback()
        raise


def record_outbox_failure(db: Session, event_id: uuid.UUID, code: str) -> None:
    """Record a bounded, sanitised failure without persisting exception text."""

    event = db.scalar(select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update())
    if event is None or event.published_at is not None:
        return
    event.attempt_count += 1
    event.last_error = code[:64]
    db.commit()
