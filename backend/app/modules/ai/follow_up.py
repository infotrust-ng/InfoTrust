"""Turn a follow-up such as "What about governorship?" into a whole question.

Earlier questions only help to read the new one. They are never evidence: the completed
question goes through the same search and checks as a typed one. A model proposes the
wording, and code accepts it only if every word that matters was said by the person, and
nothing they just said was dropped. Otherwise the question is answered as it was heard.
"""

from __future__ import annotations

import re

from .qa_schemas import EarlierQuestion, ModelFollowUp

MAX_EARLIER = 3
_OPENER = re.compile(
    r"\s*(?:and|but|or|so|then|also|what about|how about|what of|same for|the same|for|in|at|on|yes|no|i mean(?:t)?)\b",
    re.IGNORECASE)
# "And who won it?" completes to "Who won the election?": a whole question needs no link word.
_LINK = re.compile(r"(?:(?:and|but|so|then|also|okay|ok)\b[\s,]+)+", re.IGNORECASE)
# Only words that are English in every language InfoTrust reads: "so" is also Hausa.
_ANY_LANGUAGE_LINK = re.compile(r"(?:(?:and|but|then|also)\b[\s,]+)+", re.IGNORECASE)
_REFERS = re.compile(
    r"\b(?:it|its|that|those|these|this|they|them|their|he|she|him|her|his|then|there|one|ones|same|else|instead"
    r"|again)\b", re.IGNORECASE)
_EXISTS = re.compile(r"\b(?:is|are|was|were|will|if) there\b|\bthere (?:is|are|was|were|will|be)\b", re.IGNORECASE)
# Words that carry no fact: adding or dropping one cannot change what is asked about.
_PLAIN = frozenset((
    "a an the and or but so then also of to for in on at by from with about into as than "
    "is are was were be been being am do does did will would can could should shall may might must has have had "
    "what when where which who whom whose why how many much long far "
    "i me my we us our you your it its that those these this they them their he she him her his there here one ones "
    "same else instead again please ok okay yes yeah oh well just mean meant tell know want say said "
    "happen happens happened take takes taking taken place hold holds held holding s re ll ve d t m").split())
_NEGATION = frozenset("not no never without cannot nor neither none".split())
_ENDINGS = ("s", "es", "d", "ed", "er", "ers", "or", "ors", "ing", "ion", "ions", "al", "ial", "ship", "ships")


def needs_earlier(text: str, earlier: list[EarlierQuestion]) -> bool:
    """Whether this may lean on an earlier question. A whole question costs no extra call."""
    if not earlier:
        return False
    if earlier[-1].asked_back or len(text.split()) <= 3 or _OPENER.match(text):
        return True
    return _REFERS.search(_EXISTS.sub(" ", text)) is not None


def completed_question(text: str, earlier: list[EarlierQuestion], model: ModelFollowUp) -> str | None:
    """The model's whole question if code can vouch for it, else None."""
    full = without_link(model.full_question)
    full = full[:1].upper() + full[1:]
    if model.uncertain or not model.depends_on_earlier or not 3 <= len(full) <= 1000:
        return None
    if full.casefold().strip(" ?.!") == without_link(text).casefold().strip(" ?.!"):
        return None
    now, before, wanted = _words(text), _words(" ".join(item.question for item in earlier)), _words(full)
    said = now | before
    if any(not _known(word, said) for word in wanted):
        return None  # adds something nobody said
    if any(not _known(word, wanted) for word in now):
        return None  # loses something just said
    if _negated(earlier[-1].question) and not (_negated(text) or _negated(full)):
        return None  # "who cannot vote?" must not quietly become "who can vote?"
    return full


def without_link(text: str, *, english: bool = True) -> str:
    """"And who won?" asks what "Who won?" asks: the link word only joins it to what came before."""
    text = " ".join(text.split())
    link = (_LINK if english else _ANY_LANGUAGE_LINK).match(text)
    return text[link.end():] if link else text


def _negated(text: str) -> bool:
    return not _NEGATION.isdisjoint(_words(text))


def _words(text: str) -> set[str]:
    words = re.sub(r"n['’]t\b", " not", re.sub(r"\bcan['’]t\b|\bcannot\b", "can not", text.casefold()))
    return {word for word in re.findall(r"[^\W_]+", words) if word not in _PLAIN}


def _known(word: str, words: set[str]) -> bool:
    if word in words:
        return True
    if word in _NEGATION or any(character.isdigit() for character in word):
        return False
    return any(_same_word(word, other) for other in words)


def _same_word(one: str, two: str) -> bool:
    """governor/governorship or vote/voting, but never Niger/Nigeria."""
    short, long = sorted((one, two), key=len)
    if len(short) < 4:
        return False
    return any(long == stem + ending for stem in {short, short.removesuffix("e")} for ending in _ENDINGS)
