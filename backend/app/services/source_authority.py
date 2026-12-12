"""Transparent source-authority classification and ranking weights.

Authority is a ranking feature, never a substitute for relevance or factual
sufficiency. Classification uses explicit provenance fields already present in
the source/document/report records; it does not infer political alignment.
"""

from __future__ import annotations

import re

from app.modules.ai.qa_schemas import SourceAuthority

_CORRECTION = re.compile(
    r"\b(correction|corrected|revised|reschedul(?:e|ed)|errata|addendum|supersed(?:e|ed)|updated)\b",
    re.IGNORECASE,
)
_FACT_CHECK = re.compile(
    r"\b(fact[- ]?check|debunk|fake|misleading|no evidence|disown|fabricated|rumou?r)\b",
    re.IGNORECASE,
)
_SYNTHETIC = re.compile(r"\b(synthetic|audit\.invalid)\b", re.IGNORECASE)


def classify_source(
    *,
    kind: str,
    source_type: str | None,
    source_name: str | None,
    publisher: str | None,
    title: str | None,
    url: str | None,
    report_label: str | None = None,
) -> SourceAuthority:
    haystack = " ".join(
        value for value in (source_name, publisher, title, url) if value
    )
    if kind == "unreviewed_assessment":
        return "unreviewed"
    if kind == "published_report":
        return "reviewed_fact_check"
    if (source_type or "").casefold() in {"synthetic", "fixture"}:
        return "synthetic"
    if _SYNTHETIC.search(haystack):
        return "synthetic"

    source_type = (source_type or "").casefold()
    if source_type == "official":
        return "official_correction" if _CORRECTION.search(haystack) else "primary_official"
    if source_type in {"media", "civil_society"}:
        if _FACT_CHECK.search(haystack) or (source_name or "").casefold() == "africa check":
            return "reviewed_fact_check"
        return "reviewed_secondary"
    return "unknown"


def authority_weight(
    authority: SourceAuthority | None,
    *,
    intent: str | None,
    requested_facts: set[str] | None = None,
) -> float:
    """Small ranking boost; it cannot overcome a missing requested fact."""
    administrative = intent in {
        "election_schedule",
        "polling_procedure",
        "voter_registration",
    }
    if administrative:
        return {
            "primary_official": 3.0,
            "official_correction": 3.2,
            "historical_record": 1.0,
            "reviewed_fact_check": 0.8,
            "reviewed_secondary": 1.2,
            "unknown": 0.0,
            "unreviewed": -100.0,
            "synthetic": -100.0,
        }.get(authority or "unknown", 0.0)
    return {
        "primary_official": 1.2,
        "official_correction": 1.5,
        "historical_record": 1.0,
        "reviewed_fact_check": 2.0,
        "reviewed_secondary": 1.5,
        "unknown": 0.0,
        "unreviewed": -100.0,
        "synthetic": -100.0,
    }.get(authority or "unknown", 0.0)
