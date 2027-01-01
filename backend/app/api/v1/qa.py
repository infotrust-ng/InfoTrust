"""Public grounded question answering endpoint backed by verified official evidence."""

from __future__ import annotations

import logging
import uuid
from contextlib import nullcontext
from time import perf_counter
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimitedRoute, provider_slot, rate_limit
from app.core.security import Role
from app.db.models import RetrievalCandidate, RetrievalRun
from app.modules.ai.awaited_result import WHEN_IS_IT, asks_who_won
from app.modules.ai.chambers import AS_NATIONAL_ASSEMBLY, asks_chamber_date
from app.modules.ai.config import GeminiConfig
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.local_answer import local_wording
from app.modules.ai.providers.groq import BackupLanguageProvider, BackupQAProvider, GroqConfig, GroqProvider
from app.modules.ai.providers.language import GeminiLanguageProvider
from app.modules.ai.providers.qa import MockQAProvider, create_gemini_qa_provider
from app.modules.ai.providers.promptly import SLOW_TEXT, SecondChanceLanguage, SecondChanceTranslation
from app.modules.ai.providers.translation import GeminiTranslationProvider
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.follow_up import MAX_EARLIER, without_link
from app.modules.ai.qa_schemas import (
    ClarificationPrompt, DisplayBlock, EarlierQuestion, PlainText, QAResponse, QuestionInput, QuestionPlan,
)
from app.modules.ai.prepared_texts import PREPARED, check
from app.modules.ai.qa_validation import clarification
from app.modules.ai.question_match import Match, match_question
from app.modules.ai.spoken_answer import UNDATED_GUIDANCE
from app.modules.ai.translation import TranslationPipeline
from app.schemas.common import DataEnvelope
from app.services.answer_cache import answer_cache, answer_key, same_question_key
from app.services.document_lifecycle import record_conflict
from app.services.embeddings import embed_query, embedding_configured
from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import (
    RetrievalTimeout,
    RetrievalUnavailable,
    retrieve_qa_evidence_resilient,
)
from app.services.qa_observability import record_retrieval_run
from app.modules.ai.turns import check_reply, turn_type
from app.services.contest_names import read_contest_names
from app.services.query_analysis import analyze_question
from app.services.temporal_query import LAGOS
from app.services.prepared_answers import prepared_answer
from app.services.voice import bind_speech, speech_binding

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/qa", tags=["qa"], route_class=RateLimitedRoute)
Database = Annotated[Session, Depends(get_db)]
AppConfig = Annotated[Settings, Depends(get_settings)]


class AskQuestionInput(BaseModel):
    text: str = Field(min_length=3, max_length=1000)
    selected_language: Literal["en", "pcm", "ha", "yo", "ig"] | None = None
    entered_by: Literal["keyboard", "voice"] = "keyboard"
    transcript_confirmed: bool | None = True
    # Earlier questions in this conversation, oldest first. Kept by the browser, used
    # only to complete a follow-up, and never stored or logged here.
    earlier_questions: list[EarlierQuestion] = Field(default_factory=list, max_length=MAX_EARLIER)


class QAProviderNotConfigured(Exception):
    """No grounded-answering provider is configured for this deployment."""


def get_qa_pipeline(settings: Settings) -> QuestionAnsweringPipeline:
    api_key = settings.gemini_api_key.strip()
    if api_key:
        cfg = GeminiConfig(
            api_key=api_key,
            model=settings.gemini_model,
        )
        groq_key = settings.groq_api_key.strip()
        # With a backup, one quick retry is enough before switching provider.
        provider = create_gemini_qa_provider(
            cfg, slow_after=SLOW_TEXT, **({"max_attempts": 2} if groq_key else {}))
        language_provider = SecondChanceLanguage(GeminiLanguageProvider(cfg))
        if groq_key:
            backup = GroqProvider(GroqConfig(api_key=groq_key, model=settings.groq_model))
            provider = BackupQAProvider(provider, backup)
            language_provider = BackupLanguageProvider(language_provider, backup)
        # The same bounded Gemini transport powers question understanding,
        # language detection and answer translation. A language/translation
        # provider failure is handled by the QA pipeline as a typed outcome;
        # it must never become evidence sufficiency or a silent English answer.
        language_pipeline = LanguagePipeline(language_provider)
        translation_pipeline = TranslationPipeline(
            SecondChanceTranslation(GeminiTranslationProvider(cfg)),
            language_pipeline,
        )
        return QuestionAnsweringPipeline(
            provider,
            language_pipeline=language_pipeline,
            translation_pipeline=translation_pipeline,
            allow_mock=False,
            skip_detection_for_plain_english=True,
        )

    if settings.app_env != "production" and settings.ai_mock_mode:
        provider = MockQAProvider()
        return QuestionAnsweringPipeline(provider, allow_mock=True)

    raise QAProviderNotConfigured("Grounded question answering provider is not configured")


