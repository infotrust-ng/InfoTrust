"""Citizen-facing message catalogue and proposed accessibility metadata.

Two separate audiences exist for AI output:

* Reviewers and the backend get diagnostic codes, confidence scores and the
  English ``escalation_summary``. Those stay where they are.
* Citizens get the plain-English messages in this module. A message never
  contains a reason code, an error code, a topic slug or a confidence value,
  and an unknown code never leaks: it falls back to the context's general
  message. Only the submission context promises human review; question
  answering and voice have no reviewer (see ``MessageContext``).

The models at the bottom are a PROPOSAL for typed accessibility metadata. They
are built from existing AI results and are not part of any shared API contract;
the backend decides whether to adopt them. Nothing here generates speech,
verifies claims or changes review, abstention or evidence-grounding policy.

Hausa, Yoruba, Igbo and Pidgin wording needs a native speaker and is not
machine-translated here.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Literal

from pydantic import ConfigDict, Field, field_validator

from .handoff import TriageReviewEscalation
from .language_schemas import LanguageResult
from .schemas import Contract, Language, TriageResult
from .translation_schemas import TranslationResult

CATALOGUE_VERSION = "citizen-messages-1.1"
CATALOGUE_LANGUAGE = "en"

MessageCategory = Literal["notice", "status", "error"]
"""``notice`` and ``status`` suit ``role="status"``; ``error`` suits ``role="alert"``."""

# Order is display priority: citizen_messages() returns messages in this order.
_MESSAGES: dict[str, tuple[MessageCategory, str]] = {
    "test_data": ("notice", "This is test data, not a real check."),
    "automatic_check_failed": (
        "error",
        "We could not check this automatically. A person will review it.",
    ),
    # Grounded question answering: a failed answer is not sent to a reviewer,
    # so it must not promise one. Same wording as the QA "unavailable" headline.
    "answer_unavailable": (
        "error",
        (
            "We could not answer this safely right now. Please try again later "
            "or check the official source."
        ),
    ),
    # Question answering only (no reviewer, no submission). Same wording as the
    # QA caveats and clarification prompts in qa_validation.
    "answer_limited": (
        "status",
        "Our sources may not fully answer this. Please check the official source.",
    ),
    "choose_language": (
        "status",
        "We are not sure which language you used. Please choose your language.",
    ),
    "answer_not_translated": (
        "status",
        "We could not translate this answer safely, so it is shown in English.",
    ),
    # Voice input: unclear transcripts go back to the user, not to a reviewer.
    "confirm_transcript": (
        "status",
        "Please check that we heard you correctly. You can change the words before we answer.",
    ),
    "delay": (
        "status",
        "Checking is delayed. Your submission is saved and will be checked later.",
    ),
    "translation_failed": (
        "error",
        "We could not translate this safely. The original text is shown instead.",
    ),
    "high_impact": (
        "status",
        (
            "This is about a serious election matter. A person must review it "
            "before anything is published."
        ),
    ),
    "safety_concern": (
        "status",
        (
            "Part of this message looks like instructions to our system. "
            "A person will check it."
        ),
    ),
    "unable_to_decide": (
        "status",
        "Our tools could not reach a safe answer, so a person will look at it.",
    ),
    "language_unclear": (
        "status",
        "We are not sure which language this is written in. A person will check it.",
    ),
    "mixed_language": (
        "status",
        "This message uses more than one language. A person will check it.",
    ),
    "not_enough_text": (
        "status",
        "There is not enough text to check. If you can, add more of the message.",
    ),
    "relevance_unclear": (
        "status",
        "We are not sure this is about the election. A person will check it.",
    ),
    "no_checkable_fact": (
        "status",
        "We did not find a fact we can check in this message. A person will look at it.",
    ),
    "reported_speech": (
        "status",
        (
            "This reports what someone said. Whether they said it, and whether it "
            "is true, are checked separately."
        ),
    ),
    "not_a_fact": (
        "status",
        (
            "Part of this may be an opinion, a question, a prediction or a joke "
            "rather than a fact."
        ),
    ),
    "conditional": (
        "status",
        (
            "Part of this says what might happen if something else happens. "
            "A person will check it."
        ),
    ),
    "missing_context": (
        "status",
        "Some context is missing, so a person will check it.",
    ),
    "source_link": (
        "status",
        "This message mentions a link or source. We have not checked that source yet.",
    ),
    "translation_review": (
        "status",
        "This translation may not be exact. Please read the original text as well.",
    ),
    "text_quality": (
        "status",
        (
            "Some letters or accents may not have been read correctly. "
            "Please compare with the original text."
        ),
    ),
    "unclear": (
        "status",
        "Some parts are unclear, so a person will review them.",
    ),
    "no_translation_needed": ("status", "No translation was needed."),
    "review_pending": (
        "status",
        (
            "A person will check this. Our automatic tools only sort and summarise "
            "content; they do not decide what is true."
        ),
    ),
}

_DELAY_CODES = ("RATE_LIMIT", "PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE")
_FAILURE_CODES = (
    "BLOCKED_RESPONSE",
    "CONFIGURATION_ERROR",
    "DUPLICATE_CLAIM",
    "EMPTY_RESPONSE",
    "FABRICATED_SOURCE_REFERENCE",
    "INCOMPLETE_RESPONSE",
    "INCONSISTENT_RELEVANCE",
    "INVALID_SOURCE_SPAN",
    "LANGUAGE_UNKNOWN",
    "MALFORMED_RESPONSE",
    "MOCK_FIXTURE_MISSING",
    "MODALITY_CONTEXT_LOSS",
    "NEGATION_CONTEXT_LOSS",
    "PROVIDER_ERROR",
    "PROVIDER_REJECTED",
    "PROVIDER_VOICE_FORBIDDEN",
    "RESPONSE_TOO_LARGE",
    "SCHEMA_VALIDATION_ERROR",
    "TRUNCATED_RESPONSE",
    "UNEXPECTED_VERDICT",
    "UNGROUNDED_ATTRIBUTION",
    "UNGROUNDED_CLAIM_TEXT",
    "provider_failure",
    "provider_fallback",
)

# JEV adapter (providers/jev, jev_assessment): JEV only advises reviewers and
# its output always requires human review, so every failure goes to a person.
_JEV_CODES = (
    "ANSWER_OUTSIDE_CRITERIA",
    "ANSWER_SET_MISMATCH",
    "ANSWER_TYPE_MISMATCH",
    "AUTHENTICATION_FAILED",
    "BAD_REQUEST",
    "CONCURRENCY_LIMIT",
    "CONTEXT_LENGTH_EXCEEDED",
    "DISABLED",
    "ENDPOINT_NOT_FOUND",
    "HTTP_ERROR",
    "INVALID_RESPONSE",
    "JEV_DISABLED_OR_UNCONFIGURED",
    "MISSING_CREDENTIALS",
    "MODEL_MISMATCH",
    "NETWORK_ERROR",
    "OVERLOADED",
    "PERMISSION_DENIED",
    "RATE_LIMITED",
    "REQUEST_REJECTED",
    "REQUEST_TOO_LARGE",
    "SERVER_ERROR",
    "TIMEOUT",
    "TOO_MANY_EVIDENCE_DOCUMENTS",
    "UNEXPECTED_ERROR",
    "SPEECH_LANGUAGE_UNSUPPORTED",
    "UNSUPPORTED_ENCODING",
    "UNSUPPORTED_MODEL",
)

_CODES: dict[str, str] = {
    # Every AI result is triage only; these always apply.
    "triage_only": "review_pending",
    "extraction_quality_unvalidated": "review_pending",
    "language_quality_unvalidated": "review_pending",
    "translation_quality_unvalidated": "review_pending",
    "unverified_extraction": "review_pending",
    "claim_span_mismatch": "review_pending",
    "claim_overlapping": "review_pending",
    "claim_bounds_invalid": "review_pending",
    "mock_output": "test_data",
    "abstention": "unable_to_decide",
    "model_abstention": "unable_to_decide",
    "uncertain_language": "language_unclear",
    "unknown_language": "language_unclear",
    "low_language_confidence": "language_unclear",
    "low_confidence": "language_unclear",  # escalation: language confidence below 0.8
    "language_hint_conflict": "language_unclear",
    "source_language_conflict": "language_unclear",
    "mixed_language": "mixed_language",
    "no_linguistic_content": "not_enough_text",
    "short_input": "not_enough_text",
    "unclear_relevance": "relevance_unclear",
    "uncertain_relevance": "relevance_unclear",
    "high_impact_topic": "high_impact",
    "no_factual_claims": "no_checkable_fact",
    "attributed_claim": "reported_speech",
    "attribution_uncertain": "reported_speech",
    "attribution_scope_uncertain": "reported_speech",
    "nonfactual_content": "not_a_fact",
    "claim_kind_uncertain": "not_a_fact",
    "nonfactual_verification_flag": "not_a_fact",
    "conditional_statement": "conditional",
    "context_outside_quote": "missing_context",
    "missing_context": "missing_context",
    "unverified_source_reference": "source_link",
    "uncertainty": "unclear",
    "model_uncertainty": "unclear",
    "unclear_claim": "unclear",
    "semantic_preservation_requires_review": "translation_review",
    "uncertain_translation": "translation_review",
    "ambiguous_translation": "translation_review",
    "translation_ambiguity": "translation_review",
    "ambiguous_expression": "translation_review",
    "unsupported_segment": "translation_review",
    "preservation_failed": "translation_failed",
    "protected_spans_changed": "translation_failed",
    "language_mismatch": "translation_failed",
    "LANGUAGE_MISMATCH": "translation_failed",
    "PRESERVATION_FAILED": "translation_failed",
    "same_language_identity": "no_translation_needed",
    "ocr_noise": "text_quality",
    "diacritics": "text_quality",
    "prompt_injection": "safety_concern",
    **dict.fromkeys(_DELAY_CODES, "delay"),
    **dict.fromkeys(_FAILURE_CODES, "automatic_check_failed"),
    **dict.fromkeys(_JEV_CODES, "automatic_check_failed"),
}

# Grounded question answering. There is no reviewer and no submission, so no
# message here may promise review or mention a saved submission. QAResponse
# carries its own headline and caveats; these explain diagnostic codes.
_QA_CODES: dict[str, str] = {
    # Provider, model-output and validation failures: no answer was given.
    **dict.fromkeys(
        (
            "BLOCKED_RESPONSE",
            "CONFIGURATION_ERROR",
            "EMPTY_RESPONSE",
            "INCOMPLETE_RESPONSE",
            "MALFORMED_RESPONSE",
            "PROVIDER_REJECTED",
            "PROVIDER_TIMEOUT",
            "PROVIDER_UNAVAILABLE",
            "RATE_LIMIT",
            "RESPONSE_TOO_LARGE",
            "SCHEMA_VALIDATION_ERROR",
            "TRUNCATED_RESPONSE",
            "CONCURRENCY_LIMIT",
            "MOCK_FIXTURE_MISSING",
            "INTERNAL_ERROR",
            "evidence_over_budget",
            "CONFLICT_WITHOUT_SOURCES",
            "FABRICATED_SOURCE_REFERENCE",
            "INVALID_ENTITY_SPAN",
            "INVENTED_CITATION",
            "MISSING_CITATION",
            "MISSING_STATEMENTS",
            "UNGROUNDED_AMBIGUITY",
            "UNGROUNDED_NAME",
            "UNGROUNDED_NUMBER",
            "UNREVIEWED_CITATION",
            "UNSAFE_TEXT",
            "UNSUPPORTED_CONCLUSION",
            "UNSUPPORTED_NEGATION",
        ),
        "answer_unavailable",
    ),
    # An answer may exist but be partial or need the user to check sources.
    **dict.fromkeys(
        (
            "evidence_truncated",
            "no_citable_evidence",
            "answer_out_of_scope_overruled",
            "published_reports_disagree",
            "unsourced_download_day",
            "instructions_in_evidence",
            "instructions_in_question",
            "model_uncertain",
            "negation_unchecked_language",
            "query_negation_dropped",
            "short_input",
            "no_linguistic_content",
        ),
        "answer_limited",
    ),
    # Language unclear: the pipeline asks the user to choose a language.
    **dict.fromkeys(
        (
            "language_not_selected",
            "language_INTERNAL_ERROR",
            "unknown_language",
            "uncertain_language",
            "low_language_confidence",
            "mixed_language",
            "language_hint_conflict",
        ),
        "choose_language",
    ),
    "speech_not_understood": "confirm_transcript",
    **dict.fromkeys(
        ("translation_error", "translation_not_configured", "translation_rejected"),
        "answer_not_translated",
    ),
    "mock_output": "test_data",
}

# Voice input (design only). Clarifications go back to the user.
_VOICE_CODES: dict[str, str] = {
    **dict.fromkeys(
        (
            "empty_transcript",
            "too_short",
            "low_transcription_confidence",
            "low_confidence_key_term",
            "language_undetermined",
            # Spitch is never called without a language; the usual service listens instead.
            "LANGUAGE_UNKNOWN",
            # ElevenLabs never speaks Igbo; the answer is on the screen.
            "SPEECH_LANGUAGE_UNSUPPORTED",
            "language_not_supported_for_speech",
            "selected_language_mismatch",
        ),
        "confirm_transcript",
    ),
    "mock_transcription": "test_data",
    **dict.fromkeys(
        (
            "UNSAFE_TEXT",
            "FABRICATED_SOURCE_REFERENCE",
            "UNGROUNDED_NUMBER",
            "UNGROUNDED_NAME",
            "UNREVIEWED_VERDICT",
            "FRAMING_TEMPLATES_UNAVAILABLE",
            "UNKNOWN_LABEL",
            # ElevenLabs 402/403: the key works but the voice/feature is not on
            # the plan (free-tier library voices). Not a citizen error.
            "PROVIDER_VOICE_FORBIDDEN",
        ),
        "answer_unavailable",
    ),
}

MessageContext = Literal["submission", "question_answer", "voice"]
"""Where the citizen sees the message. ``submission`` (the default) covers
triage, translation and assessment of a submitted message, which always goes
to a human reviewer. ``question_answer`` and ``voice`` have no reviewer."""

_CONTEXT_CODES: dict[str, dict[str, str]] = {
    "submission": _CODES,
    "question_answer": _QA_CODES,
    "voice": _VOICE_CODES,
}
# Unknown codes never leak: they resolve to the context's fallback.
_CONTEXT_FALLBACK: dict[str, str] = {
    "submission": "review_pending",
    "question_answer": "answer_limited",
    "voice": "answer_unavailable",
}
# Messages added to every list in a context. Only submissions promise review.
_CONTEXT_ALWAYS: dict[str, tuple[str, ...]] = {
    "submission": ("review_pending",),
    "question_answer": (),
    "voice": (),
}
# Code families with a variable suffix, e.g. "language_RATE_LIMIT" from qa.py.
_CONTEXT_PREFIXES: dict[str, dict[str, str]] = {
    "submission": {},
    "question_answer": {"language_": "choose_language"},
    "voice": {},
}

_TRANSLATION_STATUS: dict[str, str] = {
    "review_required": "translation_review",
    "unchanged": "no_translation_needed",
    "abstained": "translation_failed",
    "failed": "translation_failed",
}

MESSAGES: Mapping[str, tuple[MessageCategory, str]] = MappingProxyType(_MESSAGES)
CODE_TO_MESSAGE: Mapping[str, str] = MappingProxyType(_CODES)  # submission context
CONTEXT_CODE_TO_MESSAGE: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {name: MappingProxyType(table) for name, table in _CONTEXT_CODES.items()}
)
CONTEXT_FALLBACK_MESSAGE: Mapping[str, str] = MappingProxyType(_CONTEXT_FALLBACK)
FALLBACK_MESSAGE = _CONTEXT_FALLBACK["submission"]

# Things that belong to reviewers, not citizens: snake_case or UPPER_CASE
# codes, decimals and percentages (confidence values), and language codes.
_DIAGNOSTIC = re.compile(
    r"_|\d+\.\d+|\d+\s*%|\b[A-Z]{2,}\b|\b(?:pcm|und|ha|yo|ig)\b|confidence"
)


class CitizenMessage(Contract):
    """One plain-English message, safe to show and announce to the public."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    catalogue_version: Literal["citizen-messages-1.1"] = CATALOGUE_VERSION
    key: str = Field(pattern=r"^[a-z]+(?:_[a-z]+)*$")
    category: MessageCategory
    language: Literal["en"] = CATALOGUE_LANGUAGE
    text: str = Field(min_length=1, max_length=200)

    @field_validator("text")
    @classmethod
    def _no_diagnostics(cls, value: str) -> str:
        if _DIAGNOSTIC.search(value):
            raise ValueError("citizen text must not contain codes or scores")
        return value


