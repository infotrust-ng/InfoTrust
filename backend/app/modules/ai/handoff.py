"""Typed handoff contracts and escalation helpers between AI modules and backend services.

Enforces strict boundaries:
- AI components classify, triage, translate, and recommend.
- Consequential publication and persistence remain backend/human responsibilities.
- Abstentions and uncertain inputs are escalated to human review, not silently dropped.
- Metadata and abstention reasons must NEVER be fabricated into electoral claim text.
  Submissions without extractable claims follow an unextracted submission review queue.
- Literal token matching does not guarantee semantic preservation; human review is mandatory.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field

from .schemas import Contract, LanguageCode, Topic, TriageResult
from .translation_schemas import (
    BoundedText,
    PreservationChecks,
    SourceLanguage,
    TargetLanguage,
)


class ReviewEscalationReason(StrEnum):
    """Specific triggers that necessitate human reviewer attention."""

    ABSTENTION = "abstention"
    UNCERTAIN_LANGUAGE = "uncertain_language"
    UNCERTAIN_RELEVANCE = "uncertain_relevance"
    LOW_CONFIDENCE = "low_confidence"
    NO_FACTUAL_CLAIMS = "no_factual_claims"
    HIGH_IMPACT_TOPIC = "high_impact_topic"
    MODEL_UNCERTAINTY = "model_uncertainty"
    PROVIDER_FALLBACK = "provider_fallback"
    CLAIM_SPAN_MISMATCH = "claim_span_mismatch"
    UNVERIFIED_EXTRACTION = "unverified_extraction"
    PROTECTED_SPANS_CHANGED = "protected_spans_changed"
    TRANSLATION_AMBIGUITY = "translation_ambiguity"


HIGH_IMPACT_TOPICS: frozenset[Topic] = frozenset(
    {
        "results",
        "electoral_security",
        "process_allegation",
        "scam",
        "impersonation",
    }
)

CLAIM_VALIDATION_REVIEW_REASONS: frozenset[str] = frozenset(
    {
        "claim_span_mismatch",
        "claim_overlapping",
        "claim_bounds_invalid",
        "nonfactual_verification_flag",
    }
)


class TriageReviewEscalation(Contract):
    """Structured handoff advising the backend on human review escalation.

    Solves the 'abstention black hole': ensures that when triage abstains,
    encounters uncertain language, or processes high-impact claims,
    a structured escalation is produced rather than silently terminating.

    CRITICAL INVARIANT:
    Abstention metadata and escalation summaries must NEVER be converted into
    fabricated claim text. When unextracted_submission_review is True, the backend
    must route the Submission directly to an unextracted submission review queue
    for manual inspection by a human reviewer.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal["escalation-1.0"] = "escalation-1.0"
    content_id: UUID
    should_escalate: bool
    severity: Literal["low", "medium", "high", "critical"]
    suggested_action: Literal[
        "queue_manual_inspection",
        "proceed_to_evidence",
        "drop_safely",
    ]
    reasons: list[ReviewEscalationReason]
    primary_language: LanguageCode
    is_language_uncertain: bool
    is_abstained: bool
    extracted_claims_count: int
    factual_claims_count: int
    has_high_impact_topic: bool
    unextracted_submission_review: bool
    # Reviewer-only diagnostic English: it can contain language codes, topic
    # slugs and confidence values. Citizen-facing text comes from
    # accessibility.citizen_messages(), never from this field.
    escalation_summary: str = Field(min_length=1, max_length=2000)