def qa_available(settings: Settings) -> bool:
    return bool(settings.gemini_api_key.strip()) or (
        settings.app_env != "production" and settings.ai_mock_mode
    )


@router.get("/status")
def qa_status(request: Request, settings: AppConfig):
    """Public capability check: can this deployment answer grounded questions?

    The UI asks once on load so a missing provider is an explained state rather
    than a failed request after the citizen has already typed a question.
    """
    data: dict = {
        "available": qa_available(settings),
        "provider": (
            "gemini" if settings.gemini_api_key.strip()
            else ("mock" if settings.app_env != "production" and settings.ai_mock_mode else None)
        ),
        "model": settings.gemini_model if settings.gemini_api_key.strip() else None,
        "backup": "groq" if settings.gemini_api_key.strip() and settings.groq_api_key.strip() else None,
        "code": None,
        "message": None,
        "retrieval": {"available": True, "approved_sources_only": True},
    }
    if not data["available"]:
        data["code"] = "QA_NOT_CONFIGURED"
        data["message"] = (
            "Grounded question answering is not configured on this deployment. "
            "Approved-source search and published reports still work."
        )
    return {"data": data, "request_id": getattr(request.state, "request_id", None) or str(uuid.uuid4())}


def _run_summary(run: RetrievalRun) -> dict:
    return {
        "id": str(run.id),
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "correlation_id": run.correlation_id,
        "question_id": str(run.question_id) if run.question_id else None,
        "question_hash": run.question_hash,
        "question_text": run.question_text,
        "language": run.language,
        "outcome": run.outcome,
        "retriever": run.retriever,
        "candidate_count": run.candidate_count,
        "selected_count": run.selected_count,
        "retrieval_ms": run.retrieval_ms,
        "selection_ms": run.selection_ms,
        "error_code": run.error_code,
    }


@router.get("/runs")
def list_qa_runs(
    request: Request,
    db: Database,
    _principal=Depends(require_roles(Role.REVIEWER, Role.ADMIN)),
    limit: int = Query(default=20, ge=1, le=100),
):
    """Reviewer/admin view of recent retrieval runs (no evidence excerpts)."""
    runs = db.scalars(
        select(RetrievalRun).order_by(RetrievalRun.created_at.desc()).limit(limit)
    ).all()
    return {
        "data": {"items": [_run_summary(run) for run in runs]},
        "request_id": getattr(request.state, "request_id", None) or str(uuid.uuid4()),
    }


