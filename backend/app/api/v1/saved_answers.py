"""Public checks for answers that a person keeps on their own device. No question is received here."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.rate_limit import RateLimitedRoute, rate_limit
from app.services import saved_answers

router = APIRouter(prefix="/saved-answers", tags=["saved-answers"], route_class=RateLimitedRoute,
                   dependencies=[Depends(rate_limit("saved"))])
Database = Annotated[Session, Depends(get_db)]


class SourcesToCheck(BaseModel):
    evidence_ids: list[uuid.UUID] = Field(max_length=500)


def _envelope(request: Request, data: dict) -> dict:
    return {"data": data, "request_id": getattr(request.state, "request_id", None) or str(uuid.uuid4())}


@router.post("/check")
def check_sources(body: SourcesToCheck, request: Request, db: Database):
    """Which of these sources are no longer in use, and when the approved sources last changed."""
    now = datetime.now(timezone.utc)
    return _envelope(request, {"gone": saved_answers.gone(db, body.evidence_ids, now),
                               "changed_at": saved_answers.changed_at(db), "now": now})


@router.get("/common")
def common(request: Request, db: Database):
    """Common answers from approved pages, for use without the internet."""
    return _envelope(request, {"answers": saved_answers.common_answers(db, datetime.now(timezone.utc))})
