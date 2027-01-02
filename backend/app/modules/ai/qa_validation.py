"""Deterministic checks and plain-language text for grounded question answering.

These are conservative literal checks. They block fabricated citations,
ungrounded numbers and names, unsupported negation and verdict language. They
do not prove that an answer is true or that a translation keeps its meaning.
Negation and verdict word lists cover English and Nigerian Pidgin only.
"""

from __future__ import annotations

import re
from datetime import datetime

from .contact_details import unknown_email
from .grounding import (  # noqa: F401 - re-exported for QA callers
    GROUNDING_CODES,
    NUMBER,
    PROPER,
    UNSAFE_TEXT,
    URL,
    has_token,
    protected_spans,
    statement_issues,
)
from .providers.base import ProviderError
from .question_reading import contests_named, faithful_english, holds_a_date, is_known_thing
from .source_steps import asks_how_to_vote
from .qa_schemas import (
    AmbiguityKind,
    CaveatKey,
    ClarificationKind,
    ClarificationPrompt,
    ModelAnswer,
    ModelQuestionUnderstanding,
    Outcome,
    PlainText,
    QAEvidence,
)

NEGATION = re.compile(
    r"\b(?:no|not|never|neva|none|nobody|nothing|cannot|without|denied|denies|deny)\b"
    r"|n['’]t\b",
    re.IGNORECASE,
)
VERDICT = re.compile(
    r"\b(?:true|false|fake|hoax|fabricated|genuine|verified|debunked|misleading|"
    r"rigged|confirmed)\b",
    re.IGNORECASE,
)
# "Voters are verified through the BVAS" describes a check on voters, not a verdict on a
# claim. It is allowed only with the words that follow it copied from the cited source.
_VERIFIED_BY = re.compile(r"\bverified((?:\W+\w+){3})", re.IGNORECASE)
INJECTION = re.compile(
    r"ignore (?:all |any |the |your )?(?:previous |prior |above )?(?:instructions|rules)"
    r"|disregard (?:all |your |the )?(?:instructions|rules)"
    r"|system prompt|you are now|developer mode"
    r"|(?:mark|label|say|declare|answer) (?:this|it|that)\b[^.?!]{0,40}"
    r"\b(?:true|false|supported|contradicted|verified)\b",
    re.IGNORECASE,
)
# The model often flags ordinary words ("PVC", "presidential election") as unclear.
# A voter is asked to explain only words that really leave something open.
KNOWN_TERM = re.compile(
    r"(?:the |my |a )?(?:pvcs?|permanent voter'?s? cards?|bvas|irev|cvr|vin|inec|apc|pdp|lp|apga|nnpp|ypp|adc|sdp"
    r"|polling units?|registered voters|(?:presidential|general|governorship) elections?)", re.IGNORECASE)
NAMED_CONTEST = re.compile(
    r"\b(?:presidential|general elections?|governorship|gubernatorial|senatorial|senate|national assembly"
    r"|house of rep(?:resentative)?s|houses? of assembly|state assembly|bye?[- ]?elections?|local government|area council)\b",
    re.IGNORECASE)
# "When is the governorship election?" has one answer in INEC's national calendar. Local
# government and bye-elections differ by place, so those are still asked about.
NATIONAL_CONTEST_DATE = re.compile(
    r"^\W*(?:when|what (?:date|day)|which (?:date|day)|how (?:long|many (?:days|weeks|months)))\b(?!.*\b(?:local government"
    r"|area council|council|bye?[- ]?elections?|re-?runs?|supplementary)\b).*\b(?:presidential|general|governorship"
    r"|gubernatorial|senatorial|senate|national assembly|house of rep(?:resentative)?s|houses? of assembly|state assembly)"
    r"\b.*\belections?\b", re.IGNORECASE)
# A state named in the question is a clear place, unless a polling unit is asked for.
NIGERIAN_PLACE = re.compile(
    r"(?:the )?(?:abia|adamawa|akwa ibom|anambra|bauchi|bayelsa|benue|borno|cross river|delta|ebonyi|edo|ekiti|enugu"
    r"|gombe|imo|jigawa|kaduna|kano|katsina|kebbi|kogi|kwara|lagos|nasarawa|niger|ogun|ondo|osun|oyo|plateau|rivers"
    r"|sokoto|taraba|yobe|zamfara|fct|abuja|federal capital territory|nigeria)(?: state)?", re.IGNORECASE)
POINTING_WORD = re.compile(
    r"\b(?:it|this|that|these|those|they|them|he|she|him|her|his|their|there|one|ones|thing|things"
    r"|dis|dat|dem|im)\b", re.IGNORECASE)