@router.get("/runs/{run_id}")
def get_qa_run(
    run_id: uuid.UUID,
    request: Request,
    db: Database,
    _principal=Depends(require_roles(Role.REVIEWER, Role.ADMIN)),
):
    """Return the ranking/gate decision trail for one QA answer."""
    run = db.get(RetrievalRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Retrieval run not found")
    candidates = db.scalars(
        select(RetrievalCandidate)
        .where(RetrievalCandidate.run_id == run.id)
        .order_by(RetrievalCandidate.rank)
    ).all()
    data = _run_summary(run)
    data["diagnostics"] = run.diagnostics_json
    data["config"] = run.config_json
    data["candidates"] = [
        {
            "rank": item.rank,
            "evidence_id": str(item.evidence_id),
            "kind": item.kind,
            "eligible": item.eligible,
            "selected": item.selected,
            "score": item.score,
            "scores": item.scores_json,
            "reasons": item.reasons_json,
            "metadata": item.metadata_json,
        }
        for item in candidates
    ]
    return {
        "data": data,
        "request_id": getattr(request.state, "request_id", None) or str(uuid.uuid4()),
    }


@router.post("/ask", response_model=DataEnvelope[dict], dependencies=[Depends(rate_limit("qa"))])
def ask_question(
    body: AskQuestionInput,
    request: Request,
    db: Database,
    settings: AppConfig,
):
    """Answer citizen election queries strictly grounded in approved official sources and published reports."""
    try:
        # Per-client limit runs first (dependency); then a bounded, process-wide
        # provider slot covers the Gemini-backed understanding/answer path.
        return _answer_in_conversation(body, request, db, settings, lambda: provider_slot(settings))
    except QAProviderNotConfigured:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": {
                    "code": "QA_NOT_CONFIGURED",
                    "message": "Grounded question answering provider is not configured",
                    "details": None,
                },
                "request_id": getattr(request.state, "request_id", None) or str(uuid.uuid4()),
            },
        )


def answer_for_voice(
    db: Session,
    settings: Settings,
    text: str,
    *,
    language: Literal["en", "pcm", "ha", "yo", "ig"] | None = None,
    correlation_id: str | None = None,
):
    """Run one confirmed spoken question through the same grounded pipeline.

    Used by the ElevenLabs agent's server-side RAG tool so a voice turn and a
    typed turn share retrieval, the evidence gate, policy routing and citations.
    """
    body = AskQuestionInput(
        text=text[:1000],
        selected_language=language,
        entered_by="voice",
        transcript_confirmed=True,
    )
    request = SimpleNamespace(
        state=SimpleNamespace(request_id=correlation_id or str(uuid.uuid4()))
    )
    return _answer(body, request, db, settings, nullcontext)


def _answer_in_conversation(body: AskQuestionInput, request: Request, db: Session, settings: Settings, slot):
    """Read misheard or misspelt election names correctly, keeping the voter's own words."""
    if body.entered_by == "voice":
        near = match_question(body.text, body.selected_language)
        if near is not None and not near.exact:
            return _did_you_mean(near, body, request, db, settings)
        if near is not None:
            body = body.model_copy(update={"selected_language": near.language})
    if body.selected_language not in (None, "en"):
        return _answer_turn(body, request, db, settings, slot)  # those names are English mishearings
    read = body.model_copy(update={
        "text": read_contest_names(body.text),
        "earlier_questions": [e.model_copy(update={"question": read_contest_names(e.question)})
                              for e in body.earlier_questions],
    })
    result = _answer_turn(read, request, db, settings, slot)
    if read.text != body.text and isinstance(result, dict):
        # "governmental election" was heard; the answer is for the governorship election.
        result["data"]["original_question"] = body.text
        if not result["data"].get("understood_as"):
            result["data"]["understood_as"] = read.text
    return result


def _did_you_mean(near: Match, body: AskQuestionInput, request: Request, db: Session, settings: Settings):
    """Almost one of the prepared questions: ask whether it was meant. Nothing is looked up or answered.

    After a yes, the client asks ``did_you_mean.question``, which is then an exact match.
    """
    pipeline = get_qa_pipeline(settings)
    correlation_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    question = QuestionInput(
        question_id=uuid.uuid4(), text=body.text, selected_language=near.language, entered_by="voice",
        transcript_confirmed=body.transcript_confirmed, asked_at=datetime.now(timezone.utc), correlation_id=correlation_id)
    response = pipeline.answer(QuestionPlan(
        question=question, status="needs_clarification", language=near.language, language_source="user_selected",
        high_impact=False, codes=[], provider=pipeline.provider.provider, model=pipeline.provider.model,
        mock=pipeline.uses_mock, understanding=None, retrieval=None,
        clarifications=[clarification("did_you_mean", PREPARED[near.name].ask["en"][0])]), [])
    record_retrieval_run(
        db, settings=settings, correlation_id=correlation_id, question_id=question.question_id, question_text=body.text,
        language=near.language, outcome=response.outcome, candidates=[], selection=None, retriever="did_you_mean",
        response_diagnostics=response.diagnostics)
    words = check(near.name, near.language)
    data = response.model_dump(mode="json") | {
        "speech": bind_speech(words, near.language, settings),
        "local": local_wording(response) | {"clarifications": [words], "answer": words},
        "did_you_mean": {"question": near.question, "language": near.language}}
    return {"data": data, "request_id": correlation_id}


