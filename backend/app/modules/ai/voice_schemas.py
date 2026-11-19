"""PROPOSED typed contracts for an optional multilingual voice assistant.

Status: design proposal (2026-11-18). Nothing here calls a speech provider,
adds a dependency, or changes a shared backend contract. Providers, storage,
endpoints and audio handling belong to other workstreams and need approval.

Safety model:
* Audio, transcripts and retrieved documents are untrusted data.
* The original transcription and its language are kept unchanged.
* Every factual statement cites evidence identifiers the backend supplied.
* Unreviewed material is never presented as a verified fact.
* The spoken text is exactly the visible text.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from .schemas import Contract

VoiceLanguage = Literal["en", "pcm", "ha", "yo", "ig"]
DetectedLanguage = Literal["en", "pcm", "ha", "yo", "ig", "und"]
AudioMime = Literal["audio/wav", "audio/webm", "audio/ogg", "audio/flac", "audio/l16"]
Bounded = Annotated[str, Field(min_length=1, max_length=4000)]


class VoiceContract(Contract):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


# --- capture ---------------------------------------------------------------


class VoiceInput(VoiceContract):
    """Metadata for one push-to-talk recording. Audio bytes stay with the backend.

    ``audio_ref`` is an opaque backend storage reference; the AI layer never
    receives credentials or a public URL.
    """

    schema_version: Literal["voice-0.1"] = "voice-0.1"
    request_id: UUID
    audio_ref: str = Field(min_length=1, max_length=512)
    mime_type: AudioMime
    sample_rate_hz: int = Field(ge=8000, le=48000)
    duration_ms: int = Field(gt=0, le=60_000)  # push-to-talk, at most one minute
    selected_language: VoiceLanguage | None = None  # manual choice beats detection
    consent_recorded: Literal[True]
    continuous_listening: Literal[False] = False


# --- speech recognition ----------------------------------------------------


class TranscriptWord(VoiceContract):
    text: str = Field(min_length=1, max_length=200)
    confidence: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)


class SpeechTranscription(VoiceContract):
    """Provider output. ``text`` is the verbatim transcript and is never rewritten.

    ``confidence`` is the provider's score, not calibrated accuracy, and is for
    routing only; it must never be shown or spoken to the public.
    """

    schema_version: Literal["voice-0.1"] = "voice-0.1"
    request_id: UUID
    text: str = Field(max_length=4000)
    language: DetectedLanguage
    language_source: Literal["user_selected", "provider_detected", "ai_detected"]
    confidence: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    words: list[TranscriptWord] = Field(default_factory=list, max_length=1000)
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    mock: bool
    elapsed_ms: float = Field(ge=0)


ClarificationReason = Literal[
    "empty_transcript",
    "too_short",
    "low_transcription_confidence",
    "low_confidence_key_term",
    "language_undetermined",
    "language_not_supported_for_speech",
    "selected_language_mismatch",
    "mock_transcription",
]


class VoiceQuery(VoiceContract):
    """The question as the AI layer sees it, with the original kept verbatim."""

    schema_version: Literal["voice-0.1"] = "voice-0.1"
    request_id: UUID
    original_transcript: str = Field(max_length=4000)
    original_language: DetectedLanguage
    user_confirmed_transcript: bool  # the user saw and accepted (or typed) the text
    entered_by: Literal["voice", "keyboard"]
    clarification_reasons: list[ClarificationReason] = Field(default_factory=list)
    retrieval_text_en: str | None = Field(default=None, max_length=4000)
    """Optional English rendering for retrieval only; never shown as the user's words."""

    @property
    def needs_clarification(self) -> bool:
        return bool(self.clarification_reasons) and not self.user_confirmed_transcript


# --- grounded answer -------------------------------------------------------


