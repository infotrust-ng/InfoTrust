"""Grounded electoral question answering: prepare a question, then answer from evidence.

Flow (backend owns retrieval, storage and display):

    provider = create_gemini_qa_provider()                 # retries, deadline, limits
    pipeline = QuestionAnsweringPipeline(provider, translation_pipeline=...)
    plan = pipeline.prepare(QuestionInput(...))
    evidence = backend.search(plan.retrieval) if plan.status == "ready" else []
    response = pipeline.answer(plan, evidence)

``prepare`` and ``answer`` never raise for provider, model or translation
faults: they return ``unavailable`` with diagnostic codes. They raise only for
caller contract errors (invalid inputs, duplicate evidence IDs, disallowed mocks).

Unreviewed assessments are never sent to the model and never cited. Every
statement cites backend evidence IDs. Logs carry IDs, codes and timings only:
never question text, evidence text or credentials.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from threading import BoundedSemaphore
from time import monotonic
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError

from .awaited_result import WHEN_IS_IT, still_ahead
from .chambers import AS_NATIONAL_ASSEMBLY, NOTE as CHAMBER_NOTE
from .contact_details import garbled_number, number_list, phone_numbers, source_numbers, with_exception
from .countdown import countdown_event, dates_in, days_left
from .expired import (
    asks_collection, collection_details, collection_ended, election_passed, ended, extension, latest,
    unsourced_download_day, with_extension,
)
from .follow_up import completed_question, needs_earlier
from .handoff import HIGH_IMPACT_TOPICS
from .language import LanguagePipeline
from .kept_translations import keep, recall
from .plain_english import is_clear_pidgin, is_plain_english
from .prepared_texts import PREPARED
from .providers.base import ProviderError
from .providers.promptly import beside
from .providers.qa import ProviderReply, QAProvider
from .question_match import match_question
from .qa_prompts import ANSWER_VERSION, UNDERSTAND_VERSION
from .qa_schemas import (
    AnswerEvidence,
    AnswerRequest,
    AnswerSource,
    AnswerStatement,
    Caveat,
    CaveatKey,
    DisplayBlock,
    EarlierQuestion,
    FollowUpRequest,
    ModelAnswer,
    ModelFollowUp,
    ModelQuestionUnderstanding,
    ModelStatement,
    Outcome,
    PlainText,
    QADiagnostics,
    QAEvidence,
    QAResponse,
    QuestionInput,
    QuestionPlan,
    RetrievalQuery,
    RetrievalRequest,
    UnderstandingRequest,
)
from .qa_validation import (
    CAVEATS,
    HEADLINES,
    REPORT_FINDINGS,
    clarification,
    is_outdated,
    protected_spans,
    question_clarifications,
    spoken_date,
    validate_answer,
    realign_entity_spans,
    validate_understanding,
)
from .schemas import TextInput
from .source_steps import are_voting_steps, asks_how_to_vote, asks_remote_voting, use_source_steps
from .spoken_language import makes_sense
from .translation import TranslationPipeline
from .translation_prompts import VERSION as TRANSLATION_VERSION
from .translation_schemas import TranslationRequest

logger = logging.getLogger("app.modules.ai.qa")

MAX_EVIDENCE = 12
MAX_TRANSLATIONS_AT_ONCE = 4  # the service allows only so many requests a minute
MAX_EVIDENCE_CHARS = 40_000  # bounds the model request; Gemini inline limit is 20 MB
_TRANSLATABLE = ("pcm", "ha", "yo", "ig")
_PRESERVED = ("names", "locations", "dates", "numbers", "negation")

# Registry: codes the pipeline itself adds to diagnostics. Diagnostics also
# carry provider codes (GEMINI_ERROR_CODES, QA_PROVIDER_CODES), validation
# codes (QA_VALIDATION_ERRORS, QA_VALIDATION_NOTES), language review reasons
# (LANGUAGE_REVIEW_REASONS) and "language_<provider code>" for a failed
# language detection (QA_LANGUAGE_FAILURE_PREFIX).
QA_PIPELINE_CODES: tuple[str, ...] = (
    "INTERNAL_ERROR",
    "SCHEMA_VALIDATION_ERROR",
    "answer_out_of_scope_overruled",
    "evidence_over_budget",
    "evidence_truncated",
    "language_INTERNAL_ERROR",
    "language_not_selected",
    "no_citable_evidence",
    "published_reports_disagree",
    "speech_not_understood",
    "translation_error",
    "translation_not_configured",
    "translation_rejected",
    "unsourced_download_day",
)
QA_LANGUAGE_FAILURE_PREFIX = "language_"


_VOTING_STEPS_QUERY = "steps to vote at a polling unit on election day: voting procedure, ballot paper, ballot box"


class MockProviderNotAllowed(RuntimeError):
    """A fixture provider was wired into a pipeline that did not opt in to mocks."""


def _tokens(reply: ProviderReply) -> int | None:
    return reply.usage.total_tokens if reply.usage is not None else None


class QuestionAnsweringPipeline:
    def __init__(
        self,
        provider: QAProvider,
        *,
        language_pipeline: LanguagePipeline | None = None,
        translation_pipeline: TranslationPipeline | None = None,
        stale_after_days: int = 365,
        max_evidence_chars: int = MAX_EVIDENCE_CHARS,
        allow_mock: bool = False,
        skip_detection_for_plain_english: bool = False,
    ):
        components = [provider]
        components += [p.provider for p in (language_pipeline, translation_pipeline) if p]
        self.uses_mock = any(getattr(c, "mock", False) for c in components)
        if self.uses_mock and not allow_mock:
            raise MockProviderNotAllowed(
                "fixture providers require allow_mock=True and must never serve users"
            )
        self.skip_detection_for_plain_english = skip_detection_for_plain_english
        self.provider = provider
        self.language_pipeline = language_pipeline
        self.translation_pipeline = translation_pipeline
        self.stale_after_days = stale_after_days
        self.max_evidence_chars = max_evidence_chars

    # --- step 0: complete a follow-up -------------------------------------

    def complete_follow_up(self, text: str, earlier: list[EarlierQuestion], language: str = "en") -> str | None:
        """The whole question behind a follow-up, or None to take the words as they are."""
        if not needs_earlier(text, earlier, language):
            return None
        start, full, code = monotonic(), None, None
        try:
            reply = self.provider.complete(FollowUpRequest(
                question=text, earlier_questions=earlier, language=language))
            full = completed_question(text, earlier, ModelFollowUp.model_validate(
                reply.value.model_dump(), strict=True), language)
        except ProviderError as error:
            code = error.code
        except Exception as error:  # noqa: BLE001 - memory is a help and must never cost an answer
            code = type(error).__name__
        logger.info("qa.follow_up", extra={"qa": {
            "completed": full is not None, "code": code, "earlier": len(earlier), "language": language,
            "elapsed_ms": round((monotonic() - start) * 1000, 1)}})
        return full

    # --- step 1: understand the question --------------------------------

    def prepare(self, question: QuestionInput) -> QuestionPlan:
        start = monotonic()
        question = QuestionInput.model_validate(question.model_dump(), strict=True)
        codes: list[str] = []
        language, source, confidence, unclear = self._language(question, codes)
        meta: dict = {}

        def plan(status, understanding=None, **extra) -> QuestionPlan:
            if status == "unavailable" and _is_confirmed_how_to_vote(question):
                return self._plan_without_ai(question, codes, start)
            result = QuestionPlan(
                question=question,
                status=status,
                language=language,
                language_source=source,
                language_confidence=confidence,
                understanding=understanding,
                high_impact=extra.pop("high_impact", False),
                codes=sorted(set(codes)),
                provider=self.provider.provider,
                model=self.provider.model,
                model_version=meta.get("model_version"),
                provider_attempts=meta.get("attempts", 0),
                total_tokens=meta.get("tokens"),
                mock=self.uses_mock,
                retrieval=extra.pop("retrieval", None),
                clarifications=extra.pop("clarifications", []),
            )
            self._log("qa.prepare", question, status, result.codes, start)
            return result

        # A prepared question comes with its English wording, so nothing has to be translated or guessed.
        prepared = match_question(question.text, language)
        in_english = PREPARED[prepared.name].ask["en"][0] if prepared and prepared.exact else None
        asked, asked_in = (in_english, "en") if in_english else (question.text, language)
        # Both steps need only the question, so neither waits for the other.
        translated_question = None if in_english else self._translate_question(question, language)
        try:
            reply = self.provider.understand(
                UnderstandingRequest(
                    question=asked, language=asked_in, asked_at=question.asked_at
                )
            )
            meta.update(model_version=reply.model_version, attempts=reply.attempts,
                        tokens=_tokens(reply))
            understanding = realign_entity_spans(
                asked,
                ModelQuestionUnderstanding.model_validate(reply.value.model_dump(), strict=True),
            )
            codes.extend(validate_understanding(asked, understanding))
        except ProviderError as error:
            codes.append(error.code)
            return plan("unavailable")
        except (ValidationError, AttributeError, TypeError):
            codes.append("SCHEMA_VALIDATION_ERROR")
            return plan("unavailable")
        except Exception as error:  # noqa: BLE001 - predictable failure, type only logged
            codes.append("INTERNAL_ERROR")
            logger.error("qa.prepare.internal_error", extra={"qa": {
                "question_id": str(question.question_id), "error_type": type(error).__name__}})
            return plan("unavailable")

        high_impact = understanding.intent in ("results", "security_incident") or bool(
            HIGH_IMPACT_TOPICS.intersection(understanding.topics)
        )
        if understanding.intent == "not_electoral":
            if question.entered_by == "voice" and not makes_sense(question.text, unsure=True):
                # Not off topic: the speech service wrote down something nobody said.
                codes.append("speech_not_understood")
                return plan("needs_clarification", understanding, high_impact=high_impact,
                            clarifications=[clarification("say_again")])
            return plan("out_of_scope", understanding, high_impact=high_impact)
        clarifications = question_clarifications(
            asked,
            understanding,
            language_unclear=unclear,
            voice_unconfirmed=question.entered_by == "voice"
            and not question.transcript_confirmed,
            language=asked_in,
        )
        if clarifications:
            return plan("needs_clarification", understanding, high_impact=high_impact,
                        clarifications=clarifications)
        queries = [RetrievalQuery(text=question.text, language=language,
                                  origin="original_question")]
        if in_english:
            queries.append(RetrievalQuery(text=in_english, language="en", origin="model_rewrite"))
        for text in dict.fromkeys(understanding.search_queries_en):
            if text not in (question.text, in_english):
                queries.append(RetrievalQuery(text=text, language="en", origin="model_rewrite"))
        # The model's English rewrite is the primary retrieval rendering. When
        # the question was not English and a translation pipeline is available,
        # add a translated English query as a best-effort second rendering.
        # Failure never blocks retrieval; it is recorded as a diagnostic.
        if translated_question is not None:
            try:
                translation = translated_question()
                if translation.status == "review_required" and translation.translated_text:
                    translated = translation.translated_text
                    if translated != question.text and all(
                        query.text != translated for query in queries
                    ):
                        queries.append(RetrievalQuery(
                            text=translated, language="en", origin="model_rewrite",
                        ))
                else:
                    codes.append("translation_rejected")
            except Exception as error:  # noqa: BLE001 - retrieval must still run
                codes.append("translation_error")
                logger.warning("qa.retrieval_translation.failed", extra={"qa": {
                    "question_id": str(question.question_id),
                    "error_type": type(error).__name__,
                }})
        retrieval = RetrievalRequest(
            question_id=question.question_id,
            queries=queries,
            entities=understanding.entities,
            topics=understanding.topics,
            as_of=question.asked_at,
        )
        return plan("ready", understanding, high_impact=high_impact, retrieval=retrieval)

    def _translate_question(self, question: QuestionInput, language: str):
        """Starts the English translation of the question; None if it needs none."""
        if language in ("en", "und") or self.translation_pipeline is None:
            return None
        return beside(lambda: self.translation_pipeline.run(TranslationRequest(
            content_id=uuid5(NAMESPACE_URL, f"{question.question_id}/retrieval-translation"),
            original_text=question.text,
            source_language=language,
            target_language="en",
            protected_spans=protected_spans(question.text),
        )))

    def _plan_without_ai(self, question: QuestionInput, codes: list[str], start: float) -> QuestionPlan:
        """Every model failed, but the question is one the approved steps answer."""
        understanding = ModelQuestionUnderstanding(
            intent="polling_procedure", topics=["polling_procedure"], entities=[], ambiguities=[],
            search_queries_en=[_VOTING_STEPS_QUERY], instructions_in_question=False, uncertain=False)
        result = QuestionPlan(
            question=question, status="ready", language=question.selected_language or "en",
            language_source="user_selected" if question.selected_language else "detected",
            understanding=understanding, high_impact=False, codes=sorted(set(codes)),
            provider=self.provider.provider, model=self.provider.model, mock=self.uses_mock, without_ai=True,
            retrieval=RetrievalRequest(
                question_id=question.question_id, entities=[], topics=understanding.topics, as_of=question.asked_at,
                queries=[RetrievalQuery(text=question.text, language="en", origin="original_question"),
                         RetrievalQuery(text=_VOTING_STEPS_QUERY, language="en", origin="model_rewrite")]),
        )
        self._log("qa.prepare.without_ai", question, "ready", result.codes, start)
        return result

    def _language(self, question: QuestionInput, codes: list[str]):
        if question.selected_language is not None:
            return question.selected_language, "user_selected", None, False
        if asks_how_to_vote(question.text) or (  # saves a model call
                self.skip_detection_for_plain_english and is_plain_english(question.text)):
            return "en", "detected", None, False
        if (prepared := match_question(question.text, None)) is not None:
            return prepared.language, "detected", None, False
        if self.skip_detection_for_plain_english and is_clear_pidgin(question.text):
            return "pcm", "detected", None, False
        if self.language_pipeline is None:
            codes.append("language_not_selected")
            return "und", "unknown", None, True
        try:
            result = self.language_pipeline.run(
                TextInput(content_id=question.question_id, text=question.text)
            )
        except ProviderError as error:
            codes.append(f"{QA_LANGUAGE_FAILURE_PREFIX}{error.code}")
            return "und", "unknown", None, True
        except Exception:  # noqa: BLE001 - detection failure means "ask the user"
            codes.append("language_INTERNAL_ERROR")
            return "und", "unknown", None, True
        detected = result.language
        codes.extend(r for r in result.review_reasons if r != "language_quality_unvalidated")
        unclear = detected.uncertain or detected.primary == "und" or detected.confidence < 0.8
        return detected.primary, "detected", detected.confidence, unclear

    # --- step 2: answer from backend evidence ----------------------------

    def answer(self, plan: QuestionPlan, evidence: list[QAEvidence], found: Sequence[QAEvidence] = ()) -> QAResponse:
        """``found``: everything that the search found. The model never sees it; code looks there for a later last day."""
        start = monotonic()
        plan = QuestionPlan.model_validate(plan.model_dump(), strict=True)
        audit: dict = {"codes": list(plan.codes)}
        codes = audit["codes"]
        if plan.status != "ready":
            outcome: Outcome = {
                "needs_clarification": "needs_clarification",
                "out_of_scope": "out_of_scope",
                "unavailable": "unavailable",
            }[plan.status]
            return self._response(plan, outcome, audit, start)

        items = [QAEvidence.model_validate(e.model_dump(), strict=True) for e in evidence]
        if len({e.evidence_id for e in items}) != len(items):
            raise ValueError("duplicate evidence_id supplied")
        audit["supplied"] = [e.evidence_id for e in items]
        audit["withheld"] = [e.evidence_id for e in items if not e.citable]
        citable = sorted((e for e in items if e.citable), key=lambda e: e.superseded)
        under_review = bool(audit["withheld"])
        if not citable:
            codes.append("no_citable_evidence")
            outcome = "under_review" if under_review else "insufficient_evidence"
            return self._response(plan, outcome, audit, start)
        selected, budget = [], self.max_evidence_chars
        for item in map(_with_all_steps, citable):
            if len(selected) == MAX_EVIDENCE or len(item.excerpt) > budget:
                codes.append("evidence_truncated")
                continue
            selected.append(item)
            budget -= len(item.excerpt)
        if not selected:
            codes.append("evidence_over_budget")
            return self._response(plan, "unavailable", audit, start)
        by_local = {f"S{i}": e for i, e in enumerate(selected, start=1)}
        audit["sent"] = [e.evidence_id for e in selected]
        request = AnswerRequest(
            question=(AS_NATIONAL_ASSEMBLY if plan.as_national_assembly
                      else WHEN_IS_IT if plan.result_awaited else plan.question.text),
            language=plan.language,
            intent="election_schedule" if plan.result_awaited else plan.understanding.intent,
            asked_at=plan.question.asked_at,
            evidence=[
                AnswerEvidence(source_id=sid, kind=e.kind, publisher=e.publisher,
                               published_at=e.published_at, superseded=e.superseded,
                               report_label=e.report_label, excerpt=e.excerpt, temporal_status=e.temporal_status,
                               effective_from=e.effective_from, effective_until=e.effective_until)
                for sid, e in by_local.items()
            ],
        )
        listed = next((sid for sid, e in by_local.items() if e.kind == "official_source"
                       and not e.superseded and are_voting_steps(e.steps)), None)
        can_list = listed is not None and asks_how_to_vote(plan.question.text)
        # "Can I vote online?": show the source's own step that says where to go.
        where = next((step for step in by_local[listed].steps if "polling unit" in step.casefold()), None) \
            if listed is not None and asks_remote_voting(plan.question.text) else None

        def failed() -> QAResponse:
            """No usable model answer: the approved voting steps, if they are what was asked for."""
            if not can_list and where is None:
                return self._response(plan, "unavailable", audit, start)
            evidence_used = by_local[listed]
            stale = is_outdated(evidence_used, plan.question.asked_at, self.stale_after_days)
            statements, state = self._translate(plan, [
                AnswerStatement(text=PlainText(text=step, lang="en"), source_ids=[evidence_used.evidence_id],
                                outdated=stale) for step in (evidence_used.steps if can_list else (where,))], codes)
            logger.warning("qa.answer.steps_without_ai", extra={"qa": {
                "question_id": str(plan.question.question_id), "codes": sorted(set(codes))}})
            return self._response(plan, "answered" if can_list else "partially_answered", audit, start,
                                  statements=statements, sources=[evidence_used],
                                  outdated=stale, under_review=under_review, translation_state=state)

        if plan.without_ai:
            return failed()
        try:
            reply = self.provider.answer(request)
            audit.update(answer_version=reply.model_version, answer_attempts=reply.attempts,
                         answer_tokens=_tokens(reply))
            model = ModelAnswer.model_validate(reply.value.model_dump(), strict=True)
            codes.extend(validate_answer(model, by_local))
        except ProviderError as error:
            codes.append(error.code)
            return failed()
        except (ValidationError, AttributeError, TypeError):
            codes.append("SCHEMA_VALIDATION_ERROR")
            return failed()
        except Exception as error:  # noqa: BLE001 - predictable failure, type only logged
            codes.append("INTERNAL_ERROR")
            logger.error("qa.answer.internal_error", extra={"qa": {
                "question_id": str(plan.question.question_id),
                "error_type": type(error).__name__}})
            return failed()

        outcome = model.outcome
        sourced = [s for s in model.statements if not unsourced_download_day(
            s.text, [by_local[sid].excerpt for sid in s.source_ids])]
        if len(sourced) < len(model.statements):
            codes.append("unsourced_download_day")
            model = model.model_copy(update={"statements": sourced})
            outcome = "partially_answered" if sourced else "insufficient_evidence"
        if outcome == "out_of_scope":
            # The question step already judged this an election question. Calling it
            # off-topic here would tell a voter a fair question is not allowed, when
            # the truth is that our sources do not cover it yet.
            codes.append("answer_out_of_scope_overruled")
            outcome = "insufficient_evidence"
        if outcome in ("answered", "partially_answered") and _report_conflict(selected):
            codes.append("published_reports_disagree")
            outcome = "conflicting_evidence"
        if outcome == "insufficient_evidence" and can_list:
            # The approved page that was found does list the steps; show them.
            steps = by_local[listed].steps
            model = model.model_copy(update={"statements": [
                ModelStatement(text=step, source_ids=[listed]) for step in steps]})
            outcome = "answered"
        if outcome == "insufficient_evidence" and where is not None:
            return failed()
        asked = [plan.question.text, *(query.text for query in plan.retrieval.queries)]
        # Approved text in force, whether or not it was sent to the model.
        in_force = list({e.evidence_id: e for e in [*selected, *found]
                         if e.citable and not e.superseded and e.temporal_status == "record"}.values())
        said: list[tuple[str, QAEvidence]] = []
        if outcome in ("insufficient_evidence", "conflicting_evidence"):
            current = [_page(e) for e in selected if not e.superseded]
            over = collection_ended(asked, current, plan.question.asked_at, map(_page, in_force))
            if over:
                said = [(over, _from_page(latest("PVC collection", current, map(_page, in_force)).page, in_force))]
            elif outcome == "conflicting_evidence" and asks_collection(asked):
                # An extension does not contradict the notice that it extends.
                said = [(text, _from_page(page, in_force)) for text, page in collection_details(
                    current, plan.question.asked_at, map(_page, in_force))]
        if said:
            ids = {e.evidence_id: sid for sid, e in by_local.items()}
            for _, e in said:
                if e.evidence_id not in ids:
                    ids[e.evidence_id] = f"S{len(by_local) + 1}"
                    by_local[ids[e.evidence_id]] = e
            model = model.model_copy(update={"conflicts": [], "statements": [
                ModelStatement(text=text, source_ids=[ids[e.evidence_id]]) for text, e in said]})
            outcome = "answered"
        if outcome in ("out_of_scope", "insufficient_evidence"):
            return self._response(plan, outcome, audit, start, under_review=under_review)

        if outcome == "conflicting_evidence":
            return self._response(plan, outcome, audit, start, sources=selected,
                                  under_review=under_review)
        statements, sources, outdated = [], {}, False
        shown, complete = _with_source_steps(plan.question.text, model.statements, by_local)
        if complete:
            logger.info("qa.answer.source_steps", extra={"qa": {
                "question_id": str(plan.question.question_id)}})
            outcome = "answered"  # nothing in the list is missing
        for text, source_ids in _with_exact_contacts(shown, by_local):
            cited = [by_local[sid] for sid in dict.fromkeys(source_ids)]
            stale = all(
                is_outdated(e, plan.question.asked_at, self.stale_after_days) for e in cited
            )
            outdated = outdated or stale
            for e in cited:
                sources[e.evidence_id] = e
            statements.append(AnswerStatement(text=PlainText(text=text, lang="en"),
                                              source_ids=[e.evidence_id for e in cited],
                                              outdated=stale))
        if plan.result_awaited:
            # A date alone does not say who won: without this sentence there is no answer.
            asked_for = " ".join([plan.question.text, *(q.text for q in plan.retrieval.queries)])
            ahead = still_ahead(asked_for, [s.text.text for s in statements], plan.question.asked_at)
            if ahead is None:
                return self._response(plan, "insufficient_evidence", audit, start, under_review=under_review)
            statements.append(statements[-1].model_copy(update={"text": PlainText(text=ahead, lang="en")}))
        if plan.as_national_assembly and statements:
            statements.append(statements[-1].model_copy(update={"text": PlainText(text=CHAMBER_NOTE, lang="en")}))
        if any(countdown_event(text) for text in asked):
            sentence = days_left(" ".join(s.text.text for s in statements), plan.question.asked_at)
            if sentence:
                statements.append(statements[-1].model_copy(update={"text": PlainText(text=sentence, lang="en")}))
        statements = _with_last_days(statements, in_force, sources, plan.question.asked_at)
        sources = {item: sources[item] for s in statements for item in s.source_ids}
        for conflict in model.conflicts:
            for sid in conflict.source_ids:
                sources[by_local[sid].evidence_id] = by_local[sid]
        statements, translation_state = self._translate(plan, statements, codes)
        return self._response(
            plan, outcome, audit, start,
            statements=statements, sources=list(sources.values()), outdated=outdated,
            under_review=under_review, translation_state=translation_state,
            uncertain=model.uncertain,
        )

    def _translate(self, plan, statements, codes):
        target = plan.language
        if target not in _TRANSLATABLE or not statements:
            return statements, None
        if self.translation_pipeline is None:
            codes.append("translation_not_configured")
            return statements, "unavailable"
        translated = []
        translator = getattr(self.translation_pipeline, "provider", None)
        # Kept under the name of the model that wrote it. A model without a name keeps nothing.
        writer = getattr(translator, "provider", None), getattr(translator, "model", None)
        keeps = all(writer) and not translator.mock
        few = BoundedSemaphore(MAX_TRANSLATIONS_AT_ONCE)

        def key(text: str) -> tuple[str, ...]:
            return *writer, TRANSLATION_VERSION, target, text

        def translation(index: int, text: str):
            def run():
                with few:
                    return self.translation_pipeline.run(TranslationRequest(
                        content_id=uuid5(NAMESPACE_URL, f"{plan.question.question_id}/{index}"),
                        original_text=text, source_language="en", target_language=target,
                        protected_spans=protected_spans(text),
                    ))
            return beside(run)

        # The same sentence was translated and checked before, or all are asked for at once:
        # an answer of three sentences takes no longer than one of one.
        before = [recall(*key(s.text.text)) if keeps else None for s in statements]
        results = [None if known else translation(index, statement.text.text)
                   for index, (statement, known) in enumerate(zip(statements, before, strict=True))]
        for statement, known, result_of in zip(statements, before, results, strict=True):
            if known:
                translated.append(statement.model_copy(update={"translation": PlainText(text=known, lang=target)}))
                continue
            try:
                result = result_of()
            except Exception as error:  # noqa: BLE001 - fall back to English, never fail
                # A fixed code keeps diagnostics in a closed set; the type goes to logs.
                codes.append("translation_error")
                logger.warning("qa.translation.failed", extra={"qa": {
                    "question_id": str(plan.question.question_id),
                    "error_type": type(error).__name__}})
                return statements, "unavailable"
            checks = result.preservation.model_dump() if result.preservation else {}
            if (
                result.status != "review_required"
                or result.translated_text is None
                or any(checks.get(name) != "preserved" for name in _PRESERVED)
            ):
                codes.append("translation_rejected")
                return statements, "unavailable"  # all or nothing: never mix languages
            if keeps:
                keep(result.translated_text, *key(statement.text.text))
            translated.append(statement.model_copy(
                update={"translation": PlainText(text=result.translated_text, lang=target)}))
        return translated, "translated"

    # --- response assembly -----------------------------------------------

    def _response(
        self, plan: QuestionPlan, outcome: Outcome, audit: dict, start: float, *,
        statements=(), sources=(), outdated=False, under_review=False,
        translation_state=None, uncertain=False,
    ) -> QAResponse:
        codes = audit["codes"]
        caveat_keys: list[CaveatKey] = []
        if self.uses_mock:
            caveat_keys.append("mock_data")
        if plan.high_impact and outcome not in ("needs_clarification", "out_of_scope"):
            caveat_keys.append("high_impact")
        if uncertain and statements:
            caveat_keys.append("uncertain_answer")
        if outdated:
            caveat_keys.append("outdated_evidence")
        if under_review and outcome != "under_review":
            caveat_keys.append("related_under_review")
        if translation_state == "translated":
            caveat_keys.append("machine_translation")
        elif translation_state == "unavailable":
            caveat_keys.append("translation_unavailable")
        caveats = [Caveat(key=k, text=PlainText(text=CAVEATS[k], lang="en")) for k in caveat_keys]

        answer_sources = [
            AnswerSource(
                evidence_id=e.evidence_id, kind=e.kind, publisher=e.publisher, url=e.url,
                published_at=e.published_at, retrieved_at=e.retrieved_at,
                superseded=e.superseded, temporal_status=e.temporal_status,
                effective_from=e.effective_from, effective_until=e.effective_until,
                series_key=e.series_key, version_number=e.version_number,
                content_hash=e.content_hash,
                report_finding=PlainText(text=REPORT_FINDINGS[e.report_label], lang="en")
                if e.report_label else None,
            )
            for e in sources
        ]
        official = {e.evidence_id: " ".join((e.excerpt, *e.steps)) for e in sources if e.kind == "official_source"}
        statements = [s.model_copy(update={"source_numbers": source_numbers(
            s.text.text, [official[i] for i in s.source_ids if i in official])}) for s in statements]
        headline = PlainText(text=HEADLINES[outcome], lang="en")
        display = [DisplayBlock(role="headline", text=headline)]
        display += [DisplayBlock(role="clarification", text=c.prompt) for c in plan.clarifications]
        for s in statements:
            prefix = "This may be out of date: " if s.outdated else ""
            display.append(DisplayBlock(role="statement",
                                        text=PlainText(text=prefix + s.text.text, lang="en")))
            if s.translation is not None:
                display.append(DisplayBlock(role="translation", text=s.translation))
        display += [DisplayBlock(role="caveat", text=c.text) for c in caveats]
        for src in answer_sources:
            when = (f"published {spoken_date(src.published_at)}" if src.published_at
                    else f"retrieved {spoken_date(src.retrieved_at)}")
            line = f"Source: {src.publisher}, {when}."
            if src.superseded:
                line += " This source has been replaced by a newer one."
            if src.temporal_status == "withdrawn":
                line += " The correction was withdrawn."
            elif src.temporal_status == "future" and src.effective_from:
                line += f" This announcement takes effect on {spoken_date(src.effective_from)}."
            if src.report_finding:
                line += " " + src.report_finding.text
            display.append(DisplayBlock(role="source", text=PlainText(text=line, lang="en")))

        hold = (
            outcome == "conflicting_evidence"
            or "instructions_in_evidence" in codes
            or (plan.high_impact and uncertain and bool(statements))
        )
        recommendation = "hold_for_review" if hold else "show_with_caveats" if caveats else "show"
        versions = [v for v in (plan.model_version, audit.get("answer_version")) if v]
        tokens = [t for t in (plan.total_tokens, audit.get("answer_tokens")) if t is not None]
        response = QAResponse(
            question_id=plan.question.question_id,
            original_question=plan.question.text,
            original_language=plan.language,
            language_source=plan.language_source,
            outcome=outcome,
            headline=headline,
            clarifications=plan.clarifications if outcome == "needs_clarification" else [],
            statements=list(statements),
            sources=answer_sources,
            caveats=caveats,
            display=display,
            display_recommendation=recommendation,
            high_impact=plan.high_impact,
            diagnostics=QADiagnostics(
                codes=sorted(set(codes)),
                correlation_id=plan.question.correlation_id,
                provider=self.provider.provider,
                model=self.provider.model,
                model_versions=list(dict.fromkeys(versions)),
                understand_prompt_version=UNDERSTAND_VERSION,
                answer_prompt_version=ANSWER_VERSION if "answer_attempts" in audit else None,
                provider_attempts=plan.provider_attempts + audit.get("answer_attempts", 0),
                total_tokens=sum(tokens) if tokens else None,
                mock=self.uses_mock,
                language_confidence=plan.language_confidence,
                evidence_supplied=audit.get("supplied", []),
                evidence_sent_to_model=audit.get("sent", []),
                evidence_withheld_unreviewed=audit.get("withheld", []),
                elapsed_ms=(monotonic() - start) * 1000,
            ),
        )
        self._log("qa.answer", plan.question, outcome, response.diagnostics.codes, start,
                  recommendation=recommendation, statements=len(statements),
                  sources=len(answer_sources))
        return response

    def _log(self, event, question, status, codes, start, **fields):
        logger.info(event, extra={"qa": {
            "question_id": str(question.question_id),
            "correlation_id": question.correlation_id,
            "status": status,
            "codes": list(codes),
            "provider": self.provider.provider,
            "model": self.provider.model,
            "mock": self.uses_mock,
            "elapsed_ms": round((monotonic() - start) * 1000, 1),
            **fields,
        }})


def _is_confirmed_how_to_vote(question: QuestionInput) -> bool:
    heard = question.entered_by != "voice" or bool(question.transcript_confirmed)
    return heard and asks_how_to_vote(question.text)


def _with_all_steps(item: QAEvidence) -> QAEvidence:
    """Give the model the whole numbered list: an excerpt can stop before the last step."""
    missing = "\n".join(step for step in item.steps if step not in item.excerpt)
    if not missing or len(item.excerpt) + len(missing) + 3 > 8000:
        return item
    return item.model_copy(update={"excerpt": f"{item.excerpt}\n…\n{missing}"})


def _with_source_steps(question, statements, by_local) -> tuple[list[tuple[str, list[str]]], bool]:
    """Statements with reworded instructions replaced by the source's own steps."""
    sid = next((sid for s in statements for sid in s.source_ids
                if by_local[sid].steps and not by_local[sid].superseded), None)
    if sid is None:
        return [(s.text, s.source_ids) for s in statements], False
    steps = by_local[sid].steps
    # Only statements that cite the list's own document can be replaced by it.
    ours = [s for s in statements if sid in s.source_ids]
    others = [(s.text, s.source_ids) for s in statements if sid not in s.source_ids]
    cites = {s.text: s.source_ids for s in ours}
    shown = use_source_steps(question, [s.text for s in ours], steps)
    complete = sum(isinstance(item, int) for item in shown) == len(steps)
    return [(steps[item], [sid]) if isinstance(item, int) else (item, cites[item])
            for item in shown] + others, complete


