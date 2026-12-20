"""Numbered instructions, taken word for word from an approved source.

A reworded voting step can be wrong in a way no number or name check sees ("put your
thumbprint on the ballot box"). When an answer draws on a numbered list in its source,
the list itself is shown: every step, in order, in the source's own words. The model
only decides that the list answers the question. No model runs here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

# "1 Arrival ...", "2. Verification ...", "6 & 7 Casting ..." at the start of a sentence.
_MARKER = re.compile(r"(?:^|(?<=[.!?:] ))(\d{1,2})\.?(?: ?(?:&|and|-) ?(\d{1,2})\.?)? (?=[A-Z])")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
_LIST_NUMBER = re.compile(r"^\s*(?:[Ss]tep )?\d{1,2}[.:)]?(?: ?(?:&|and|-) ?\d{1,2}[.:)]?)? (?=[A-Z])")
_SPACE = re.compile(r"\s+")
_WORD = re.compile(r"[a-z]+")
_NUMBER = re.compile(r"\d+(?:[.:,]\d+)*")
_TITLE_SMALL = frozenset("a an the of in on at to for and or by with from".split())
_COMMON = frozenset(
    "a an the of in on at to for and or by with from is are be your you it its this that will "
    "then who which as go get into".split())
_ASKS_FOR_STEPS = re.compile(
    r"\b(?:steps?|procedures?|process|guide)\b"
    r"|\bhow (?:do|can|to|does|should|will|i|we|person)\b.{0,40}\bvot(?:e|ing)\b", re.IGNORECASE)
# The bare question only. "How do I vote without a PVC?" needs more than the list.
_HOW_TO_VOTE = re.compile(
    r"(?:please )?(?:(?:what (?:are|is)|tell me|show me|explain) )?(?:the )?"
    r"(?:(?:steps?|procedures?|process)(?: involved)? (?:to|for|of|in) (?:vote|voting|cast(?:ing)? (?:my|a|your) (?:vote|ballot))"
    r"|voting (?:steps?|procedures?|process)"
    r"|how (?:do|can|should|to|does|will)(?: i| we| you| people| voters| someone| a person)? (?:vote|cast (?:my|a|your|their) (?:vote|ballot)))"
    r"(?: (?:at|in|on|during) (?:the |a |my |your )?(?:polling units?|election day|voting day|(?:2027 )?elections?|nigeria))*",
    re.IGNORECASE)
# "Can I vote online?": the first approved step says where voting happens.
_REMOTE_VOTING = re.compile(
    r"(?:(?:can|may|could|will|do|are) (?:i|we|you|people|voters|nigerians|citizens)(?: be)?(?: able to| allowed to)? "
    r"(?:vote|cast (?:my|a|our|your|their) (?:vote|ballot)) {how}"
    r"|is (?:it possible to vote {how}|(?:online|internet|electronic|remote|postal) voting (?:allowed|possible|available))"
    r"|is there (?:any )?(?:online|internet|remote|postal) voting)"
    r"(?: (?:in|for|during|at) (?:the |nigeria'?s? )?(?:2027 )?(?:presidential |general )?(?:elections?|nigeria|2027))*"
    .replace("{how}", r"(?:online|remotely|from home|from abroad|by (?:phone|post|mail|email|sms|text)"
             r"|(?:on|with|using|through|from) (?:my|a|the|your) (?:phone|computer|laptop|internet)"
             r"|(?:on|over|via|through) the internet)"),
    re.IGNORECASE)
MIN_STEPS, MAX_STEPS, MAX_STEP_CHARS = 3, 20, 600


def numbered_steps(text: str | None) -> tuple[str, ...]:
    """The first complete numbered list (1, 2, 3 ...) in a page, or nothing."""
    page = _SPACE.sub(" ", text or "").strip()
    run: list[re.Match] = []
    for match in _MARKER.finditer(page):
        expected = int(run[-1][2] or run[-1][1]) + 1 if run else 1
        if int(match[1]) == expected and len(run) < MAX_STEPS:
            run.append(match)
        elif int(match[1]) == 1 and len(run) < MIN_STEPS:
            run = [match]
    if len(run) < MIN_STEPS:
        return ()
    ends = [match.start() for match in run[1:]] + [len(page)]
    bodies = [page[match.end():end].strip() for match, end in zip(run, ends)]
    # Nothing marks the end of the last step, so it is no longer than the ones before it.
    longest = max(len(_SENTENCE.split(body)) for body in bodies[:-1])
    bodies[-1] = " ".join(_SENTENCE.split(bodies[-1])[:longest])
    if any(not body or len(body) > MAX_STEP_CHARS for body in bodies):
        return ()
    return tuple(_without_heading(body) for body in bodies)


def _without_heading(body: str) -> str:
    """Drop a Title Case heading that the page text runs into the first sentence.

    "Arrival Join the Orderly Queue Arrive at your ..." becomes "Arrive at your ...".
    """
    words = body.split(" ")
    for index, word in enumerate(words[:-2]):
        if not word[:1].isupper():
            if word not in _TITLE_SMALL and word != "&":
                break  # an ordinary sentence: there is no heading to drop
            continue
        following, after = words[index + 1], words[index + 2]
        starts = following[:1].islower() and (following not in _TITLE_SMALL or after[:1].islower())
        if word == "The" or starts:  # titles write "the" in small letters
            return " ".join(words[index:])
    return body


def asks_how_to_vote(question: str) -> bool:
    return _HOW_TO_VOTE.fullmatch(_SPACE.sub(" ", question).strip(" ?.!")) is not None


def asks_remote_voting(question: str) -> bool:
    return _REMOTE_VOTING.fullmatch(_SPACE.sub(" ", question).strip(" ?.!")) is not None


def are_voting_steps(steps: Sequence[str]) -> bool:
    """Whether a list is about casting a vote, and not, say, downloading a card."""
    text = " ".join(steps).casefold()
    return "ballot" in text and "polling unit" in text


def _key_words(text: str) -> set[str]:
    words = (w for w in _WORD.findall(text.casefold()) if len(w) > 2 and w not in _COMMON)
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words}


def _step_for(statement: str, steps: Sequence[str]) -> int | None:
    statement = _LIST_NUMBER.sub("", statement)  # "2 Verification ..." copied with its number
    words = _key_words(statement)
    if len(words) < 2:
        return None
    numbers = set(_NUMBER.findall(statement))
    shares = [len(words & _key_words(step)) / len(words)
              if numbers <= set(_NUMBER.findall(step)) else 0.0 for step in steps]
    best = max(range(len(steps)), key=shares.__getitem__)
    return best if shares[best] > 0.5 else None


def use_source_steps(question: str, statements: Sequence[str], steps: Sequence[str]) -> list[str | int]:
    """What to show: kept statements as text, and source steps by their index.

    The whole list replaces the statements that reword it when the question asks for
    steps, or when the answer covers most of a short list anyway. Otherwise only a
    statement that quotes part of a step is completed to the full step.
    """
    if not steps:
        return list(statements)
    found = [_step_for(text, steps) for text in statements]
    distinct = {index for index in found if index is not None}
    if len(distinct) >= 3 or (distinct and _ASKS_FOR_STEPS.search(question)):
        shown: list[str | int] = []
        for text, index in zip(statements, found):
            if index is None:
                shown.append(text)
            elif not any(isinstance(item, int) for item in shown):
                shown.extend(range(len(steps)))
        return shown
    result: list[str | int] = []
    for text in statements:
        quoted = _SPACE.sub(" ", text).strip().rstrip(".").casefold()
        index = next((i for i, step in enumerate(steps) if quoted in step.casefold()), None)
        item: str | int = text if index is None else index
        if item not in result:
            result.append(item)
    return result