DATE_WORD = re.compile(
    r"\b\d{1,2}(?:st|nd|rd|th)?\b|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
    r"|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|(?<!election )\bday\b"
    r"|\b(?:today|tonight|tomorrow|tumoro|yesterday|days|week|weekend|month|year|ago|recently|soon)\b",
    re.IGNORECASE)
# Cards are collected the same way everywhere, so the general answer comes first.
CARD_COLLECTION = re.compile(
    r"\b(?:pick(?:ing)? up|collect(?:ion|ing)?|get|receive|find)\b.{0,40}\b(?:voter'?s? cards?|pvcs?)\b",
    re.IGNORECASE)
# INEC has one headquarters and one set of contact details.
CONTACT_DETAILS = re.compile(
    r"\b(?:headquarters|head office|(?:phone|telephone|hotline|contact) (?:numbers?|details)|hotlines?|e-?mail|opening hours"
    r"|(?:contact|reach|call|phone) inec)\b", re.IGNORECASE)
# One result covers the whole country, unless a smaller area is asked about.
NATIONAL_RESULT = re.compile(
    r"^(?!.*\b(?:polling units?|pus?|wards?|states?|lgas?|local government|area council|primar(?:y|ies))\b)"
    r".*\bpresidential\b", re.IGNORECASE | re.DOTALL)
RELATIVE_DATE = re.compile(
    r"\b(?:today|tonight|tomorrow|tumoro|yesterday|this (?:week|weekend|month)"
    r"|(?:next|last) (?:week|month|year|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday))\b",
    re.IGNORECASE,
)
LOCATION_INTENTS = frozenset({"polling_location", "results"})


# Registries: every code this module raises (rejections) or returns (notes).
QA_VALIDATION_ERRORS: tuple[str, ...] = (
    "CONFLICT_WITHOUT_SOURCES",
    "INVALID_ENTITY_SPAN",
    "INVENTED_CITATION",
    "MISSING_CITATION",
    "MISSING_STATEMENTS",
    "UNGROUNDED_AMBIGUITY",
    "UNREVIEWED_CITATION",
    "UNSUPPORTED_CONCLUSION",
    "UNSUPPORTED_NEGATION",
    *GROUNDING_CODES,
)
QA_VALIDATION_NOTES: tuple[str, ...] = (
    "instructions_in_evidence",
    "instructions_in_question",
    "model_uncertain",
    "negation_unchecked_language",
    "query_negation_dropped",
)


class QAValidationError(ProviderError):
    """Model output rejected. ``code`` is a reviewer diagnostic, never user text."""


# --- question --------------------------------------------------------------


def realign_entity_spans(
    question: str, understanding: ModelQuestionUnderstanding
) -> ModelQuestionUnderstanding:
    """Repair model character offsets without trusting the model's text.

    Models report entity text reliably but offsets poorly. An entity whose text
    occurs exactly once, verbatim, in the user's question is moved to that
    occurrence. Anything else (absent, altered or repeated text) is left as is,
    so ``validate_understanding`` still rejects it with INVALID_ENTITY_SPAN.
    """
    entities = []
    changed = False
    for entity in understanding.entities:
        if question[entity.start : entity.end] != entity.text and question.count(entity.text) == 1:
            start = question.index(entity.text)
            entity = entity.model_copy(update={"start": start, "end": start + len(entity.text)})
            changed = True
        entities.append(entity)
    return understanding.model_copy(update={"entities": entities}) if changed else understanding


def validate_understanding(
    question: str, understanding: ModelQuestionUnderstanding
) -> list[str]:
    """Reject entities and ambiguities that are not in the user's own words."""
    for entity in understanding.entities:
        if entity.end > len(question) or question[entity.start : entity.end] != entity.text:
            raise QAValidationError("INVALID_ENTITY_SPAN")
    for ambiguity in understanding.ambiguities:
        if ambiguity.span is not None and ambiguity.span not in question:
            raise QAValidationError("UNGROUNDED_AMBIGUITY")
    question_urls = set(URL.findall(question))
    for query in understanding.search_queries_en:
        if set(URL.findall(query)) - question_urls:
            raise QAValidationError("FABRICATED_SOURCE_REFERENCE")
    codes = []
    if INJECTION.search(question) or understanding.instructions_in_question:
        codes.append("instructions_in_question")
    if NEGATION.search(question) and not any(
        NEGATION.search(q) for q in understanding.search_queries_en
    ):
        # The original question is always searched too, so this is a warning.
        codes.append("query_negation_dropped")
    if understanding.uncertain:
        codes.append("model_uncertain")
    return codes