def _answer_turn(body: AskQuestionInput, request: Request, db: Session, settings: Settings, slot):
    """Fit the first words to the kind of turn. The facts still come from the checked answer.

    "Tell me more" answers the last question again and reads all of it. "You sure it's
    February 6th?" is answered as asked, then code compares the person's date with the
    one date in the checked answer: "Yes, that's right." or "No, not 13 February."
    """
    kind = turn_type(body.text)
    if kind == "more" and body.earlier_questions:
        last = body.earlier_questions[-1].question
        result = _answer_follow_up(
            body.model_copy(update={"text": last, "earlier_questions": body.earlier_questions[:-1]}),
            request, db, settings, slot)
        if isinstance(result, dict):
            data = result["data"]
            data.update(original_question=body.text, understood_as=last, turn={"type": "more"})
            if (data.get("speech") or {}).get("language") == "en" and body.entered_by == "voice":
                whole = " ".join(block["text"]["text"] for block in data.get("display", []))
                data["speech"] = bind_speech(whole, data["speech"]["language"], settings) or data["speech"]
        return result
    result = _answer_follow_up(body, request, db, settings, slot)
    if kind != "check" or not isinstance(result, dict):
        return result
    data = result["data"]
    if data.get("outcome") not in ("answered", "partially_answered") or data.get("local"):
        return result  # "Yes, that's right." is English; never put it before another language
    reply = check_reply(body.text, [item["text"]["text"] for item in data.get("statements", [])])
    if reply is None:
        return result
    verdict, lead = reply
    data["turn"] = {"type": "check", "verdict": verdict}
    data["headline"] = {**data["headline"], "text": lead}
    for block in data.get("display", []):
        if block["role"] == "headline":
            block["text"] = {**block["text"], "text": lead}
            break
    if data.get("speech"):
        spoken = f"{lead} {data['speech']['text']}"
        data["speech"] = bind_speech(spoken, data["speech"]["language"], settings) or data["speech"]
    return result


def _answer_follow_up(body: AskQuestionInput, request: Request, db: Session, settings: Settings, slot):
    """Complete a follow-up first, so search, checks and reuse all see the whole question."""
    full = None
    english = body.selected_language in (None, "en")
    if body.earlier_questions:
        with slot():
            full = get_qa_pipeline(settings).complete_follow_up(
                body.text, body.earlier_questions, body.selected_language or "en")
    if not full and english:
        # Searching for "And who won the presidential election?" missed what the plain
        # question finds. Without a chosen language, "so" stays: it is also a Hausa word.
        plain = without_link(body.text, english=body.selected_language == "en")
        if plain != " ".join(body.text.split()) and len(plain) >= 3:
            plain = plain[:1].upper() + plain[1:]
            result = _answer(body.model_copy(update={"text": plain}), request, db, settings, slot)
            if isinstance(result, dict):
                result["data"]["original_question"] = body.text
            return result
    result = _answer(body.model_copy(update={"text": full}) if full else body, request, db, settings, slot)
    if full and isinstance(result, dict):
        result["data"].update(original_question=body.text, understood_as=full)
    return result


def _answer(body: AskQuestionInput, request: Request, db: Session, settings: Settings, slot):
    """Answer once, and reuse that answer while the approved evidence is unchanged."""
    cache = answer_cache(settings) if settings.gemini_api_key.strip() else None
    heard = body.entered_by != "voice" or bool(body.transcript_confirmed)
    key = None
    if cache is not None and heard:
        try:
            key = answer_key(db, settings, body.text, body.selected_language, datetime.now(timezone.utc))
            if not (db.new or db.dirty or db.deleted):
                db.rollback()  # do not hold a database connection while waiting for another request
        except Exception as error:  # noqa: BLE001 - reuse is optional and must never cost an answer
            logger.warning("qa.reuse.unavailable", extra={"qa": {"error_type": type(error).__name__}})
            if db is not None:
                db.rollback()
    if key is None:
        with slot():
            return _answer_question(body, request, db, settings)
    with cache.first(key) as (leading, flight):
        ready = cache.get(key) or (None if leading else flight.response)
        if ready is not None:
            return _reused(ready, body, request, db, settings)

        def remember(response: QAResponse) -> None:
            flight.response = response
            cache.put(key, response)

        with slot():
            return _answer_question(body, request, db, settings, remember=remember)


