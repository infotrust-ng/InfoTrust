"""PROPOSED deterministic safety gates for the voice assistant.

Pure functions over voice_schemas contracts: no provider calls, no I/O.
These are conservative literal checks. They do not prove an answer is true or
that a translation is faithful; they only block the failure modes they can see.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import datetime

from .grounding import GROUNDING_CODES, NUMBER, statement_issues
from .grounding import protected_spans as _text_spans
from .voice_schemas import (
    AnswerBasis,
    ClarificationReason,
    GroundedVoiceResponse,
    SpeechSynthesisRequest,
    SpeechTranscription,
    VoiceQuery,
    documented,
)

MIN_TRANSCRIPT_CONFIDENCE = 0.75
MIN_KEY_TERM_CONFIDENCE = 0.6
# Every code VoiceSafetyError can carry. Clarification reasons are the
# ``ClarificationReason`` literal in voice_schemas.
VOICE_SAFETY_CODES: tuple[str, ...] = (
    *GROUNDING_CODES,
    "UNREVIEWED_VERDICT",
    "FRAMING_TEMPLATES_UNAVAILABLE",
    "UNKNOWN_LABEL",
)


class VoiceSafetyError(ValueError):
    """A gate refused the output. ``codes`` are reviewer diagnostics, not user text."""

    def __init__(self, codes: Iterable[str]):
        self.codes = sorted(set(codes))
        super().__init__(", ".join(self.codes))


# --- transcription ---------------------------------------------------------


def _key_term(word: str) -> bool:
    return bool(NUMBER.search(word)) or word[:1].isupper()


def clarification_reasons(
    transcription: SpeechTranscription, *, selected_language: str | None = None
) -> list[ClarificationReason]:
    """Reasons to show the transcript back and ask the user to confirm or retype."""
    reasons: list[ClarificationReason] = []
    words = transcription.text.split()
    if not words:
        return ["empty_transcript"]
    if len(words) < 2:
        reasons.append("too_short")
    if (
        transcription.confidence is not None
        and transcription.confidence < MIN_TRANSCRIPT_CONFIDENCE
    ):
        reasons.append("low_transcription_confidence")
    if any(
        w.confidence is not None
        and w.confidence < MIN_KEY_TERM_CONFIDENCE
        and _key_term(w.text)
        for w in transcription.words
    ):
        reasons.append("low_confidence_key_term")
    if transcription.language == "und":
        reasons.append("language_undetermined")
    elif not documented("stt", transcription.language):
        reasons.append("language_not_supported_for_speech")
    if (
        selected_language is not None
        and transcription.language not in ("und", selected_language)
    ):
        reasons.append("selected_language_mismatch")
    if transcription.mock:
        reasons.append("mock_transcription")
    return reasons


def build_voice_query(
    transcription: SpeechTranscription,
    *,
    user_confirmed: bool,
    selected_language: str | None = None,
) -> VoiceQuery:
    """Keep the transcript verbatim; the user's confirmation is recorded, not assumed."""
    return VoiceQuery(
        request_id=transcription.request_id,
        original_transcript=transcription.text,
        original_language=transcription.language,
        user_confirmed_transcript=user_confirmed,
        entered_by="voice",
        clarification_reasons=clarification_reasons(
            transcription, selected_language=selected_language
        ),
    )


# --- grounding -------------------------------------------------------------


def grounding_issues(response: GroundedVoiceResponse) -> list[str]:
    """Literal grounding checks on an English answer, before any translation.

    Same rules as grounded question answering (``grounding.statement_issues``):
    every number and every mid-sentence capitalised name must appear in an
    excerpt the statement cites, no new URLs may appear, and no markup or
    control characters are allowed.
    """
    issues: list[str] = []
    excerpts = {s.evidence_id: s.excerpt for s in response.sources}
    known_urls = {s.url for s in response.sources}
    for statement in response.statements:
        cited = " ".join(excerpts[i] for i in statement.evidence_ids)
        issues.extend(statement_issues(statement.text, cited, known_urls))
    if response.basis is AnswerBasis.UNDER_REVIEW and response.verification_label:
        issues.append("UNREVIEWED_VERDICT")
    return sorted(set(issues))


