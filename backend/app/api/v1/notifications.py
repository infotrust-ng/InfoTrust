"""Owner-scoped in-app notification history."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import current_principal, get_db
from app.core.security import Principal
from app.schemas.common import DataEnvelope
from app.schemas.notifications import NotificationHistoryItem
from app.services.accounts import AccountInactive
from app.services.notification import NotificationError, notification_history


router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=DataEnvelope[list[NotificationHistoryItem]])
def get_notifications(
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """Return only the authenticated user's notification delivery records."""

    try:
        items = notification_history(db, principal, limit=limit)
    except AccountInactive as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except NotificationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": items, "request_id": request.state.request_id}
