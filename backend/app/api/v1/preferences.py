"""Authenticated notification preference updates."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.dependencies import current_principal, get_db
from app.core.security import Principal
from app.schemas.common import DataEnvelope
from app.schemas.notifications import NotificationPreference, NotificationPreferencesUpdate
from app.services.notification import NotificationError, update_preferences


router = APIRouter(prefix="/preferences", tags=["notifications"])


@router.put("/notifications", response_model=DataEnvelope[list[NotificationPreference]])
def put_notification_preferences(
    body: NotificationPreferencesUpdate,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(get_db)],
):
    """Upsert in-app topic/location preferences for the authenticated user."""

    try:
        preferences = update_preferences(db, principal, body.subscriptions)
    except NotificationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": preferences, "request_id": request.state.request_id}