def enforce_grounding(response: GroundedVoiceResponse) -> GroundedVoiceResponse:
    issues = grounding_issues(response)
    if issues:
        raise VoiceSafetyError(issues)
    return response


def protected_spans(response: GroundedVoiceResponse) -> list[str]:
    """Numbers and names to pass as TranslationRequest.protected_spans."""
    spans: list[str] = []
    for statement in response.statements:
        spans.extend(_text_spans(statement.text))
    return list(dict.fromkeys(spans))


# --- rendering (display text == spoken text) -------------------------------

_LABEL_WORDING = {
    "SUPPORTED": "Our reviewed report found that the evidence supports this.",
    "CONTRADICTED": "Our reviewed report found that the evidence shows this is not correct.",
    "PARTIALLY_SUPPORTED": "Our reviewed report found that part of this is supported and part is not.",
    "MISLEADING_CONTEXT": "Our reviewed report found that this is presented in a misleading way.",
    "OUTDATED": "Our reviewed report found that this is no longer current.",
    "UNVERIFIED": "Our reviewed report could not verify this.",
    "INSUFFICIENT_EVIDENCE": (
        "Our reviewed report did not find enough evidence to decide. "
        "This does not mean it is false."
    ),
}


def _spoken_date(value: datetime) -> str:
    return f"{value.day} {value:%B %Y}"


def _source_line(response: GroundedVoiceResponse) -> str:
    cited = {i for s in response.statements for i in s.evidence_ids}
    parts = []
    for source in response.sources:
        if source.evidence_id not in cited:
            continue
        when = (
            f"published {_spoken_date(source.published_at)}"
            if source.published_at
            else f"retrieved {_spoken_date(source.retrieved_at)}"
        )
        parts.append(f"{source.publisher}, {when}")
    return ("Source: " + "; ".join(dict.fromkeys(parts)) + ".") if parts else ""


def render_answer_text(response: GroundedVoiceResponse) -> str:
    """The one string shown on screen AND sent to speech synthesis.

    English framing only: framing in Hausa, Yoruba, Igbo and Pidgin needs
    native-reviewed templates, which do not exist yet.
    """
    if response.answer_language != "en":
        raise VoiceSafetyError(["FRAMING_TEMPLATES_UNAVAILABLE"])
    enforce_grounding(response)
    lines: list[str] = []
    if response.mock:
        lines.append("Test data, not a real answer.")
    body = " ".join(s.text.strip() for s in response.statements)
    if response.basis is AnswerBasis.OFFICIAL_PROCEDURE:
        lines.append(f"Official guidance says: {body}")
    elif response.basis is AnswerBasis.PUBLISHED_REPORT:
        wording = _LABEL_WORDING.get(response.verification_label or "")
        if wording is None:
            raise VoiceSafetyError(["UNKNOWN_LABEL"])
        lines.extend([wording, body])
    elif response.basis is AnswerBasis.UNDER_REVIEW:
        lines.append(
            "Our team is still checking this. We have not reached a conclusion, "
            "so please do not treat it as true or false yet."
        )
        if body:
            lines.append(f"What our sources say so far: {body}")
    else:
        lines.append(
            "We could not find information about this in our sources. "
            "This does not mean it is false or true."
        )
    if response.high_impact and response.basis is not AnswerBasis.PUBLISHED_REPORT:
        lines.append("This is a serious election matter. Check the official source before acting on it.")
    source = _source_line(response)
    if source:
        lines.append(source)
    return " ".join(line for line in lines if line)


def speech_request(
    text: str,
    *,
    request_id,
    language: str,
    provider: str,
    model: str,
    voice: str,
    approved_providers: frozenset[str] = frozenset(),
) -> SpeechSynthesisRequest | None:
    """Build a synthesis request for exactly ``text``, or None for a text-only answer.

    None when the provider is not approved or the language is not documented
    for that provider and model. The visible text is always the fallback.
    """
    if provider not in approved_providers:
        return None
    if not any(
        cap.provider == provider and cap.model == model for cap in documented("tts", language)
    ):
        return None
    return SpeechSynthesisRequest(
        request_id=request_id,
        text=text,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        language=language,
        provider=provider,
        model=model,
        voice=voice,
        output_mime="audio/wav",
        sample_rate_hz=24000,
    )
