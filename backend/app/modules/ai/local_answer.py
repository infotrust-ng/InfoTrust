"""The checked answer, worded wholly in the language the person used.

All or nothing: if any statement has no accepted translation, or a safety note has no
wording in that language, there is no local version and the English one is used. A
warning is never dropped to keep an answer in one language.
"""

from __future__ import annotations

from .local_phrases import PHRASES, card_labels, phrase
from .qa_schemas import QAResponse
from .spoken_answer import UNDATED_GUIDANCE

# Said aloud. The other caveats are shown on the screen only.
_SPOKEN_CAVEATS = ("mock_data", "high_impact", "uncertain_answer", "related_under_review")


def _question_back(lang: str, kind: str) -> str | None:
    return phrase(lang, f"ask.{kind}") or phrase(lang, kind)


def local_spoken_answer(response: QAResponse) -> str | None:
    """The text to speak in the person's language, or None to use English."""
    lang = response.original_language
    if lang not in PHRASES:
        return None
    if any(item.translation is None or item.translation.lang != lang for item in response.statements):
        return None
    said: list[str | None] = []
    if response.clarifications:
        said += [_question_back(lang, item.kind) for item in response.clarifications]
    elif not response.statements or response.outcome == "partially_answered":
        said.append(phrase(lang, f"headline.{response.outcome}"))
    sources = {source.evidence_id: source for source in response.sources}
    named = None
    for statement in response.statements:
        by = phrase(lang, "and").join(dict.fromkeys(
            phrase(lang, "our_report") if sources[item].kind == "published_report" else sources[item].publisher
            for item in statement.source_ids))
        if statement.outdated:
            said.append(phrase(lang, "outdated"))
        lead = phrase(lang, "according_to").format(by=by) if by != named else ""
        named = by
        said.append(lead + statement.translation.text)
    if response.statements:
        for source in response.sources:
            if source.temporal_status in ("withdrawn", "future") or source.report_finding:
                return None  # these notes change what the answer means and exist in English only
            if source.superseded:
                said.append(phrase(lang, "superseded"))
    fixed = {caveat.text.text for caveat in response.caveats}
    if any(block.role == "caveat" and block.text.text not in fixed and block.text.text != UNDATED_GUIDANCE
           for block in response.display):
        return None  # a note about which dates or records apply, in English only
    said += [phrase(lang, f"caveat.{caveat.key}") for caveat in response.caveats
             if caveat.key in _SPOKEN_CAVEATS and (response.statements or caveat.key == "mock_data")]
    if any(not text for text in said):
        return None
    return " ".join(dict.fromkeys(said))


def local_wording(response: QAResponse) -> dict | None:
    """Headline, questions back, notices, the whole answer and the card's labels for the screen; None for English.

    ``answer`` is what would be said aloud, for a language whose voice is switched off. It is
    None when part of the answer exists in English only.
    """
    lang = response.original_language
    if lang not in PHRASES:
        return None
    return {
        "language": lang,
        "headline": phrase(lang, f"headline.{response.outcome}") or response.headline.text,
        "clarifications": [_question_back(lang, item.kind) or item.prompt.text for item in response.clarifications],
        "caveats": [phrase(lang, f"caveat.{item.key}") or item.text.text for item in response.caveats],
        "answer": local_spoken_answer(response),
        "labels": card_labels(lang),
    }
