"""Shared case builder for the Phase 1 RAG evaluation sets."""

from __future__ import annotations


def c(
    id, group, question, rewrite, expected_evidence, expected_fact="", *,
    underlying_claim="", language="en", selected_language=None,
    expected_outcome="answered", require_all=False, forbidden_regex="",
    distractor_evidence=(), held_out=False, provenance="genuine_published_record",
    notes="", expect_translation=False,
):
    return {
        "id": id,
        "group": group,
        "language": language,
        "selected_language": selected_language,
        "question": question,
        "rewrite": rewrite,
        "expected_evidence": list(expected_evidence),
        "require_all": require_all,
        "expected_fact": expected_fact,
        "forbidden_regex": forbidden_regex,
        "distractor_evidence": list(distractor_evidence),
        "expected_outcome": expected_outcome,
        "underlying_claim": underlying_claim or id,
        "held_out": held_out,
        "provenance": provenance,
        "notes": notes,
        "expect_translation": expect_translation,
    }