def _message(key: str) -> CitizenMessage:
    category, text = _MESSAGES[key]
    return CitizenMessage(key=key, category=category, text=text)


def _resolve(code: str, context: MessageContext) -> str:
    if context not in _CONTEXT_CODES:
        raise ValueError(f"unknown message context: {context!r}")
    table = _CONTEXT_CODES[context]
    if code in table:
        return table[code]
    for prefix, key in _CONTEXT_PREFIXES[context].items():
        if code.startswith(prefix):
            return key
    return _CONTEXT_FALLBACK[context]


def citizen_message(code: str, context: MessageContext = "submission") -> CitizenMessage:
    """Message for one reason/error/flag code in ``context``. Unknown codes never leak."""
    return _message(_resolve(code, context))


def citizen_messages(
    codes: Iterable[str], context: MessageContext = "submission"
) -> list[CitizenMessage]:
    """Deduplicated messages in catalogue priority order, independent of input order.

    In the ``submission`` context the list always contains the general review
    message, because every submission result requires human review. Question
    answering and voice have no reviewer, so nothing is added there.
    """
    keys = {_resolve(code, context) for code in codes}
    keys.update(_CONTEXT_ALWAYS[context])
    return [_message(key) for key in _MESSAGES if key in keys]


def messages_for_triage(result: TriageResult) -> list[CitizenMessage]:
    return citizen_messages(result.review_reasons)


