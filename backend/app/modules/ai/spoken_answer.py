"""What the voice says: the checked answer, worded for listening.

The screen shows the headline, every source with its date and every warning. Reading all
of that aloud sounds like a form, so the voice names the source and gives the answer.
Code joins sentences that were already checked; no model rewrites them. Anything that
changes what the answer means, such as a replaced or withdrawn source, is still spoken.
"""

from __future__ import annotations

from .qa_schemas import AnswerSource, CaveatKey, Outcome, QAResponse
from .qa_validation import spoken_date

UNDATED_GUIDANCE = "The source does not specify when this guidance took effect."

_NO_ANSWER: dict[Outcome, str] = {
    "insufficient_evidence": "I couldn't find that in our approved sources. That doesn't mean it's false.",
    "out_of_scope": "I can only help with questions about the election.",
    "unavailable": "I couldn't answer that safely just now. Please try again in a moment.",
}
_CAVEATS: dict[CaveatKey, str] = {
    "mock_data": "This is test data, not a real answer.",
    "high_impact": "Please check the official source before you act on this.",
    "uncertain_answer": "Our sources may not fully answer this.",
    "related_under_review": "Some related reports are still being checked.",
}
# Words that only start a sentence. A name or an abbreviation keeps its capital.
_LOWER = frozenset("a all an any at each if in it no on the there they this to voters voting you your".split())


def spoken_answer(response: QAResponse) -> str:
    """The text to speak. Always English: translations are shown, never read out."""
    said: list[str] = []
    if response.clarifications:
        said += [prompt.prompt.text for prompt in response.clarifications]
    elif not response.statements:
        said.append(_NO_ANSWER.get(response.outcome, response.headline.text))
    if response.outcome == "partially_answered":
        said.append("Our sources only answer part of that.")
    sources = {source.evidence_id: source for source in response.sources}
    named = None
    for statement in response.statements:
        by = _named([sources[item] for item in statement.source_ids])
        text = statement.text.text
        if by != named:
            # "INEC's published last day was ..." and "INEC has extended ..." name the source already.
            text = text if text.startswith(("INEC's ", "INEC has ")) else f"According to {by}, {_continue(text)}"
            named = by
        said.append(f"This may be out of date. {text}" if statement.outdated else text)
    if response.statements:
        said += [note for source in response.sources for note in _notes(source)]
    shown = {caveat.text.text for caveat in response.caveats}
    said += [block.text.text for block in response.display if block.role == "caveat"
             and block.text.text not in shown and block.text.text != UNDATED_GUIDANCE]
    said += [_CAVEATS[caveat.key] for caveat in response.caveats if caveat.key in _CAVEATS
             and (response.statements or caveat.key == "mock_data")]
    return " ".join(dict.fromkeys(said))


def _named(sources: list[AnswerSource]) -> str:
    names = list(dict.fromkeys(
        "our published report" if source.kind == "published_report" else source.publisher for source in sources))
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _continue(text: str) -> str:
    first = text.split(maxsplit=1)[0]
    return text[0].lower() + text[1:] if first.casefold() in _LOWER else text


def _notes(source: AnswerSource) -> list[str]:
    notes = []
    if source.superseded:
        notes.append("That source has been replaced by a newer one.")
    if source.temporal_status == "withdrawn":
        notes.append("The correction was withdrawn.")
    elif source.temporal_status == "future" and source.effective_from:
        notes.append(f"This takes effect on {spoken_date(source.effective_from)}.")
    if source.report_finding:
        notes.append(source.report_finding.text)
    return notes
