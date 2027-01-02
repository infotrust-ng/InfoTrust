"""AI-owned contracts for grounded electoral question answering.

The backend supplies questions and retrieved evidence; this module returns a
structured, plain-language answer that cites only backend evidence IDs.
Persistence, retrieval execution, publication and display stay with the
backend and frontend. No shared backend schema is changed.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from .schemas import Contract, LanguageCode, Topic, VerificationLabel

QALanguage = Literal["en", "pcm", "ha", "yo", "ig"]
Short = Annotated[str, Field(min_length=1, max_length=400)]
CorrelationId = Annotated[str, Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")]
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _no_controls(value: str) -> str:
    if _CONTROL.search(value):
        raise ValueError("control characters are not allowed")
    return value


class QAContract(Contract):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")
    return value


ReportLabel = Literal[tuple(label.value for label in VerificationLabel)]  # type: ignore[valid-type]
SourceAuthority = Literal[
    "primary_official",
    "official_correction",
    "reviewed_secondary",
    "reviewed_fact_check",
    "historical_record",
    "unreviewed",
    "synthetic",
    "unknown",
]


# --- question --------------------------------------------------------------


class QuestionInput(QAContract):
    """A typed (or, later, confirmed spoken) question. ``text`` is never altered."""

    schema_version: Literal["qa-0.1"] = "qa-0.1"
    question_id: UUID
    text: str = Field(min_length=1, max_length=2000)
    selected_language: QALanguage | None = None  # a manual choice wins over detection
    entered_by: Literal["keyboard", "voice"] = "keyboard"
    transcript_confirmed: bool | None = None  # voice only: the user checked the text
    asked_at: datetime
    correlation_id: CorrelationId | None = None  # backend request ID, for log correlation

    @field_validator("asked_at")
    @classmethod
    def _tz(cls, value):
        return _aware(value)

    @model_validator(mode="after")
    def _consistent(self):
        if not self.text.strip():
            raise ValueError("question must not be blank")
        if (self.entered_by == "voice") != (self.transcript_confirmed is not None):
            raise ValueError("transcript_confirmed is required for voice, and only for voice")
        return self


Intent = Literal[
    "election_schedule",
    "polling_procedure",
    "voter_registration",
    "polling_location",
    "results",
    "candidates_parties",
    "claim_check",
    "security_incident",
    "other_electoral",
    "not_electoral",
]
EntityKind = Literal[
    "person", "organisation", "party", "location", "polling_unit", "date", "time",
    "number", "office",
]
AmbiguityKind = Literal["name", "date", "location", "scope", "reference"]


class QuestionEntity(QAContract):
    kind: EntityKind
    text: str = Field(min_length=1, max_length=200)
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class QuestionAmbiguity(QAContract):
    kind: AmbiguityKind
    span: str | None = Field(default=None, min_length=1, max_length=200)


class ModelQuestionUnderstanding(QAContract):
    """Model output for one question. Validated against the original text."""

    intent: Intent
    topics: list[Topic] = Field(max_length=6)
    entities: list[QuestionEntity] = Field(max_length=20)
    ambiguities: list[QuestionAmbiguity] = Field(max_length=6)
    search_queries_en: list[Short] = Field(min_length=1, max_length=3)
    instructions_in_question: bool
    uncertain: bool


class UnderstandingRequest(QAContract):
    """Data envelope sent to the model. Everything inside is untrusted."""

    question: str
    language: LanguageCode
    asked_at: datetime


class EarlierQuestion(QAContract):
    """One earlier question in the same conversation. Helps to read the next; never evidence."""

    question: str = Field(min_length=1, max_length=1000)
    # What InfoTrust asked back, so "Kano" can answer "Which state?".
    asked_back: Literal["name", "date", "location", "scope", "reference"] | None = None

    _clean = field_validator("question")(_no_controls)


class FollowUpRequest(QAContract):
    """Data envelope sent to the model. Everything inside is untrusted."""

    question: str
    earlier_questions: list[EarlierQuestion] = Field(min_length=1, max_length=3)
    language: LanguageCode


class ModelFollowUp(QAContract):
    depends_on_earlier: bool
    full_question: str = Field(min_length=1, max_length=1000)
    uncertain: bool


# --- retrieval -------------------------------------------------------------

SourceScope = Literal["official_source", "published_report"]


class RetrievalQuery(QAContract):
    text: str = Field(min_length=1, max_length=2000)
    language: QALanguage | Literal["und"]
    origin: Literal["original_question", "model_rewrite"]


class RetrievalRequest(QAContract):
    """What the backend should search. Unreviewed assessments are never a fact scope.

    ``include_review_status`` lets the backend report that a matching claim is
    still under review, so the answer can say "still checking" instead of
    "nothing found". Such items are used for status only, never as content.
    """

    schema_version: Literal["qa-0.1"] = "qa-0.1"
    question_id: UUID
    queries: list[RetrievalQuery] = Field(min_length=1, max_length=6)
    scopes: list[SourceScope] = Field(
        default_factory=lambda: ["official_source", "published_report"]
    )
    include_review_status: bool = True
    entities: list[QuestionEntity] = Field(default_factory=list, max_length=20)
    topics: list[Topic] = Field(default_factory=list, max_length=6)
    as_of: datetime
    max_results: int = Field(default=8, ge=1, le=12)


# --- evidence supplied by the backend -------------------------------------


class QAEvidence(QAContract):
    """One retrieved item. The AI cites ``evidence_id`` and nothing else."""

    evidence_id: UUID
    kind: Literal["official_source", "published_report", "unreviewed_assessment"]
    review_status: Literal["approved_source", "published", "unreviewed"]
    publisher: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2048)
    excerpt: str = Field(min_length=1, max_length=8000, repr=False)
    # A numbered list from the same document, word for word (see source_steps).
    steps: tuple[str, ...] = Field(default=(), repr=False)
    language: QALanguage | None = None
    published_at: datetime | None = None
    retrieved_at: datetime
    superseded: bool = False
    report_label: ReportLabel | None = None
    claim_id: UUID | None = None
    predecessors: tuple[UUID, ...] = ()
    temporal_status: Literal["record", "previous", "future", "withdrawn"] = "record"
    series_key: str | None = None
    version_number: int | None = None
    jurisdiction: str | None = None
    election_type: str | None = None
    fact_key: str | None = None
    fact_value: str | None = None
    effective_from: datetime | None = None
    effective_until: datetime | None = None
    # Internal provenance/ranking metadata; never rendered as citizen text.
    source_type: str | None = None
    source_name: str | None = None
    source_authority: SourceAuthority | None = None
    independence_group: str | None = None
    publisher_owner: str | None = None
    is_syndicated: bool = False
    original_document_id: UUID | None = None
    title: str | None = None
    content_hash: str | None = None

    @field_validator("published_at", "retrieved_at")
    @classmethod
    def _tz(cls, value):
        return _aware(value)

    @field_validator("url")
    @classmethod
    def _safe_url(cls, value: str) -> str:
        # Shown to users as a link: only http(s) with a host; never javascript: or data:.
        parts = urlsplit(value)
        if parts.scheme not in ("https", "http") or not parts.netloc or _CONTROL.search(value):
            raise ValueError("source url must be an http(s) URL")
        return value

    @field_validator("publisher", "excerpt")
    @classmethod
    def _text(cls, value: str) -> str:
        return _no_controls(value)

    @model_validator(mode="after")
    def _kind_rules(self):
        expected = {
            "official_source": "approved_source",
            "published_report": "published",
            "unreviewed_assessment": "unreviewed",
        }[self.kind]
        if self.review_status != expected:
            raise ValueError(f"{self.kind} requires review_status {expected}")
        if (self.kind == "published_report") != (self.report_label is not None):
            raise ValueError("report_label is required for, and only for, published reports")
        if self.report_label == "REVIEW_REQUIRED":
            raise ValueError("a published report cannot still require review")
        return self

    @property
    def citable(self) -> bool:
        return self.kind != "unreviewed_assessment"


class AnswerEvidence(QAContract):
    """Evidence as shown to the model, under a short local ID such as ``S1``."""

    source_id: str = Field(pattern=r"^S\d{1,2}$")
    kind: Literal["official_source", "published_report"]
    publisher: str
    published_at: datetime | None
    superseded: bool
    temporal_status: Literal["record", "previous", "future", "withdrawn"] = "record"
    effective_from: datetime | None = None
    effective_until: datetime | None = None
    report_label: ReportLabel | None
    excerpt: str


class AnswerRequest(QAContract):
    question: str
    language: LanguageCode
    intent: Intent
    asked_at: datetime
    evidence: list[AnswerEvidence] = Field(min_length=1, max_length=12)


class ModelStatement(QAContract):
    # Roomy enough for instructions copied word for word from a source.
    text: str = Field(min_length=1, max_length=1000)
    source_ids: list[str] = Field(max_length=6)  # empty is rejected by validation


class ModelConflict(QAContract):
    source_ids: list[str] = Field(min_length=2, max_length=6)


ModelOutcome = Literal[
    "answered", "partially_answered", "insufficient_evidence", "conflicting_evidence",
    "out_of_scope",
]


class ModelAnswer(QAContract):
    outcome: ModelOutcome
    statements: list[ModelStatement] = Field(max_length=20)
    conflicts: list[ModelConflict] = Field(max_length=4)
    instructions_in_evidence: bool
    uncertain: bool


# --- response --------------------------------------------------------------

Outcome = Literal[
    "answered",
    "partially_answered",
    "insufficient_evidence",
    "conflicting_evidence",
    "under_review",
    "out_of_scope",
    "needs_clarification",
    "unavailable",
]
ClarificationKind = Literal[
    "name", "date", "location", "scope", "reference", "language", "confirm_transcript", "say_again",
    "did_you_mean",
]
CaveatKey = Literal[
    "mock_data",
    "high_impact",
    "outdated_evidence",
    "related_under_review",
    "machine_translation",
    "translation_unavailable",
    "uncertain_answer",
]


class PlainText(QAContract):
    """Citizen-facing text with its BCP 47 language tag for screen readers."""

    text: str = Field(min_length=1, max_length=2000)
    lang: QALanguage


class ClarificationPrompt(QAContract):
    kind: ClarificationKind
    span: str | None = None  # the user's own words, quoted back verbatim
    prompt: PlainText


class AnswerStatement(QAContract):
    text: PlainText  # English, as validated against the evidence
    translation: PlainText | None = None  # machine translation, never replaces text
    source_ids: list[UUID] = Field(min_length=1)
    outdated: bool = False
    source_numbers: list[str] = []  # long numbers that stand in a cited official page, digits only


class AnswerSource(QAContract):
    evidence_id: UUID
    kind: Literal["official_source", "published_report"]
    publisher: str
    url: str
    published_at: datetime | None
    retrieved_at: datetime
    superseded: bool
    temporal_status: Literal["record", "previous", "future", "withdrawn"] = "record"
    effective_from: datetime | None = None
    effective_until: datetime | None = None
    series_key: str | None = None
    version_number: int | None = None
    content_hash: str | None = None
    report_finding: PlainText | None = None  # plain wording of a published label


class Caveat(QAContract):
    key: CaveatKey
    text: PlainText


class DisplayBlock(QAContract):
    """Reading order for screen readers; ``display_text`` joins these."""

    role: Literal["headline", "clarification", "statement", "translation", "caveat", "source"]
    text: PlainText


class QADiagnostics(QAContract):
    """Reviewer/backend only: codes, scores and audit data never shown to citizens."""

    codes: list[str]
    correlation_id: CorrelationId | None = None
    provider: str
    model: str
    model_versions: list[str] = Field(default_factory=list)
    understand_prompt_version: str
    answer_prompt_version: str | None = None
    provider_attempts: int = Field(default=0, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    mock: bool  # true if ANY component (QA, language, translation) was a fixture
    language_confidence: float | None = Field(default=None, ge=0, le=1)
    evidence_supplied: list[UUID] = Field(default_factory=list)
    evidence_sent_to_model: list[UUID] = Field(default_factory=list)
    evidence_withheld_unreviewed: list[UUID] = Field(default_factory=list)
    evidence_gate: dict | None = None
    elapsed_ms: float = Field(ge=0)


class QAResponse(QAContract):
    schema_version: Literal["qa-0.1"] = "qa-0.1"
    question_id: UUID
    original_question: str
    original_language: LanguageCode
    language_source: Literal["user_selected", "detected", "unknown"]
    outcome: Outcome
    headline: PlainText
    clarifications: list[ClarificationPrompt] = Field(default_factory=list)
    statements: list[AnswerStatement] = Field(default_factory=list)
    sources: list[AnswerSource] = Field(default_factory=list)
    caveats: list[Caveat] = Field(default_factory=list)
    display: list[DisplayBlock] = Field(min_length=1)
    display_recommendation: Literal["show", "show_with_caveats", "hold_for_review"]
    high_impact: bool
    answer_reviewed_by_human: Literal[False] = False
    diagnostics: QADiagnostics

    @model_validator(mode="after")
    def _consistent(self):
        known = {source.evidence_id for source in self.sources}
        for statement in self.statements:
            if not set(statement.source_ids) <= known:
                raise ValueError("statement cites a source that is not listed")
        has_statements = bool(self.statements)
        if self.outcome in ("answered", "partially_answered") and not has_statements:
            raise ValueError("an answer needs at least one cited statement")
        if self.outcome in (
            "insufficient_evidence", "under_review", "out_of_scope",
            "needs_clarification", "unavailable",
        ) and has_statements:
            raise ValueError(f"{self.outcome} responses carry no factual statements")
        if (self.outcome == "needs_clarification") != bool(self.clarifications):
            raise ValueError("clarification prompts are required exactly for needs_clarification")
        return self

    @property
    def display_text(self) -> str:
        """Everything that is shown, in reading order (see spoken_answer for the voice)."""
        return " ".join(block.text.text for block in self.display)


class QuestionPlan(QAContract):
    """Output of the preparation step; the backend runs ``retrieval`` if ready."""

    schema_version: Literal["qa-0.1"] = "qa-0.1"
    question: QuestionInput
    status: Literal["ready", "needs_clarification", "out_of_scope", "unavailable"]
    language: LanguageCode
    language_source: Literal["user_selected", "detected", "unknown"]
    language_confidence: float | None = None
    understanding: ModelQuestionUnderstanding | None
    clarifications: list[ClarificationPrompt] = Field(default_factory=list)
    retrieval: RetrievalRequest | None
    high_impact: bool
    codes: list[str] = Field(default_factory=list)
    provider: str
    model: str
    model_version: str | None = None
    provider_attempts: int = Field(default=0, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    mock: bool
    # No model could read the question. Only approved voting steps may answer it.
    without_ai: bool = False
    # The question asks about the Senate or the House of Representatives, and only
    # INEC's National Assembly entry gives the date (see chambers).
    as_national_assembly: bool = False
    # The question asks who won, no page says, and INEC's date may show that the
    # election is still ahead (see awaited_result).
    result_awaited: bool = False

    @model_validator(mode="after")
    def _consistent(self):
        if (self.status == "ready") != (self.retrieval is not None):
            raise ValueError("retrieval is produced exactly for ready questions")
        if (self.status == "needs_clarification") != bool(self.clarifications):
            raise ValueError("clarifications are required exactly when needed")
        return self