def messages_for_escalation(escalation: TriageReviewEscalation) -> list[CitizenMessage]:
    """Citizen view of an escalation; ``escalation_summary`` is deliberately unused."""
    return citizen_messages(str(reason) for reason in escalation.reasons)


def messages_for_language(result: LanguageResult) -> list[CitizenMessage]:
    return citizen_messages(result.review_reasons)


def messages_for_translation(result: TranslationResult) -> list[CitizenMessage]:
    codes = [*result.review_reasons, *result.ambiguity_flags]
    if result.failure is not None:
        codes.append(result.failure.code)
    keys = {_CODES.get(code, FALLBACK_MESSAGE) for code in codes}
    keys.add(_TRANSLATION_STATUS[result.status])
    # A retryable provider failure is a delay, not a failed translation.
    if result.failure is not None and result.failure.code in _DELAY_CODES:
        keys.discard("translation_failed")
        keys.discard("automatic_check_failed")
    keys.add(FALLBACK_MESSAGE)
    return [_message(key) for key in _MESSAGES if key in keys]


def catalogue_export() -> dict:
    """JSON-serialisable catalogue for the frontend (see accessibility_messages.en.json)."""
    return {
        "catalogue_version": CATALOGUE_VERSION,
        "language": CATALOGUE_LANGUAGE,
        "fallback": FALLBACK_MESSAGE,
        "messages": {
            key: {"category": category, "text": text}
            for key, (category, text) in _MESSAGES.items()
        },
        "codes": dict(sorted(_CODES.items())),
        "translation_status": dict(_TRANSLATION_STATUS),
        # Top-level "fallback" and "codes" are the default submission context.
        "contexts": {
            name: {
                "fallback": _CONTEXT_FALLBACK[name],
                "always": list(_CONTEXT_ALWAYS[name]),
                "prefixes": dict(_CONTEXT_PREFIXES[name]),
                "codes": dict(sorted(table.items())),
            }
            for name, table in _CONTEXT_CODES.items()
        },
    }


