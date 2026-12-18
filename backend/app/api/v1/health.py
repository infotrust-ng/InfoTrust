import os
import re
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.schemas.common import DataEnvelope


router = APIRouter(prefix="/health", tags=["health"])

# Hosts set these automatically (Render: RENDER_GIT_COMMIT, Railway:
# RAILWAY_GIT_COMMIT_SHA); GIT_COMMIT covers a plain Docker build. Reporting the
# deployed commit lets anyone confirm whether production runs the latest code.
_COMMIT_ENV = ("RENDER_GIT_COMMIT", "RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT")
_COMMIT = re.compile(r"[0-9a-f]{7,40}")


def deployed_commit() -> str:
    for name in _COMMIT_ENV:
        value = os.environ.get(name, "").strip().lower()
        if _COMMIT.fullmatch(value):
            return value
    return "unknown"


def expected_schema_head() -> str | None:
    """Head revision from the migration scripts shipped with this image.

    Returns None when the scripts are unavailable (for example a minimal test
    environment); readiness then keeps the legacy "alembic_version exists" check.
    """
    try:
        config = Config(str(Path(__file__).resolve().parents[3] / "alembic.ini"))
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[3] / "migrations"))
        return ScriptDirectory.from_config(config).get_current_head()
    except Exception:  # noqa: BLE001 - never break readiness on a missing script dir
        return None


@router.get("/live", response_model=DataEnvelope[dict[str, str]])
def live(request: Request):
    return {"data": {"status": "ok", "commit": deployed_commit()}, "request_id": request.state.request_id}


@router.get("/ready", response_model=DataEnvelope[dict[str, str]])
def ready(request: Request, db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    try:
        row = db.execute(text("SELECT version_num FROM alembic_version")).fetchone()
    except Exception as exc:
        # A reachable database with no (or behind) schema must not report ready:
        # that is exactly the compose/Render failure mode where the API starts
        # before migrations run.
        raise HTTPException(status_code=503, detail="Database schema is not migrated") from exc
    current = str(row[0]) if row is not None and row[0] is not None else None
    head = expected_schema_head()
    if current is None:
        raise HTTPException(status_code=503, detail="Database schema is not migrated")
    if head is not None and current != head:
        # Being behind head silently breaks queries that depend on newer columns
        # (for example grounded retrieval after 0003); readiness must say so.
        raise HTTPException(
            status_code=503,
            detail=f"Database schema is behind: revision {current}, expected {head}. Run alembic upgrade head.",
        )
    return {"data": {"status": "ready"}, "request_id": request.state.request_id}


@router.get("/corpus", response_model=DataEnvelope[dict[str, int]])
def corpus_readiness(request: Request, db: Session = Depends(get_db)):
    """Operator-facing corpus state; an empty corpus is valid but not answerable."""
    try:
        data = {
            "approved_sources": int(db.execute(text(
                "SELECT count(*) FROM sources WHERE is_enabled = true AND approved_at IS NOT NULL"
            )).scalar_one()),
            "approved_documents": int(db.execute(text(
                "SELECT count(*) FROM documents WHERE is_public = true AND reviewed_at IS NOT NULL"
            )).scalar_one()),
            "published_reports": int(db.execute(text(
                "SELECT count(*) FROM reports WHERE publication_status = 'published'"
            )).scalar_one()),
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Corpus readiness unavailable") from exc
    return {"data": data, "request_id": request.state.request_id}
