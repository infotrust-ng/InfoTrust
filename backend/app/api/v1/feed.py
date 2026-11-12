"""Incremental public report feed."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.services.report_publication import PublicationError, feed_page

router = APIRouter(prefix="/feed", tags=["feed"])


@router.get("")
def feed(request: Request, db: Annotated[Session, Depends(get_db)],
         cursor: str | None = None, limit: int = Query(20, ge=1, le=50),
         updated_since: datetime | None = None, topic: str | None = None,
         location: str | None = None):
    if updated_since is not None and updated_since.tzinfo is None:
        raise HTTPException(status_code=422, detail="updated_since must include a timezone")
    try:
        result = feed_page(db, cursor=cursor, limit=limit, updated_since=updated_since,
                           topic=topic, location=location)
    except PublicationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}