# --- Proposal: typed accessibility metadata (not wired into shared contracts) ---

LanguageTag = Literal["en", "pcm", "ha", "yo", "ig", "und"]
"""BCP 47 tags usable directly as an HTML ``lang`` value; ``und`` = undetermined."""

TextRole = Literal["original", "translation"]


class AccessibleText(Contract):
    """A piece of text with what a screen reader and a reader need to know.

    No confidence score is carried: ``lang`` is ``und`` whenever the language
    estimate is uncertain, so assistive technology falls back to its default
    voice instead of mispronouncing text in a guessed language.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal["accessible-text-0.1"] = "accessible-text-0.1"
    role: TextRole
    text: str = Field(min_length=1)
    lang: LanguageTag
    languages: list[LanguageTag] = Field(min_length=1)
    mixed_language: bool
    language_certain: bool
    machine_translated: bool
    translated_from: LanguageTag | None = None
    requires_human_review: Literal[True] = True


class AccessibleTranslationView(Contract):
    """Original text always present; translation only when one was produced."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal["accessible-text-0.1"] = "accessible-text-0.1"
    original: AccessibleText
    translation: AccessibleText | None
    messages: list[CitizenMessage]


def _language_fields(language: Language) -> dict:
    certain = not language.uncertain and language.confidence >= 0.8
    primary = language.primary if certain else "und"
    return {
        "lang": primary,
        "languages": list(dict.fromkeys(language.languages)),
        "mixed_language": language.mixed,
        "language_certain": certain and primary != "und",
    }