class AnswerBasis(StrEnum):
    """Where an answer's authority comes from. Order is strongest first."""

    OFFICIAL_PROCEDURE = "official_procedure"  # approved official source document
    PUBLISHED_REPORT = "published_report"  # human-reviewed, published verification
    UNDER_REVIEW = "under_review"  # known claim, not yet reviewed: no verdict
    NO_EVIDENCE = "no_evidence"  # nothing retrieved: say so, imply nothing


_NEEDS_STATEMENTS = frozenset({AnswerBasis.OFFICIAL_PROCEDURE, AnswerBasis.PUBLISHED_REPORT})


class SourceReference(VoiceContract):
    """Copied from backend evidence; the AI never invents these fields."""

    evidence_id: UUID
    publisher: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2048)
    published_at: datetime | None = None
    retrieved_at: datetime
    official: bool  # backend source-registry flag, not an AI judgement
    excerpt: str = Field(min_length=1, max_length=8000, repr=False)


class GroundedStatement(VoiceContract):
    text: Bounded
    evidence_ids: list[UUID] = Field(min_length=1, max_length=8)


class GroundedVoiceResponse(VoiceContract):
    """Structured answer. Display and speech text are rendered from it, never free text."""

    schema_version: Literal["voice-0.1"] = "voice-0.1"
    request_id: UUID
    query_language: DetectedLanguage
    answer_language: VoiceLanguage
    basis: AnswerBasis
    statements: list[GroundedStatement] = Field(default_factory=list, max_length=6)
    sources: list[SourceReference] = Field(default_factory=list, max_length=12)
    high_impact: bool
    published_report_id: UUID | None = None
    verification_label: str | None = None  # only for PUBLISHED_REPORT, copied verbatim
    machine_translated: bool
    requires_human_review: Literal[True] = True
    mock: bool
    prompt_version: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def _basis_rules(self):
        ids = {source.evidence_id for source in self.sources}
        for statement in self.statements:
            if not set(statement.evidence_ids) <= ids:
                raise ValueError("statement cites evidence that was not supplied")
        if self.basis is AnswerBasis.NO_EVIDENCE and (self.statements or self.sources):
            raise ValueError("no_evidence answers carry no statements or sources")
        if self.basis in _NEEDS_STATEMENTS and not self.statements:
            raise ValueError("an evidence-based answer needs at least one statement")
        if self.verification_label is not None and self.basis is not AnswerBasis.PUBLISHED_REPORT:
            raise ValueError("a verification label is only allowed for published reports")
        if (self.basis is AnswerBasis.PUBLISHED_REPORT) != (self.published_report_id is not None):
            raise ValueError("published_report_id is required exactly for published reports")
        if self.basis is AnswerBasis.OFFICIAL_PROCEDURE:
            cited = {i for s in self.statements for i in s.evidence_ids}
            if not all(src.official for src in self.sources if src.evidence_id in cited):
                raise ValueError("official_procedure answers may cite official sources only")
        return self


# --- speech synthesis ------------------------------------------------------


class SpeechSynthesisRequest(VoiceContract):
    """``text`` must be the exact visible answer text (see voice_policy)."""

    schema_version: Literal["voice-0.1"] = "voice-0.1"
    request_id: UUID
    text: str = Field(min_length=1, max_length=4000)
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    language: VoiceLanguage
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    voice: str = Field(min_length=1, max_length=128)
    output_mime: Literal["audio/wav", "audio/l16", "audio/mpeg", "audio/ogg"]
    sample_rate_hz: int = Field(ge=8000, le=48000)
    stream: bool = False


class SpeechSynthesisResult(VoiceContract):
    schema_version: Literal["voice-0.1"] = "voice-0.1"
    request_id: UUID
    status: Literal["audio_ready", "text_only"]
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    audio_ref: str | None = Field(default=None, max_length=512)
    duration_ms: int | None = Field(default=None, gt=0)
    text_only_reason: (
        Literal["language_not_supported", "provider_error", "user_muted", "not_approved"] | None
    ) = None
    provider: str
    model: str
    mock: bool
    elapsed_ms: float = Field(ge=0)

    @model_validator(mode="after")
    def _consistent(self):
        if (self.status == "audio_ready") != (self.audio_ref is not None):
            raise ValueError("audio_ref is required exactly when audio is ready")
        if (self.status == "text_only") != (self.text_only_reason is not None):
            raise ValueError("text_only results must say why")
        return self


