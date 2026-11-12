"""Public version history and reviewer-controlled publication."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.security import Principal, Role
from app.schemas.reports import PublishInput
from app.services.report_publication import (
    PublicationError, get_public_report, get_public_versions, publish,
)

router = APIRouter(prefix="/reports", tags=["reports"])
Database = Annotated[Session, Depends(get_db)]


@router.get("/{report_id}")
def report(report_id: uuid.UUID, request: Request, db: Database):
    try:
        result = get_public_report(db, report_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.get("/{report_id}/versions")
def versions(report_id: uuid.UUID, request: Request, db: Database):
    try:
        result = get_public_versions(db, report_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.post("/{report_id}/publish")
def publish_report(report_id: uuid.UUID, body: PublishInput, request: Request,
                   principal: Annotated[Principal, Depends(require_roles(Role.REVIEWER, Role.ADMIN))],
                   db: Database):
    try:
        result = publish(db, report_id, principal, request.state.request_id, body.change_reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}