def accessible_original(result: TriageResult | LanguageResult) -> AccessibleText:
    language = result.triage.language if isinstance(result, TriageResult) else result.language
    return AccessibleText(
        role="original",
        text=result.original_text,
        machine_translated=False,
        **_language_fields(language),
    )


def accessible_translation(result: TranslationResult) -> AccessibleTranslationView:
    source: LanguageTag = (
        result.source_language
        if result.source_language not in ("mixed", "und")
        else "und"
    )
    if result.language_detection is not None:
        original_fields = _language_fields(result.language_detection.language)
    else:
        original_fields = {
            "lang": source,
            "languages": [source],
            "mixed_language": result.source_language == "mixed",
            "language_certain": source != "und",
        }
    original = AccessibleText(
        role="original",
        text=result.original_text,
        machine_translated=False,
        **original_fields,
    )
    translation = None
    if (
        result.status == "review_required"
        and result.translated_text is not None
        and result.translated_text != result.original_text
    ):
        translation = AccessibleText(
            role="translation",
            text=result.translated_text,
            lang=result.target_language,
            languages=[result.target_language],
            mixed_language=False,
            language_certain=True,
            machine_translated=True,
            translated_from=original.lang,
        )
    return AccessibleTranslationView(
        original=original,
        translation=translation,
        messages=messages_for_translation(result),
    )
