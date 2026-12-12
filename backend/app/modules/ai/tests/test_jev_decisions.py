"""Typed decision-service contracts: build + parse, thresholds, and validation."""

from __future__ import annotations

import pytest

from app.modules.ai import jev_decisions as d
from app.modules.ai.jev_schemas import (
    JEVChoiceAnswer,
    JEVChoiceQuestion,
    JEVNoulAnswer,
    JEVNoulQuestion,
    JEVScoreAnswer,
    JEVScoreQuestion,
)
from app.modules.ai.providers.jev import JEVProviderError


def _noul(value: float) -> JEVNoulAnswer:
    return JEVNoulAnswer(noul=value)


def _choice(choice: str, probability: float, options: dict[str, str], confidence: float) -> JEVChoiceAnswer:
    rest = (1.0 - probability) / max(1, len(options) - 1)
    probabilities = {option: (probability if option == choice else round(rest, 6)) for option in options}
    return JEVChoiceAnswer(choice=choice, confidence=confidence, probabilities=probabilities)


def _score(level: int, confidence: float, n: int = 4) -> JEVScoreAnswer:
    probabilities = {str(i): (0.9 if i == level else 0.1 / (n - 1)) for i in range(n)}
    legend = {str(i): f"level {i}" for i in range(n)}
    return JEVScoreAnswer(score=float(level), confidence=confidence, legend=legend, probabilities=probabilities)


# --------------------------------------------------------------------------
# Builders produce the documented primitives with closed option sets
# --------------------------------------------------------------------------

def test_builders_return_documented_primitive_types():
    assert isinstance(d.build_intent_questions()["intent"], JEVChoiceQuestion)
    assert isinstance(d.build_document_type_questions()["document_type"], JEVChoiceQuestion)
    assert isinstance(d.build_relevance_questions()["relevant"], JEVNoulQuestion)
    assert isinstance(d.build_support_questions()["supports"], JEVNoulQuestion)
    assert isinstance(d.build_contradiction_questions()["contradicts"], JEVNoulQuestion)
    assert isinstance(d.build_completeness_questions()["completeness"], JEVScoreQuestion)
    assert isinstance(d.build_injection_questions()["injection"], JEVNoulQuestion)
    assert isinstance(d.build_review_routing_questions()["requires_human_review"], JEVNoulQuestion)


# --------------------------------------------------------------------------
# Intent classification
# --------------------------------------------------------------------------

def test_intent_parse_selects_and_abstains():
    options = d.INTENT_OPTIONS
    clear = d.parse_intent({"intent": _choice("election_schedule", 0.9, options, 0.8)})
    assert (clear.intent, clear.abstained) == ("election_schedule", False)

    low_prob = d.parse_intent({"intent": _choice("results", 0.55, options, 0.7)})
    assert low_prob.abstained is True

    low_conf = d.parse_intent({"intent": _choice("results", 0.8, options, 0.3)})
    assert low_conf.abstained is True


def test_intent_rejects_out_of_criteria_and_wrong_type():
    options = d.INTENT_OPTIONS
    with pytest.raises(JEVProviderError):
        d.parse_intent({"intent": _choice("not_a_real_intent", 0.9, {"not_a_real_intent": "x", "y": "z"}, 0.8)})
    with pytest.raises(JEVProviderError):
        d.parse_intent({"intent": _noul(0.9)})  # wrong answer type
    with pytest.raises(JEVProviderError):
        d.parse_intent({})  # missing answer


# --------------------------------------------------------------------------
# Document type
# --------------------------------------------------------------------------

def test_document_type_parse():
    options = d.DOCUMENT_TYPE_OPTIONS
    parsed = d.parse_document_type({"document_type": _choice("guideline", 0.88, options, 0.9)})
    assert (parsed.document_type, parsed.abstained) == ("guideline", False)


# --------------------------------------------------------------------------
# Noul decisions honour the 0.3/0.7 band (never rounded)
# --------------------------------------------------------------------------

def test_relevance_band_is_abstention_not_rounding():
    assert d.parse_relevance({"relevant": _noul(0.95)}).relevant is True
    assert d.parse_relevance({"relevant": _noul(0.05)}).relevant is False
    ambiguous = d.parse_relevance({"relevant": _noul(0.5)})
    assert ambiguous.abstained is True


def test_support_and_contradiction_parse():
    assert d.parse_support({"supports": _noul(0.9)}).supports is True
    assert d.parse_contradiction({"contradicts": _noul(0.1)}).contradicts is False
    assert d.parse_contradiction({"contradicts": _noul(0.55)}).abstained is True


# --------------------------------------------------------------------------
# Completeness (Score) — rubric level vs factual confidence
# --------------------------------------------------------------------------

def test_completeness_separates_rubric_from_confidence():
    full = d.parse_completeness({"completeness": _score(3, 0.9)})
    assert full.level == 3.0 and full.sufficient is True and full.abstained is False

    partial = d.parse_completeness({"completeness": _score(1, 0.9)})
    assert partial.sufficient is False

    split = d.parse_completeness({"completeness": _score(2, 0.2)})
    assert split.abstained is True


# --------------------------------------------------------------------------
# Injection and review routing
# --------------------------------------------------------------------------

def test_injection_parse():
    assert d.parse_injection({"injection": _noul(0.99)}).injection is True
    assert d.parse_injection({"injection": _noul(0.4)}).abstained is True


def test_review_routing_parse():
    assert d.parse_review_routing({"requires_human_review": _noul(0.9)}).requires_review is True
    assert d.parse_review_routing({"requires_human_review": _noul(0.2)}).requires_review is False
