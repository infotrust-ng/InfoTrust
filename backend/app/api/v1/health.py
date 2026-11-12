from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.schemas.common import DataEnvelope


router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=DataEnvelope[dict[str, str]])
def live(request: Request):
    return {"data": {"status": "ok"}, "request_id": request.state.request_id}


@router.get("/ready", response_model=DataEnvelope[dict[str, str]])
def ready(request: Request, db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"data": {"status": "ready"}, "request_id": request.state.request_id}