def _worded(response: QAResponse, body: AskQuestionInput, db: Session, settings: Settings) -> dict:
    """The words for this person: on the screen in their language, and to be spoken.

    Binds online speech to this exact validated answer text (see services/voice.py).
    """
    asked_aloud = body.entered_by == "voice"
    speech, local = speech_binding(response, settings, conversation=asked_aloud), local_wording(response)
    ready = None
    if asked_aloud:
        try:
            ready = prepared_answer(db, response, body.text, datetime.now(timezone.utc))
        except Exception as error:  # noqa: BLE001 - other words for an answer must never cost the answer
            logger.warning("voice.prepared.failed", extra={"voice": {"error_type": type(error).__name__}})
            db.rollback()
    if ready:
        speech = bind_speech(ready, response.original_language, settings)
        if local:
            # A person translated these words, or approved the translation.
            left_out = ("machine_translation", "translation_unavailable")
            local |= {"answer": ready, "caveats": [text for text, item in zip(local["caveats"], response.caveats, strict=True)
                                                   if item.key not in left_out]}
    return {"speech": speech, "local": local}


def _reused(ready: QAResponse, body: AskQuestionInput, request: Request, db: Session, settings: Settings):
    correlation_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    response = ready.model_copy(update={
        "question_id": uuid.uuid4(), "original_question": body.text,
        "diagnostics": ready.diagnostics.model_copy(update={"correlation_id": correlation_id}),
    })
    record_retrieval_run(
        db, settings=settings, correlation_id=correlation_id, question_id=response.question_id,
        question_text=body.text, language=response.original_language, outcome=response.outcome,
        candidates=[], selection=None, retriever="reused", response_diagnostics=response.diagnostics)
    data = response.model_dump(mode="json") | _worded(response, body, db, settings)
    return {"data": data, "request_id": correlation_id}