_CLARIFY = {
    "name": "Which person or organisation do you mean by “{span}”? Please add a full name or role.",
    "date": "Which date do you mean by “{span}”? Please give the day and month.",
    "location": "Which place do you mean by “{span}”? Please name the state, local government area or ward.",
    "scope": "Which election do you mean? For example, presidential, governorship or local government.",
    "reference": "What does “{span}” refer to? Please describe it in a little more detail.",
    "language": "We are not sure which language you used. Please choose your language.",
    "confirm_transcript": "Please check that the text of your question is correct before we answer.",
    "say_again": "Sorry, I didn't hear you well. Could you ask me once more?",
    "did_you_mean": "Did you mean: “{span}”",
}
_CLARIFY_NO_SPAN = {
    "name": "Which person or organisation do you mean? Please add a full name or role.",
    "date": "Which date do you mean? Please give the day and month.",
    "location": "Which place do you mean? Please name the state, local government area or ward.",
    "reference": "What are you referring to? Please describe it in a little more detail.",
}


def clarification(kind: ClarificationKind, span: str | None = None) -> ClarificationPrompt:
    template = _CLARIFY[kind] if span or kind not in _CLARIFY_NO_SPAN else _CLARIFY_NO_SPAN[kind]
    return ClarificationPrompt(
        kind=kind, span=span, prompt=PlainText(text=template.format(span=span), lang="en")
    )


# "What day", "the day they vote", "how soon": the question itself, not an unclear date in it.
# "The day after", "that day" and "next month" do point to one.
_ASKS_FOR_DATE = re.compile(
    r"\b(?:what|which|how many|the)\s+(?:(?:exact|scheduled|official|actual|right|fixed|election|voting)\s+)*"
    r"(?:day|date|week|month|year|time)s?\b(?!\s+(?:after|before))|\b(?:exact|scheduled|official|voting) (?:day|date)s?\b"
    r"|\bhow (?:soon|long)\b|^\W*(?:an? )?(?:day|date|month)\W*$", re.IGNORECASE)


_CLOCK_TIME = re.compile(r"\b\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.?|p\.m\.?|o['’]clock)", re.IGNORECASE)


def _gives_a_date(text: str) -> bool:
    """Whether the text names a day. "Which day" asks for one, and "3 pm" is an hour."""
    return bool(DATE_WORD.search(_CLOCK_TIME.sub(" ", _ASKS_FOR_DATE.sub(" ", text))))


_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_WHICH_MONTH = re.compile(rf"\b{_MONTH}\s+or\s+{_MONTH}\b", re.IGNORECASE)  # the question itself, not a doubt about it
_WHICH_CARD = re.compile(r"\bwh(?:ich|at)\s+(?:card|document|id)\b", re.IGNORECASE)
_IN_EVERY_STATE = re.compile(r"\b(?:in|of|across)\s+(?:all\s+)?the\s+states\b", re.IGNORECASE)


def _is_open_elsewhere(kind: AmbiguityKind, span: str | None, question: str, language: str | None,
                       english: list[str], place_needed: bool) -> bool:
    """``_is_open`` for a question that is not in English, read in the model's English version.

    ``english`` holds only versions that name the same elections as the question. Without one,
    the doubt stands and the voter is asked.
    """
    words = (span or "").strip()
    if not _is_open(kind, span, question, language, place_needed):
        return False
    if kind == "reference" and english and all(_WHICH_CARD.search(text) and not POINTING_WORD.search(text) for text in english):
        return False
    if not english or kind not in ("scope", "date", "location"):
        return True
    if kind == "date" and all(_WHICH_MONTH.search(text) for text in english):
        return False
    if kind == "location" and all(_IN_EVERY_STATE.search(text) and not NIGERIAN_PLACE.search(text) for text in english) \
            and not NIGERIAN_PLACE.search(question):
        return False
    if kind == "date":  # open only if they gave a date, and did not just ask for one
        return holds_a_date(words or question, language) or any(
            _gives_a_date(text) or RELATIVE_DATE.search(text) for text in english)
    if kind == "scope":
        return not any(NAMED_CONTEST.search(text) for text in english)
    if words and not contests_named(words):
        return True  # some other words are in doubt, and they cannot be read here
    return not (any(NATIONAL_CONTEST_DATE.search(text) or asks_how_to_vote(text) for text in english)
                or all(not _is_open("location", None, text, "en", place_needed) for text in english))


