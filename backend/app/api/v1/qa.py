"""Public grounded question answering endpoint backed by verified official evidence."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import Settings, get_settings
from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.qa import MockQAProvider, create_gemini_qa_provider
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import QuestionInput, QAResponse
from app.schemas.common import DataEnvelope
from app.services.qa_retrieval import retrieve_qa_evidence

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/qa", tags=["qa"])
Database = Annotated[Session, Depends(get_db)]
AppConfig = Annotated[Settings, Depends(get_settings)]


class AskQuestionInput(BaseModel):
    text: str = Field(min_length=3, max_length=1000)
    selected_language: Literal["en", "pcm", "ha", "yo", "ig"] | None = None
    entered_by: Literal["keyboard", "voice"] = "keyboard"
    transcript_confirmed: bool | None = True


def get_qa_pipeline(settings: Settings) -> QuestionAnsweringPipeline:
    api_key = settings.gemini_api_key.strip()
    if api_key:
        cfg = GeminiConfig(
            api_key=api_key,
            model=settings.gemini_model,
        )
        provider = create_gemini_qa_provider(cfg)
        return QuestionAnsweringPipeline(provider, allow_mock=False)

    if settings.app_env != "production" and settings.ai_mock_mode:
        provider = MockQAProvider()
        return QuestionAnsweringPipeline(provider, allow_mock=True)

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Grounded question answering provider is not configured",
    )


@router.post("/ask", response_model=DataEnvelope[dict])
def ask_question(
    body: AskQuestionInput,
    request: Request,
    db: Database,
    settings: AppConfig,
):
    """Answer citizen election queries strictly grounded in approved official sources and published reports."""
    correlation_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    transcript_confirmed = body.transcript_confirmed if body.entered_by == "voice" else None
    question = QuestionInput(
        question_id=uuid.uuid4(),
        text=body.text,
        selected_language=body.selected_language,
        entered_by=body.entered_by,
        transcript_confirmed=transcript_confirmed,
        asked_at=datetime.now(timezone.utc),
        correlation_id=correlation_id,
    )

    pipeline = get_qa_pipeline(settings)
    plan = pipeline.prepare(question)

    evidence = []
    if plan.status == "ready" and plan.retrieval is not None:
        evidence = retrieve_qa_evidence(db, plan.retrieval)

    response: QAResponse = pipeline.answer(plan, evidence)
    return {"data": response.model_dump(mode="json"), "request_id": correlation_id}
