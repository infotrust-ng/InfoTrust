import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.security import Principal, Role
from app.db.models import Source, User
from app.schemas.sources import SourceCreate, SourcePatch, SourceRead
from app.services.accounts import AccountInactive, ensure_active
from app.services.source_registry import create_source, list_sources, patch_source, seed_starter_sources
from app.workers.crawl_tasks import crawl_source_task


router = APIRouter(tags=["sources"])
logger = logging.getLogger(__name__)


def active_admin(
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_roles(Role.ADMIN)),
) -> Principal:
    """An administrator whose local account has not been disabled.

    The token decides the role; the database decides whether the operator has
    since disabled the account. Both must agree before any admin action runs.
    """
    user = db.scalar(select(User).where(User.external_subject == principal.subject))
    try:
        ensure_active(user)
    except AccountInactive as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    return principal


Admin = Annotated[Principal, Depends(active_admin)]


@router.get("/sources")
def public_sources(request: Request, db: Session = Depends(get_db)):
    return {"data": [SourceRead.model_validate(source).model_dump(mode="json") for source in list_sources(db)], "request_id": request.state.request_id}


@router.get("/admin/sources")
def admin_sources(request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    return {"data": [SourceRead.model_validate(source).model_dump(mode="json") for source in list_sources(db, include_disabled=True)], "request_id": request.state.request_id}


@router.post("/admin/sources", status_code=201)
def add_source(payload: SourceCreate, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    try:
        source = create_source(db, payload, principal)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Source URL is already registered") from exc
    return {"data": SourceRead.model_validate(source).model_dump(mode="json"), "request_id": request.state.request_id}


@router.post("/admin/sources/seed")
def seed_sources(request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    sources = seed_starter_sources(db, principal)
    return {"data": [SourceRead.model_validate(source).model_dump(mode="json") for source in sources], "request_id": request.state.request_id}


@router.get("/admin/sources/{source_id}")
def admin_source_detail(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    return {"data": SourceRead.model_validate(source).model_dump(mode="json"), "request_id": request.state.request_id}


@router.patch("/admin/sources/{source_id}")
def update_source(source_id: uuid.UUID, payload: SourcePatch, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    try:
        source = patch_source(db, source, payload, principal)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid source update") from exc
    return {"data": SourceRead.model_validate(source).model_dump(mode="json"), "request_id": request.state.request_id}


@router.delete("/admin/sources/{source_id}")
def disable_source(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    source = patch_source(db, source, SourcePatch(is_enabled=False), principal)
    return {"data": {"id": str(source.id), "status": "disabled"}, "request_id": request.state.request_id}


@router.post("/admin/sources/{source_id}/crawl", status_code=status.HTTP_202_ACCEPTED)
def trigger_crawl(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(active_admin)):
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    if not source.is_enabled or source.approved_at is None:
        raise HTTPException(status_code=409, detail="Source is not approved and enabled")
    try:
        # Fail sooner: default retries hold the request for ~20 s when Redis is
        # down. The outcome is recorded on the source, so no Celery result is kept.
        crawl_source_task.apply_async(args=[str(source_id)], retry=False, ignore_result=True)
    except (OperationalError, RedisError, OSError) as exc:
        logger.error("crawl could not be queued for source %s: %s", source_id, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Crawl queue is unavailable. No crawl was started; check that Redis is running.",
        ) from exc
    return {"data": {"id": str(source_id), "status": "queued", "status_url": f"/api/v1/admin/sources/{source_id}"}, "request_id": request.state.request_id}