def evaluate_triage_escalation(result: TriageResult) -> TriageReviewEscalation:
    """Deterministically evaluate a TriageResult for human review escalation.

    Audited for:
    - Zero false negatives on sensitive election topics.
    - Safe handling of uncertain relevance (relevant is None).
    - Inspection of model-reported uncertainty lists.
    - Protection against fabricating claims when no factual assertions exist.
    """
    reasons: list[ReviewEscalationReason] = []
    triage = result.triage
    language = triage.language
    relevance = triage.relevance

    # 1. Check abstention
    is_abstained = bool(triage.abstained)
    if is_abstained:
        reasons.append(ReviewEscalationReason.ABSTENTION)

    # 2. Check language uncertainty
    is_lang_uncertain = bool(
        language.uncertain
        or language.confidence < 0.8
        or "und" in language.languages
    )
    if is_lang_uncertain:
        reasons.append(ReviewEscalationReason.UNCERTAIN_LANGUAGE)
    if language.confidence < 0.8:
        reasons.append(ReviewEscalationReason.LOW_CONFIDENCE)

    # 3. Check relevance certainty
    is_relevance_uncertain = relevance.relevant is None
    if is_relevance_uncertain:
        reasons.append(ReviewEscalationReason.UNCERTAIN_RELEVANCE)

    # 4. Check model reported uncertainties
    if triage.uncertainties:
        reasons.append(ReviewEscalationReason.MODEL_UNCERTAINTY)

    # 5. Check claim validation review reasons from upstream validation
    if any(r in CLAIM_VALIDATION_REVIEW_REASONS for r in result.review_reasons):
        reasons.append(ReviewEscalationReason.CLAIM_SPAN_MISMATCH)

    # 6. Check claim counts
    total_claims = len(triage.claims)
    factual_claims = [
        c for c in triage.claims if c.kind == "factual" and c.requires_verification
    ]
    factual_claims_count = len(factual_claims)

    # 7. Check high-impact topics
    high_impact = bool(HIGH_IMPACT_TOPICS.intersection(relevance.topics))
    if high_impact:
        reasons.append(ReviewEscalationReason.HIGH_IMPACT_TOPIC)

    # 8. Check relevant content with no factual claims
    is_relevant = bool(relevance.relevant is True)
    if is_relevant and factual_claims_count == 0 and not is_abstained:
        reasons.append(ReviewEscalationReason.NO_FACTUAL_CLAIMS)

    # Determine severity and suggested action
    # Safety invariant: high impact or abstained relevant content must never be dropped safely.
    if high_impact or (is_abstained and (is_relevant or is_relevance_uncertain)):
        severity = "critical" if high_impact and is_abstained else "high"
        should_escalate = True
        suggested_action = "queue_manual_inspection"
    elif is_abstained or is_lang_uncertain or is_relevance_uncertain:
        severity = "medium"
        should_escalate = True
        suggested_action = "queue_manual_inspection"
    elif is_relevant and factual_claims_count == 0:
        severity = "medium"
        should_escalate = True
        suggested_action = "queue_manual_inspection"
    elif factual_claims_count > 0:
        severity = "low"
        should_escalate = False
        suggested_action = "proceed_to_evidence"
    else:
        # Not relevant, not high-impact, not abstained, no factual claims
        severity = "low"
        should_escalate = False
        suggested_action = "drop_safely"

    # Flag submissions that require review without having any extractable claims
    unextracted_submission_review = bool(should_escalate and factual_claims_count == 0)

    # Build clear human-readable escalation summary
    summary_parts = []
    if is_abstained:
        summary_parts.append("AI triage abstained from automated classification.")
    if is_lang_uncertain:
        summary_parts.append(
            f"Language detection is uncertain (primary: {language.primary}, confidence: {language.confidence:.2f})."
        )
    if is_relevance_uncertain:
        summary_parts.append("Electoral relevance could not be definitively determined.")
    if high_impact:
        # Sorted so the same input always yields the same sentence: frozenset
        # iteration order depends on PYTHONHASHSEED. Content is unchanged.
        topics_str = ", ".join(sorted(HIGH_IMPACT_TOPICS.intersection(relevance.topics)))
        summary_parts.append(f"Content touches sensitive electoral topic(s): {topics_str}.")
    if is_relevant and factual_claims_count == 0 and not is_abstained:
        summary_parts.append("Content is electoral-relevant but yielded no verifiable factual claims.")
    if triage.uncertainties:
        summary_parts.append(f"Model noted {len(triage.uncertainties)} uncertainty item(s).")
    if not summary_parts:
        summary_parts.append("Standard triage completed without critical escalation triggers.")

    return TriageReviewEscalation(
        content_id=result.content_id,
        should_escalate=should_escalate,
        severity=severity,
        suggested_action=suggested_action,
        reasons=list(dict.fromkeys(reasons)),
        primary_language=language.primary,
        is_language_uncertain=is_lang_uncertain,
        is_abstained=is_abstained,
        extracted_claims_count=total_claims,
        factual_claims_count=factual_claims_count,
        has_high_impact_topic=high_impact,
        unextracted_submission_review=unextracted_submission_review,
        escalation_summary=" ".join(summary_parts),
    )


class ClaimTranslationHandoff(Contract):
    """Typed handoff for claims translated across Nigerian languages.

    Enforces the rule: Consequential electoral claims must never be silently
    translated without preserving original wording, source language, and
    preservation verification.

    HONEST VERIFICATION BOUNDARY:
    Literal token checks (numbers, acronyms, protected spans, negation) verify
    only that specific strings were preserved. They do not constitute semantic
    or named-entity verification. Semantic preservation is NOT guaranteed
    and mandatory human review is always required before public reliance.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    claim_id: UUID
    original_text: str = Field(min_length=1, max_length=2000)
    source_language: SourceLanguage
    target_language: TargetLanguage
    translated_text: BoundedText
    confidence: float = Field(ge=0, le=1)
    is_uncertain: bool
    literal_checks_passed: bool
    literal_failures: list[str]
    model_preservation_report: PreservationChecks | None = None
    ambiguity_flags: list[str]
    semantic_preservation_guaranteed: Literal[False] = False
    requires_human_review: Literal[True] = True