# --- documented provider capability (evidence, not assumption) -------------

EvidenceStatus = Literal[
    "documented_ga",  # listed, and the vendor labels it GA
    "documented",  # listed; GA/preview status not stated
    "documented_preview",
    "vendor_claim_unverified",  # only secondary sources
    "not_documented",
]


class SpeechCapability(VoiceContract):
    provider: str
    model: str
    task: Literal["stt", "tts"]
    language: VoiceLanguage
    status: EvidenceStatus
    source_url: str | None
    checked_on: str = "2026-11-18"
    notes: str = ""

    @model_validator(mode="after")
    def _evidence(self):
        if self.status != "not_documented" and not self.source_url:
            raise ValueError("a support claim needs a source URL")
        return self


_G_STT = "https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages"
_CHIRP3 = "https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3"
_G_TTS = "https://aistudio.google.com/docs/speech-generation"

CAPABILITIES: tuple[SpeechCapability, ...] = (
    # Google Cloud Speech-to-Text V2. en-NG is not listed; generic English locales are.
    SpeechCapability(provider="google-cloud-stt", model="chirp_3", task="stt", language="ha",
                     status="documented_preview", source_url=_CHIRP3,
                     notes="ha-NG, us/eu multi-region"),
    SpeechCapability(provider="google-cloud-stt", model="chirp_3", task="stt", language="yo",
                     status="documented_preview", source_url=_CHIRP3,
                     notes="yo-NG, us/eu multi-region"),
    SpeechCapability(provider="google-cloud-stt", model="chirp_2", task="stt", language="ig",
                     status="documented", source_url=_G_STT,
                     notes="ig-NG, us-central1/europe-west4/asia-southeast1; not chirp_3"),
    SpeechCapability(provider="google-cloud-stt", model="chirp_3", task="stt", language="en",
                     status="documented_ga", source_url=_CHIRP3,
                     notes="en-US/en-GB/en-IN GA; no en-NG locale; Nigerian accent untested"),
    SpeechCapability(provider="google-cloud-stt", model="chirp_3", task="stt", language="pcm",
                     status="not_documented", source_url=None),
    # Gemini API TTS. Language table lists names, not codes.
    SpeechCapability(provider="gemini-api", model="gemini-3.8-flash-tts", task="tts",
                     language="en", status="documented", source_url=_G_TTS,
                     notes="GA/preview status not stated on the page"),
    SpeechCapability(provider="gemini-api", model="gemini-3.8-flash-tts", task="tts",
                     language="ha", status="documented", source_url=_G_TTS,
                     notes="listed; status not stated; pronunciation untested"),
    SpeechCapability(provider="gemini-api", model="gemini-3.8-flash-tts", task="tts",
                     language="ig", status="documented", source_url=_G_TTS,
                     notes="Flash only, not Flash-Lite; pronunciation untested"),
    SpeechCapability(provider="gemini-api", model="gemini-3.8-flash-tts", task="tts",
                     language="yo", status="not_documented", source_url=None),
    SpeechCapability(provider="gemini-api", model="gemini-3.8-flash-tts", task="tts",
                     language="pcm", status="not_documented", source_url=None),
)


def documented(task: Literal["stt", "tts"], language: str) -> list[SpeechCapability]:
    """Capabilities with documented evidence for a task and language."""
    return [
        cap
        for cap in CAPABILITIES
        if cap.task == task
        and cap.language == language
        and cap.status in ("documented_ga", "documented", "documented_preview")
    ]