def _answer_question(
    body: AskQuestionInput,
    request: Request,
    db: Session,
    settings: Settings,
    remember=None,
):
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
    selection = None
    candidates = []
    retrieval_ms = None
    selection_ms = None
    retriever = "fts"
    query_embedding: list[float] | None = None

    def persist_trace(*, outcome: str, error_code: str | None = None,
                      response_diagnostics=None) -> None:
        record_retrieval_run(
            db,
            settings=settings,
            correlation_id=correlation_id,
            question_id=question.question_id,
            question_text=body.text,
            language=plan.language,
            outcome=outcome,
            candidates=candidates,
            selection=selection,
            retrieval_ms=retrieval_ms,
            selection_ms=selection_ms,
            error_code=error_code,
            response_diagnostics=response_diagnostics,
            retriever=retriever,
        )

    if plan.status == "ready" and plan.retrieval is not None:
        english_query = next(
            (query for query in plan.retrieval.queries if query.language == "en"),
            plan.retrieval.queries[0],
        )
        analysis_text = (
            plan.question.text if plan.language == "en" else english_query.text
        )
        if settings.retrieval_mode == "hybrid":
            retriever = "bm25"
            if plan.without_ai:
                pass  # the same AI service makes the embeddings; do not wait for it again
            elif embedding_configured(settings):
                query_embedding = embed_query(settings, analysis_text)
                if query_embedding is not None:
                    retriever = "hybrid"
            else:
                logger.warning(
                    "qa.retrieval.hybrid_unconfigured",
                    extra={"qa": {"correlation_id": correlation_id}},
                )
        analysis = analyze_question(
            analysis_text,
            original_text=plan.question.text,
            language=plan.language,
            intent=plan.understanding.intent if plan.understanding else None,
            topics=plan.understanding.topics if plan.understanding else (),
            entities=(
                [entity.model_dump() for entity in plan.understanding.entities]
                if plan.understanding else []
            ),
            asked_at=plan.question.asked_at,
        )
        if analysis.clock.mode == "ambiguous":
            plan = plan.model_copy(update={
                "status": "needs_clarification", "retrieval": None,
                "clarifications": [ClarificationPrompt(kind="date", prompt=PlainText(lang="en",
                    text="Which date do you mean, and are you asking what applied then or what InfoTrust knew then?"))],
            })
            response = pipeline.answer(plan, [])
            data = response.model_dump(mode="json")
            persist_trace(outcome=response.outcome, response_diagnostics=response.diagnostics)
            data |= _worded(response, body, db, settings)
            return {"data": data, "request_id": correlation_id}
        try:
            started = perf_counter()

            def search(wanted):
                found = retrieve_qa_evidence_resilient(
                    db,
                    plan.retrieval,
                    timeout_ms=settings.retrieval_timeout_ms,
                    max_attempts=settings.retrieval_max_attempts,
                    candidate_limit=settings.retrieval_candidate_limit,
                    analysis=wanted,
                    query_embedding=query_embedding,
                    hybrid=settings.retrieval_mode == "hybrid",
                )
                return found, perf_counter(), select_evidence(found, wanted)

            candidates, retrieved, selection = search(analysis)
            disagree = {"contradictory_evidence", "conflicting_fact_values"}.intersection(selection.reasons)
            if not selection.sufficient and not disagree and asks_chamber_date(analysis_text):
                # No page names the Senate or House election itself; INEC's calendar
                # gives one date for the National Assembly. The answer says which it used.
                found, at, chosen = search(analyze_question(
                    AS_NATIONAL_ASSEMBLY, original_text=plan.question.text, language=plan.language,
                    intent=analysis.intent, topics=analysis.topics, asked_at=plan.question.asked_at))
                if chosen.sufficient:
                    candidates, retrieved, selection = found, at, chosen
                    plan = plan.model_copy(update={"as_national_assembly": True})
            elif not selection.sufficient and not disagree and asks_who_won(analysis_text):
                # Before the vote no page names a winner; the date shows it is still ahead.
                found, at, chosen = search(analyze_question(
                    WHEN_IS_IT, original_text=plan.question.text, language=plan.language,
                    intent="election_schedule", topics=analysis.topics, asked_at=plan.question.asked_at))
                if chosen.sufficient:
                    candidates, retrieved, selection = found, at, chosen
                    plan = plan.model_copy(update={"result_awaited": True})
            elapsed = perf_counter()
            retrieval_ms = round((retrieved - started) * 1000, 2)
            selection_ms = round((elapsed - retrieved) * 1000, 2)
            conflict = "contradictory_evidence" in selection.reasons
            if conflict:
                record_conflict(db, selection.decisions)
                db.commit()
            logger.info("qa.evidence.selected", extra={"qa": {
                "retrieval_ms": round((retrieved-started)*1000, 2),
                "selection_ms": round((elapsed-retrieved)*1000, 2),
                "candidate_count": len(candidates), "selected_count": len(selection.selected),
                "coverage": selection.coverage, "temporal_interpretation": analysis.clock.mode,
                "superseded_exclusions": sum("superseded_evidence" in d.reasons for d in selection.decisions),
                "conflict": conflict, "reasons": list(selection.reasons),
                "knowledge_cutoff_applied": True, "applicability_required": analysis.clock.mode == "valid",
                "requirements_satisfied": len({r for d in selection.decisions
                    if d.evidence_id in {str(item.evidence_id) for item in selection.selected}
                    for r in d.matched_requirements}),
            }})
            evidence = list(selection.selected) if selection.sufficient else list(selection.status_only)
        except RetrievalTimeout as error:
            logger.warning(
                "qa.retrieval.timeout",
                extra={"qa": {"correlation_id": correlation_id},
                       "retrieval": error.safe_metadata()},
            )
            persist_trace(outcome="unavailable", error_code="RETRIEVAL_TIMEOUT")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "error": {
                        "code": "RETRIEVAL_TIMEOUT",
                        "message": "Evidence retrieval timed out. Please try again.",
                        "details": None,
                    },
                    "request_id": correlation_id,
                },
            )
        except RetrievalUnavailable as error:
            logger.error(
                "qa.retrieval.unavailable",
                extra={"qa": {"correlation_id": correlation_id},
                       "retrieval": error.safe_metadata()},
            )
            persist_trace(outcome="unavailable", error_code="RETRIEVAL_UNAVAILABLE")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "error": {
                        "code": "RETRIEVAL_UNAVAILABLE",
                        "message": "Evidence retrieval is temporarily unavailable.",
                        "details": None,
                    },
                    "request_id": correlation_id,
                },
            )
        except Exception as error:  # noqa: BLE001 - retrieval must never 500 the API
            logger.error(
                "qa.retrieval.unexpected",
                extra={"qa": {
                    "correlation_id": correlation_id,
                    "error_type": type(error).__name__,
                }, "retrieval": {"error_type": type(error).__name__}},
            )
            persist_trace(outcome="unavailable", error_code="RETRIEVAL_UNAVAILABLE")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "error": {
                        "code": "RETRIEVAL_UNAVAILABLE",
                        "message": "Evidence retrieval is temporarily unavailable.",
                        "details": None,
                    },
                    "request_id": correlation_id,
                },
            )

    shared = None
    cache = answer_cache(settings) if settings.gemini_api_key.strip() else None
    if cache is not None and selection is not None and selection.sufficient:
        try:
            shared = same_question_key(db, settings, plan, selection.analysis, evidence, question.asked_at)
        except Exception as error:  # noqa: BLE001 - reuse is optional and must never cost an answer
            logger.warning("qa.reuse.unavailable", extra={"qa": {"error_type": type(error).__name__}})
            db.rollback()
    known = cache.get(shared) if shared else None
    if known is not None:
        logger.info("qa.reuse.same_question", extra={"qa": {"language": plan.language}})
        response = known.model_copy(update={
            "question_id": question.question_id, "original_question": plan.question.text,
            "diagnostics": known.diagnostics.model_copy(update={"correlation_id": correlation_id}),
        })
    else:
        response = pipeline.answer(plan, evidence, found=candidates)
        if shared:
            cache.put(shared, response)
    if response.outcome == "unavailable":
        categories = {"RATE_LIMIT": "rate_limit", "PROVIDER_TIMEOUT": "timeout",
                      "PROVIDER_UNAVAILABLE": "unavailable", "PROVIDER_REJECTED": "rejected",
                      "SCHEMA_VALIDATION_ERROR": "invalid_output", "BLOCKED_RESPONSE": "blocked"}
        category = next((categories[c] for c in response.diagnostics.codes if c in categories), "other")
        logger.warning("qa.provider.unavailable", extra={"qa": {"category": category}})
    if selection is not None:
        clock = selection.analysis.clock
        qualifier = None
        if clock.mode in ("known", "valid"):
            instant = clock.known_at if clock.mode == "known" else clock.valid_at
            local = instant.astimezone(LAGOS).strftime("%Y-%m-%d %H:%M WAT")
            qualifier = (f"Using records reviewed by InfoTrust by {local}." if clock.mode == "known"
                         else f"Using the guidance applicable at {local}, including corrections reviewed since then.")
        elif clock.mode == "withdrawn":
            qualifier = "These records describe withdrawn guidance."
        elif any(i.series_key and i.effective_from is None for i in selection.selected):
            qualifier = UNDATED_GUIDANCE
        if qualifier:
            response = response.model_copy(update={"display": [response.display[0],
                DisplayBlock(role="caveat", text=PlainText(lang="en", text=qualifier)), *response.display[1:]]})
        response = response.model_copy(update={
            "diagnostics": response.diagnostics.model_copy(update={
                "evidence_gate": selection.to_dict(),
            }),
        })
    data = response.model_dump(mode="json")
    persist_trace(outcome=response.outcome, response_diagnostics=response.diagnostics)
    if remember is not None:
        remember(response)
    data |= _worded(response, body, db, settings)
    return {"data": data, "request_id": correlation_id}
