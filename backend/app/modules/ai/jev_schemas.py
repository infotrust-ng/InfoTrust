"""Typed contracts for the TypeSafe AI System One API (model family: Jev).

Verified on 2026-11-18 against the vendor's published OpenAPI document
(https://api.typesafe.ai/openapi.json, ``info.version`` 0.2.0) and the docs at
https://docs.typesafe.ai/api/system-one, /api/errors, /models and /confidence.

Request contracts are strict and closed because this module sends them.
Response contracts ignore unknown fields so additive vendor changes do not take
the integration down, but every field the pipeline relies on is required and
range-checked. Box questions are not used by this module and are not modelled.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import VerificationLabel

MODEL_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
Probability = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]


class JEVContract(BaseModel):
    """Outbound request contracts: closed, immutable, strictly typed."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class JEVResponseContract(BaseModel):
    """Inbound vendor contracts: unknown fields are ignored, known fields validated."""

    model_config = ConfigDict(extra="ignore", frozen=True)


# -------------------------------------------------------------------------
# Questions (POST /v1/systemone "questions" map)
# -------------------------------------------------------------------------

class JEVChoiceQuestion(JEVContract):
    """Select one option. Vendor allows 1-255 criteria; two is the local minimum."""

    type: Literal["choice"] = "choice"
    instructions: str = Field(min_length=1, max_length=2000)
    criteria: dict[str, str] = Field(min_length=2, max_length=255)


class JEVNoulCriteria(JEVContract):
    """What counts as a yes (``true``) or a no (``false``) answer."""

    true: str = Field(min_length=1, max_length=1000)
    false: str = Field(min_length=1, max_length=1000)


class JEVNoulQuestion(JEVContract):
    """Yes/no question answered with P(yes). Noul answers carry no confidence."""

    type: Literal["noul"] = "noul"
    instructions: str = Field(min_length=1, max_length=2000)
    criteria: JEVNoulCriteria | None = None


class JEVScoreQuestion(JEVContract):
    """Ordered rubric. Vendor allows 1-10 levels; the level index is the score."""

    type: Literal["score"] = "score"
    instructions: str = Field(min_length=1, max_length=2000)
    criteria: list[str] = Field(min_length=2, max_length=10)


JEVQuestion = Annotated[
    JEVChoiceQuestion | JEVNoulQuestion | JEVScoreQuestion,
    Field(discriminator="type"),
]


class JEVSystemOneRequest(JEVContract):
    """Request body for ``POST /v1/systemone`` (``model``, ``state``, ``questions``)."""

    model: str = Field(pattern=MODEL_ID_PATTERN)
    state: str | dict[str, Any] | list[Any]
    # The vendor sets no question-count limit, only context limits; 64 is a local cost cap.
    questions: dict[str, JEVQuestion] = Field(min_length=1, max_length=64)

    def to_payload(self) -> dict[str, Any]:
        """Serialise without null optional fields (for example an unset Noul ``criteria``)."""
        return self.model_dump(mode="json", exclude_none=True)


# -------------------------------------------------------------------------
# Answers (POST /v1/systemone "answers" map)
# -------------------------------------------------------------------------

def _check_distribution(values: dict[str, float]) -> dict[str, float]:
    if not values:
        raise ValueError("probabilities must not be empty")
    for value in values.values():
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("probabilities must be finite values in [0, 1]")
    # The vendor documents the values as summing to "approximately 1".
    if not 0.9 <= sum(values.values()) <= 1.1:
        raise ValueError("probabilities must sum to approximately 1")
    return values


class JEVChoiceAnswer(JEVResponseContract):
    """``choice`` is the highest-probability option.

    ``confidence`` measures how concentrated the distribution is. It is not the
    probability that ``choice`` is correct; that is ``probabilities[choice]``.
    """

    type: Literal["choice"] = "choice"
    choice: str = Field(min_length=1)
    confidence: Probability
    probabilities: dict[str, float]

    _validate_probabilities = field_validator("probabilities")(_check_distribution)

    @model_validator(mode="after")
    def _choice_has_probability(self) -> JEVChoiceAnswer:
        if self.choice not in self.probabilities:
            raise ValueError("choice must be a key of probabilities")
        return self

    @property
    def choice_probability(self) -> float:
        return self.probabilities[self.choice]


class JEVNoulAnswer(JEVResponseContract):
    """``noul`` is P(yes). The vendor suggests >=0.7 yes, <=0.3 no, between uncertain."""

    type: Literal["noul"] = "noul"
    noul: Probability


class JEVScoreAnswer(JEVResponseContract):
    """``score`` is the probability-weighted mean level and may fall between levels.

    ``probabilities`` and ``legend`` are keyed by the level index as a string
    (``"0"``, ``"1"``, ...), not returned as lists.
    """

    type: Literal["score"] = "score"
    score: float = Field(ge=0.0, allow_inf_nan=False)
    confidence: Probability
    legend: dict[str, Any]
    probabilities: dict[str, float]

    _validate_probabilities = field_validator("probabilities")(_check_distribution)

    @model_validator(mode="after")
    def _levels_are_consistent(self) -> JEVScoreAnswer:
        if not all(key.isdigit() for key in self.probabilities):
            raise ValueError("score probability keys must be level indices")
        if set(self.legend) and set(self.probabilities) != set(self.legend):
            raise ValueError("score probabilities and legend must use the same levels")
        if self.score > max(int(key) for key in self.probabilities) + 1e-6:
            raise ValueError("score exceeds the highest level")
        return self


JEVAnswer = Annotated[
    JEVChoiceAnswer | JEVNoulAnswer | JEVScoreAnswer,
    Field(discriminator="type"),
]


class JEVUsage(JEVResponseContract):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class JEVSystemOneResponse(JEVResponseContract):
    """Response body for ``POST /v1/systemone``.

    ``model`` is the versioned model ID that answered, which can differ from an
    alias such as ``jev-latest`` in the request. ``request_id`` is not part of
    the body; the provider copies it from the ``x-typesafe-request-id`` header.
    """

    model: str = Field(min_length=1, max_length=128)
    answers: dict[str, JEVAnswer] = Field(min_length=1)
    usage: JEVUsage
    request_id: str | None = Field(default=None, max_length=128)


# -------------------------------------------------------------------------
# Domain mapping for electoral evidence assessment
# -------------------------------------------------------------------------

class JEVEvidenceSignal(JEVContract):
    """Per-excerpt Noul answers. A citation is only usable if its excerpt supports the label."""

    index: str
    supports: Probability
    contradicts: Probability


class JEVElectoralEvaluation(JEVContract):
    """Parsed, typed view of the Jev answers before local safety rules run."""

    decision: VerificationLabel
    label_probability: Probability
    label_confidence: Probability
    cited_evidence_index: str | None
    citation_probability: Probability
    evidence_signals: tuple[JEVEvidenceSignal, ...]
    conflict_probability: Probability
    human_review_probability: Probability
    instruction_injection_probability: Probability
    grounding_score: float = Field(ge=0.0, le=3.0)
    grounding_confidence: Probability
    model: str
    request_id: str | None = None
    input_tokens: int = Field(ge=0, default=0)
    output_tokens: int = Field(ge=0, default=0)
