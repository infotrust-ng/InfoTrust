"""Reviewer-only claim queue, detail and decisions."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.security import Principal, Role
from app.schemas.reports import CorrectionInput, DecisionInput
from app.services.report_publication import (
    PublicationError,
    claim_detail,
    decide,
    propose_correction,
    review_queue,
    unextracted_submission_queue,
)

router = APIRouter(prefix="/review", tags=["review"])
Reviewer = Annotated[Principal, Depends(require_roles(Role.REVIEWER, Role.ADMIN))]
Database = Annotated[Session, Depends(get_db)]


@router.get("/queue")
def queue(request: Request, principal: Reviewer, db: Database, limit: int = Query(20, ge=1, le=50)):
    return {"data": review_queue(db, limit), "request_id": request.state.request_id}


@router.get("/unextracted")
def unextracted_queue(request: Request, principal: Reviewer, db: Database, limit: int = Query(20, ge=1, le=50)):
    return {"data": unextracted_submission_queue(db, limit), "request_id": request.state.request_id}


@router.get("/claims/{claim_id}")
def detail(claim_id: uuid.UUID, request: Request, principal: Reviewer, db: Database):
    try:
        result = claim_detail(db, claim_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.post("/claims/{claim_id}/corrections", status_code=201)
def correction(claim_id: uuid.UUID, body: CorrectionInput, request: Request,
               principal: Reviewer, db: Database):
    try:
        result = propose_correction(db, claim_id, principal, request.state.request_id,
                                    body.label, body.summary, body.uncertainty, body.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.post("/assessments/{assessment_id}/decision")
def decision(assessment_id: uuid.UUID, body: DecisionInput, request: Request,
             principal: Reviewer, db: Database):
    try:
        result = decide(db, assessment_id, body.decision, principal,
                        request.state.request_id, body.reason, body.final_label)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}