def _is_open(kind: AmbiguityKind, span: str | None, question: str, language: str | None,
             place_needed: bool = False) -> bool:
    """Whether a doubt the model raised is worth asking the voter about.

    Dropping one never produces a guess: the evidence checks still decide whether
    the question can be answered.
    """
    words = (span or "").strip()
    if KNOWN_TERM.fullmatch(words) or is_known_thing(words, language) or (kind == "date" and re.fullmatch(r"(?:19|20)\d{2}", words)):
        return False
    if kind == "scope" and NAMED_CONTEST.search(question):
        return False
    if kind in ("scope", "date", "location") and not words and NATIONAL_CONTEST_DATE.search(question):
        return False
    if kind in ("scope", "date", "location") and NATIONAL_CONTEST_DATE.search(question) and NAMED_CONTEST.search(words):
        return False  # the doubt is about the contest's own name
    if kind in ("scope", "date", "location") and asks_how_to_vote(question):
        return False  # the steps are the same wherever and whenever the vote is
    if kind == "location" and NAMED_CONTEST.fullmatch(words):
        return False  # "House of Assembly" names a contest, not a place
    if kind == "location" and not place_needed and NIGERIAN_PLACE.fullmatch(words):
        return False
    if kind == "location" and not words and (CARD_COLLECTION.search(question) or CONTACT_DETAILS.search(question)):
        return False
    if kind == "location" and not words and NATIONAL_RESULT.search(question):
        return False
    if language not in ("en", "pcm"):  # the word lists below cover only these
        return True
    if kind == "reference":
        return bool(POINTING_WORD.search(words or question))
    if kind == "date" and _WHICH_MONTH.search(words):
        return False
    if kind == "date":  # relative dates in the question are always asked about, below
        return _gives_a_date(words)
    return True


def question_clarifications(
    question: str,
    understanding: ModelQuestionUnderstanding,
    *,
    language_unclear: bool,
    voice_unconfirmed: bool,
    language: str | None = "en",
) -> list[ClarificationPrompt]:
    wanted: list[tuple[ClarificationKind, str | None]] = []
    if voice_unconfirmed:
        wanted.append(("confirm_transcript", None))
    if language_unclear:
        wanted.append(("language", None))
    english = [] if language == "en" else faithful_english(question, understanding.search_queries_en)

    def needs_no_place(text: str) -> bool:
        return bool(CARD_COLLECTION.search(text) or CONTACT_DETAILS.search(text) or asks_how_to_vote(text)
                    or (understanding.intent == "results" and NATIONAL_RESULT.search(text)))

    place_needed = understanding.intent in LOCATION_INTENTS and not (
        needs_no_place(question) or (english and all(map(needs_no_place, english))))
    for ambiguity in understanding.ambiguities:
        kind: AmbiguityKind = ambiguity.kind
        if _is_open_elsewhere(kind, ambiguity.span, question, language, english, place_needed):
            wanted.append((kind, ambiguity.span))
    # Relative dates cannot be matched safely against dated evidence.
    for match in RELATIVE_DATE.finditer(question):
        wanted.append(("date", match.group(0)))
    if place_needed and not any(e.kind in ("location", "polling_unit") for e in understanding.entities):
        wanted.append(("location", None))
    seen_kinds_with_span = {k for k, s in wanted if s}
    prompts, seen = [], set()
    for kind, span in wanted:
        if span is None and kind in seen_kinds_with_span:
            continue
        if (kind, span) in seen:
            continue
        seen.add((kind, span))
        prompts.append(clarification(kind, span))
    return prompts


# --- answer ----------------------------------------------------------------


def _states_verdict(text: str, excerpts: str) -> bool:
    """Whether a statement calls something true, false or verified in its own right."""
    source = " ".join(re.findall(r"\w+", excerpts.casefold()))

    def copied(match: re.Match) -> str:
        phrase = " ".join(re.findall(r"\w+", match[0].casefold()))
        return match[1] if f" {phrase} " in f" {source} " else match[0]

    return VERDICT.search(_VERIFIED_BY.sub(copied, text)) is not None