def _with_exact_contacts(statements, by_local) -> list[tuple[str, list[str]]]:
    """Replace garbled phone numbers with the source's own list, and restore exceptions."""
    result: list[tuple[str, list[str]]] = []
    for text, source_ids in statements:
        source = " ".join(by_local[sid].excerpt for sid in dict.fromkeys(source_ids))
        if garbled_number(text, source):
            text = number_list(source)
        else:
            text = with_exception(text, source)
        if (text, source_ids) not in result:
            result.append((text, source_ids))
    if any(text.startswith("You can call ") and text == number_list(
            " ".join(by_local[sid].excerpt for sid in dict.fromkeys(ids))) for text, ids in result):
        # The full list is there: drop statements that only repeat some of its numbers.
        complete = [item for item in result if item[0].startswith("You can call ")]
        result = [item for item in result if item in complete or not phone_numbers(item[0])]
    return result


def _page(e: QAEvidence) -> tuple[str, str]:
    return e.publisher, e.excerpt


def _from_page(page: tuple[str, str], evidence: list[QAEvidence]) -> QAEvidence:
    return next(e for e in evidence if _page(e) == page)


def _with_last_days(statements, in_force, sources, asked_at) -> list[AnswerStatement]:
    """Nobody is sent somewhere after the last day, or told an old last day after an extension.

    ``sources`` gains the page that gives the latest day.
    """
    current: list[AnswerStatement] = []
    extended = None

    def add(statement, text=None, e=None):
        if e is not None:
            sources.setdefault(e.evidence_id, e)
        if text is None or text not in [s.text.text for s in current]:
            current.append(statement if text is None else statement.model_copy(
                update={"text": PlainText(text=text, lang="en")}))

    for statement in statements:
        text = statement.text.text
        cited = [_page(sources[item]) for item in statement.source_ids]
        newest = latest(text, cited, map(_page, in_force))
        by = _from_page(newest.page, [*in_force, *sources.values()]) if newest else None
        if over := ended(text, cited, asked_at, map(_page, in_force)):
            add(statement.model_copy(update={"source_ids": [by.evidence_id]}), over, by)
            continue
        if sentence := extension(newest, asked_at):
            extended = (statement.model_copy(update={"source_ids": [by.evidence_id], "outdated": False}), sentence, by,
                        newest.day)
            if (corrected := with_extension(text, newest, asked_at)) == sentence:
                add(*extended[:3])
                continue
            if corrected:
                add(statement.model_copy(update={
                    "source_ids": list(dict.fromkeys([*statement.source_ids, by.evidence_id]))}), corrected, by)
                continue
        add(statement)
        if passed := election_passed(text, asked_at):
            add(statement, passed)
    if extended and extended[3] not in {day for s in current for day in dates_in(s.text.text)}:
        add(*extended[:3])
    return current


def _report_conflict(evidence: list[QAEvidence]) -> bool:
    """Published reports about the same claim that reach different findings."""
    labels: dict[UUID, set[str]] = {}
    for e in evidence:
        if e.kind == "published_report" and e.claim_id and not e.superseded:
            labels.setdefault(e.claim_id, set()).add(e.report_label)
    return any(len(found) > 1 for found in labels.values())
