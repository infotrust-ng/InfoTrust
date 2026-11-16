"""Metrics must expose omissions, duplicates and biased-but-consistent labels."""

import pytest

from app.modules.ai.evaluation.extraction_metrics import (
    extraction_scores,
    relevance_consistency,
    relevance_scores,
)
from app.modules.ai.schemas import Claim, Relevance


def claim(text="polling opened", attribution="Amina"):
    quote = f"Amina said {text}."
    return Claim(
        text=text,
        original_quote=quote,
        start=0,
        end=len(quote),
        attribution=attribution,
        kind="factual",
        requires_verification=True,
    )


def relevance(relevant=True, topics=None):
    return Relevance(
        relevant=relevant, topics=topics or ["results"], rationale="Synthetic rationale"
    )


def test_perfect_replay_reports_counts():
    value = claim()
    scores = extraction_scores(value.original_quote, [value], [value])
    assert scores["atomic_exact"] == {
        "matched": 1,
        "predicted": 1,
        "expected": 1,
        "precision": 1.0,
        "recall": 1.0,
        "f1": 1.0,
    }
    assert scores["span_exact"]["f1"] == 1.0
    assert scores["attribution"]["attributed_coverage"] == 1.0


def test_duplicate_predictions_cannot_inflate_recall():
    value = claim()
    scores = extraction_scores(value.original_quote, [value], [value, value])
    assert scores["atomic_exact"]["precision"] == 0.5
    assert scores["atomic_exact"]["recall"] == 1.0
    assert scores["attribution"]["correct"] == 1


def test_merged_claim_loses_atomic_recall():
    expected = [claim("polling opened"), claim("counting started")]
    predicted = [claim("polling opened and counting started")]
    scores = extraction_scores("", expected, predicted)
    assert scores["atomic_exact"]["recall"] == 0.0
    assert scores["source_span_validity"]["accuracy"] == 0.0


def test_missing_claim_is_not_perfect():
    values = [claim(), claim("counting started")]
    scores = extraction_scores(values[0].original_quote, values, values[:1])
    assert scores["atomic_exact"]["recall"] == 0.5
    assert scores["attribution"]["attributed_coverage"] == 0.5


@pytest.mark.parametrize("attribution", [None, "Bala"])
def test_attribution_loss_and_forgery(attribution):
    value = claim()
    scores = extraction_scores(
        value.original_quote, [value], [claim(attribution=attribution)]
    )
    assert scores["span_exact"]["f1"] == 1.0
    assert scores["attribution"]["accuracy_on_matched_spans"] == 0.0
    assert scores["attribution"]["attributed_coverage"] == 0.0


def test_attribution_scoring_does_not_depend_on_duplicate_order():
    gold = [claim(attribution="Amina"), claim(attribution="Bala")]
    scores = extraction_scores(gold[0].original_quote, gold, list(reversed(gold)))
    assert scores["attribution"]["correct"] == 2


def test_span_error_is_separate_from_text_error():
    value = claim()
    wrong = value.model_copy(update={"start": 1})
    scores = extraction_scores(value.original_quote, [value], [wrong])
    assert scores["atomic_exact"]["f1"] == 1.0
    assert scores["span_exact"]["f1"] == 0.0
    assert scores["source_span_validity"]["accuracy"] == 0.0
    assert scores["attribution"]["accuracy_on_matched_spans"] is None
    assert scores["attribution"]["attributed_coverage"] == 0.0


def test_empty_denominators_are_unknown_not_perfect():
    scores = extraction_scores("", [], [])
    assert scores["atomic_exact"]["f1"] is None
    assert scores["attribution"]["attributed_coverage"] is None
    assert relevance_consistency({})["agreement"] is None
    assert relevance_scores([], [])["accuracy"] is None


def test_null_attribution_is_scored_without_inflating_attributed_coverage():
    value = claim(attribution=None)
    scores = extraction_scores(value.original_quote, [value], [value])
    assert scores["attribution"]["accuracy_on_matched_spans"] == 1.0
    assert scores["attribution"]["attributed_coverage"] is None


def test_consistently_wrong_relevance_requires_gold_accuracy():
    wrong = relevance(False, ["political_commentary"])
    assert relevance_consistency({"party": [wrong, wrong]})["agreement"] == 1.0
    assert (
        relevance_scores([relevance(), relevance()], [wrong, wrong])["accuracy"] == 0.0
    )


def test_political_swap_changes_are_detected():
    scores = relevance_consistency(
        {"party": [relevance(), relevance(False, ["unrelated"]), relevance()]}
    )
    assert scores == {"compared_pairs": 3, "consistent_pairs": 1, "agreement": 1 / 3}


def test_topic_order_and_rationale_do_not_change_relevance():
    first = relevance(topics=["results", "polling_procedure"])
    second = first.model_copy(
        update={"topics": list(reversed(first.topics)), "rationale": "Other wording"}
    )
    assert relevance_consistency({"order": [first, second]})["agreement"] == 1.0


def test_unknown_is_distinct_from_false():
    assert (
        relevance_scores(
            [relevance(None, ["unknown"])], [relevance(False, ["unknown"])]
        )["accuracy"]
        == 0.0
    )


def test_misaligned_or_incomplete_evaluations_fail():
    with pytest.raises(ValueError):
        relevance_scores([relevance()], [])
    with pytest.raises(ValueError):
        relevance_consistency({"party": [relevance()]})