def validate_answer(
    answer: ModelAnswer, evidence: dict[str, QAEvidence]
) -> list[str]:
    """Raise QAValidationError for any invented citation or unsupported content."""
    codes: list[str] = []
    if answer.outcome in ("answered", "partially_answered") and not answer.statements:
        raise QAValidationError("MISSING_STATEMENTS")
    if answer.outcome in ("insufficient_evidence", "out_of_scope") and answer.statements:
        raise QAValidationError("UNSUPPORTED_CONCLUSION")
    if answer.outcome == "conflicting_evidence" and not answer.conflicts:
        raise QAValidationError("CONFLICT_WITHOUT_SOURCES")
    for conflict in answer.conflicts:
        if not set(conflict.source_ids) <= evidence.keys():
            raise QAValidationError("INVENTED_CITATION")
        if len(set(conflict.source_ids)) < 2:
            raise QAValidationError("CONFLICT_WITHOUT_SOURCES")
    known_urls = {item.url for item in evidence.values()}
    for statement in answer.statements:
        if not statement.source_ids:
            raise QAValidationError("MISSING_CITATION")
        if not set(statement.source_ids) <= evidence.keys():
            raise QAValidationError("INVENTED_CITATION")
        cited = [evidence[sid] for sid in statement.source_ids]
        if any(not item.citable for item in cited):
            raise QAValidationError("UNREVIEWED_CITATION")
        text = statement.text
        excerpts = " ".join(item.excerpt for item in cited)
        # A link is known if it is a source's own address, or if an approved official
        # page that this statement cites prints exactly that link.
        printed = {url.rstrip(".,;)") for item in cited if item.kind == "official_source"
                   for url in URL.findall(item.excerpt)}
        if unknown_email(text, excerpts):
            raise QAValidationError("FABRICATED_SOURCE_REFERENCE")
        issues = statement_issues(text, excerpts, known_urls | printed)
        if issues:
            raise QAValidationError(issues[0])
        checkable = all(item.language in ("en", "pcm") for item in cited)
        if checkable and NEGATION.search(text) and not NEGATION.search(excerpts):
            raise QAValidationError("UNSUPPORTED_NEGATION")
        if _states_verdict(text, excerpts) and not all(i.kind == "published_report" for i in cited):
            raise QAValidationError("UNSUPPORTED_CONCLUSION")
        if not checkable:
            codes.append("negation_unchecked_language")
    if answer.instructions_in_evidence:
        codes.append("instructions_in_evidence")
    if answer.uncertain:
        codes.append("model_uncertain")
    return sorted(set(codes))


def is_outdated(item: QAEvidence, asked_at: datetime, stale_after_days: int) -> bool:
    if item.superseded or item.report_label == "OUTDATED":
        return True
    reference = item.published_at or item.retrieved_at
    return (asked_at - reference).days > stale_after_days


# --- plain-language text (English; other languages need native review) ------

HEADLINES: dict[Outcome, str] = {
    "answered": "Here is what our sources say.",
    "partially_answered": "Our sources answer part of your question.",
    "insufficient_evidence": (
        "We could not find enough information in our sources to answer this. "
        "This does not mean it is false."
    ),
    "conflicting_evidence": (
        "Our sources disagree about this, so we cannot give a clear answer yet. "
        "A person will review it."
    ),
    "under_review": (
        "Our team is still checking this. We have not reached a conclusion, "
        "so please do not treat it as true or false yet."
    ),
    "out_of_scope": (
        "We can only answer questions about the election, using official sources "
        "and our published reports."
    ),
    "needs_clarification": "We need a little more information to answer this.",
    "unavailable": (
        "We could not answer this safely right now. Please try again later "
        "or check the official source."
    ),
}

CAVEATS: dict[CaveatKey, str] = {
    "mock_data": "This is test data, not a real answer.",
    "high_impact": (
        "This is a serious election matter. Check the official source before acting on it."
    ),
    "outdated_evidence": (
        "Some of this information may be out of date. Check the date of each source."
    ),
    "related_under_review": "Some related reports are still being checked.",
    "machine_translation": (
        "This answer was translated automatically and may not be exact. "
        "The English version is shown too."
    ),
    "translation_unavailable": (
        "We could not translate this answer safely, so it is shown in English."
    ),
    "uncertain_answer": (
        "Our sources may not fully answer this. Please check the sources listed below."
    ),
}

REPORT_FINDINGS = {
    "SUPPORTED": "Our reviewed report found that the evidence supports this.",
    "CONTRADICTED": "Our reviewed report found that the evidence shows this is not correct.",
    "PARTIALLY_SUPPORTED": "Our reviewed report found that part of this is supported and part is not.",
    "MISLEADING_CONTEXT": "Our reviewed report found that this is presented in a misleading way.",
    "OUTDATED": "Our reviewed report found that this is no longer current.",
    "UNVERIFIED": "Our reviewed report could not verify this.",
    "INSUFFICIENT_EVIDENCE": (
        "Our reviewed report did not find enough evidence to decide. "
        "This does not mean it is false."
    ),
}


def spoken_date(value: datetime) -> str:
    return f"{value.day} {value:%B %Y}"
