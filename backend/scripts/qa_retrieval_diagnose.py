#!/usr/bin/env python3
"""Read-only diagnostic for grounded-QA retrieval (no Gemini call, no writes).

Run where DATABASE_URL is available (for example a Render shell or a local copy
with a read-only database role):

    cd backend && python scripts/qa_retrieval_diagnose.py

It prints the migration revision, the five schema objects retrieval depends on,
approved-source/document counts, and one retrieval + gate decision. Secrets are
never printed; exception text is reduced to type/SQLSTATE.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.api.v1.health import expected_schema_head
from app.core.config import get_settings
from app.modules.ai.qa_schemas import RetrievalQuery, RetrievalRequest
from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import _is_timeout, _sqlstate
from app.services.query_analysis import analyze_question


def main() -> int:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        try:
            revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        except Exception as exc:  # noqa: BLE001
            print({"alembic_version": None, "error_type": type(exc).__name__, "sqlstate": _sqlstate(exc)})
            return 2
        print({"alembic_version": revision, "expected_head": expected_schema_head()})

        checks = {
            "document_supersessions": "SELECT to_regclass('public.document_supersessions')",
            "documents.replacement_only": "SELECT 1 FROM information_schema.columns WHERE table_name='documents' AND column_name='replacement_only'",
            "documents.effective_from": "SELECT 1 FROM information_schema.columns WHERE table_name='documents' AND column_name='effective_from'",
            "documents.reviewed_at": "SELECT 1 FROM information_schema.columns WHERE table_name='documents' AND column_name='reviewed_at'",
            "ix_documents_qa_fts": "SELECT 1 FROM pg_indexes WHERE indexname='ix_documents_qa_fts'",
        }
        for name, sql in checks.items():
            try:
                print({"check": name, "value": db.execute(text(sql)).scalar()})
            except Exception as exc:  # noqa: BLE001
                print({"check": name, "error_type": type(exc).__name__, "sqlstate": _sqlstate(exc)})

        for name, sql in {
            "sources_enabled_approved": "SELECT count(*) FROM sources WHERE is_enabled AND approved_at IS NOT NULL",
            "documents_public_reviewed": "SELECT count(*) FROM documents WHERE is_public AND reviewed_at IS NOT NULL",
            "documents_reviewed_by": "SELECT count(*) FROM documents WHERE is_public AND reviewed_at IS NOT NULL AND reviewed_by IS NOT NULL",
        }.items():
            try:
                print({name: db.execute(text(sql)).scalar()})
            except Exception as exc:  # noqa: BLE001
                print({name: None, "error_type": type(exc).__name__, "sqlstate": _sqlstate(exc)})

        question = "How does voter accreditation work in Nigeria?"
        asked = datetime.now(timezone.utc)
        analysis = analyze_question(question, asked_at=asked)
        request = RetrievalRequest(
            question_id=uuid.uuid4(),
            queries=[RetrievalQuery(text=question, language="en", origin="original_question")],
            scopes=["official_source", "published_report"],
            as_of=asked,
        )
        try:
            from app.services.qa_retrieval import retrieve_qa_evidence_resilient

            items = retrieve_qa_evidence_resilient(
                db, request, timeout_ms=settings.retrieval_timeout_ms,
                max_attempts=settings.retrieval_max_attempts,
                candidate_limit=settings.retrieval_candidate_limit, analysis=analysis,
            )
            selected = select_evidence(items, analysis)
            print({
                "retrieval": "ok",
                "candidates": len(items),
                "evidence_ids": [str(item.evidence_id) for item in items[:10]],
                "titles": [item.title for item in items[:5]],
                "gate_sufficient": selected.sufficient,
                "gate_reasons": list(selected.reasons)[:8],
                "selected": len(selected.selected),
            })
        except Exception as exc:  # noqa: BLE001
            print({
                "retrieval": "failed",
                "error_type": type(exc).__name__,
                "sqlstate": _sqlstate(exc),
                "is_timeout": _is_timeout(exc),
            })
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
