"""Pre-generation evidence relevance and sufficiency gate.

The gate separates retrieved candidates from eligible evidence and sufficient
evidence. It never calls a model and never treats authority or keyword overlap
alone as proof that an answer is supported.
"""

from __future__ import annotations

import re
from decimal import Decimal
from itertools import combinations
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone

from app.modules.ai.qa_schemas import QAEvidence, SourceAuthority
from app.services.fact_grounding import UNCERTAIN, assess_facts, document_change_notice
from app.services.query_analysis import NIGERIAN_STATES, PARTIES, PARTY_ALIASES, QueryAnalysis
from app.services.question_wording import (
    SOMEBODY_ELSE_WORDS,
    about_somebody_else,
    asks_to_vote_for_another,
    settles_voting_for_another,
)
from app.services.source_authority import authority_weight, classify_source
from app.services.text_terms import content_terms, contains_term

DATE = re.compile(
    r"\b(?:19|20)\d{2}\b"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b"
    r"|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
    r"|\b\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)\b",
    re.IGNORECASE,
)
RESULT = re.compile(
    r"\b(won|winner|winners|declared|returned elected|polled|votes?|result|results|"
    r"score|scored|came second|runner[- ]up|defeated)\b",
    re.IGNORECASE,
)
COUNT = re.compile(r"\b\d[\d,.]*\b", re.IGNORECASE)
PROCEDURE = re.compile(
    r"\b(open|close|accredit|accreditation|pvc|bvas|polling unit|presiding officer|"
    r"register|registered|eligible|vote|voting|polls?)\b",
    re.IGNORECASE,
)
VERACITY = re.compile(
    r"\b(fake|false|real|genuine|fabricated|misleading|rumou?r|viral|debunk|disown|"
    r"no evidence|did not|has not|not true|incorrect)\b",
    re.IGNORECASE,
)
IDENTITY = re.compile(
    r"\b(chairman|chairperson|chaired|presiding officer|president|governor|candidate|"
    r"director|commissioner|officer)\b",
    re.IGNORECASE,
)
CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.\w+|(?<!\w)(?:\+234|0[789])[\d\s-]{8,}|\b(?:hotlines?|helplines?|toll[- ]free)\b",
    re.IGNORECASE,
)
FIRST = re.compile(r"\b(first|since|history|ever|never before)\b", re.IGNORECASE)
VERACITY_MARKER = re.compile(
    r"\b(fake|false|misleading|rumou?r|viral|debunk|disown|fabricated|no evidence)\b",
    re.IGNORECASE,
)
YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
# Elections conducted together as a Nigerian general election (Electoral Act 2022).
GENERAL_ELECTION_COMPONENTS = frozenset({
    "general", "presidential", "senatorial", "house_of_representatives", "governorship",
    "state_house_of_assembly", "national_assembly",
})
# INEC's own pages are approved for the whole country.
NATIONAL_SCOPE = frozenset({"nigeria", "national", "nationwide", "federal"})
CAPITAL = ("abuja", "fct", "federal capital territory")
NATIONWIDE = re.compile(r"\b(?:nationwide|all (?:36 |the )?states|across the country|throughout nigeria)\b", re.IGNORECASE)
ORG_ALIASES = {
    "inec": ("inec", "independent national electoral commission"),
    "apc": ("apc", "all progressives congress"),
    "pdp": ("pdp", "peoples democratic party"),
    "lp": ("lp", "labour party"),
    "apga": ("apga", "all progressives grand alliance"),
    "nnpp": ("nnpp", "new nigeria peoples party"),
    "ypp": ("ypp", "young progressives party"),
    "adc": ("adc", "african democratic congress"),
    "sdp": ("sdp", "social democratic party"),
    "us": ("us", "united states"),
    "united states": ("us", "united states"),
}
GENERIC_QUERY_TERMS = frozenset(
    {
        "election", "elections", "nigeria", "nigerian", "government", "federal",
        "national", "state", "states", "country", "official", "officials",
        "information", "tell", "say", "said", "make", "made", "currently",
        "current", "today", "now", "latest", "please", "last", "next",
        "previous", "before", "after", "since", "until",
        "happen", "happens", "still", "used", "know", "want",
    }
)
# How people ask for the date of an election. When the date itself has to be bound to that
# election (see fact_grounding), these words say nothing about which page is meant.
DATE_FRAME = frozenset(
    "take takes taking place hold holds held holding come comes coming pick picks picked choose chooses chose chosen fix fixes "
    "fixed set sets schedule scheduled conduct conducted happening fall falls according inec day date week month exact exactly "
    "people nigerians citizens voters yet".split())
FACT_MATCHERS = {
    "date": DATE,
    "result": RESULT,
    "count": COUNT,
    "procedure": PROCEDURE,
    "contact": CONTACT,
    "veracity": VERACITY,
    "identity": IDENTITY,
    "first": FIRST,
}


@dataclass(frozen=True)
class EvidenceDecision:
    evidence_id: str
    eligible: bool
    reasons: tuple[str, ...]
    score: float
    authority: SourceAuthority
    matched_requirements: tuple[str, ...]
    fact_bindings: tuple[tuple[str, str, str], ...] = ()

    def to_dict(self) -> dict:
        value = asdict(self)
        value["fact_bindings"] = [list(binding) for binding in self.fact_bindings]
        return value


@dataclass(frozen=True)
class EvidenceSelection:
    selected: tuple[QAEvidence, ...]
    status_only: tuple[QAEvidence, ...]
    decisions: tuple[EvidenceDecision, ...]
    sufficient: bool
    coverage: str
    reasons: tuple[str, ...]
    analysis: QueryAnalysis

    def to_dict(self) -> dict:
        return {
            "selected": [str(item.evidence_id) for item in self.selected],
            "status_only": [str(item.evidence_id) for item in self.status_only],
            "sufficient": self.sufficient,
            "coverage": self.coverage,
            "reasons": list(self.reasons),
            "independent_groups": sorted({
                item.independence_group for item in self.selected
                if item.independence_group
            }),
            "unknown_independence": sum(
                1 for item in self.selected if not item.independence_group
            ),
            "analysis": self.analysis.to_dict(),
            "decisions": [decision.to_dict() for decision in self.decisions],
        }


def _text(evidence: QAEvidence) -> str:
    return f"{evidence.title or ''} {evidence.excerpt}".strip()


def _authority(evidence: QAEvidence) -> SourceAuthority:
    if evidence.source_authority:
        return evidence.source_authority
    return classify_source(
        kind=evidence.kind,
        source_type=evidence.source_type,
        source_name=evidence.source_name,
        publisher=evidence.publisher,
        title=evidence.title,
        url=evidence.url,
        report_label=evidence.report_label,
    )


def _years(evidence: QAEvidence) -> set[int]:
    text = _text(evidence)
    values = {int(match) for match in YEAR.findall(text)}
    if evidence.published_at is not None:
        values.add(evidence.published_at.year)
    return values


def _has_state(text: str, state: str) -> bool:
    return any(contains_term(text, name) for name in (CAPITAL if state in CAPITAL else (state,)))


def _applies_nationwide(analysis: QueryAnalysis, evidence: QAEvidence, text: str) -> bool:
    """A national rule or service ("at LGA offices nationwide") holds in every state.

    Only for how and where questions: a date, a result, a number or a name can differ
    by state, so the page must then mention the state itself.
    """
    return (bool(analysis.core_facts) and analysis.core_facts <= {"procedure"}
            and not analysis.election_types and not analysis.fact_requests
            and (evidence.jurisdiction or "").casefold() in NATIONAL_SCOPE and bool(NATIONWIDE.search(text)))


def _has_org(evidence: QAEvidence, org: str) -> bool:
    haystack = f"{_text(evidence)} {evidence.source_name or ''} {evidence.publisher}"
    aliases = ORG_ALIASES.get(org.casefold(), (org.casefold(),))
    return any(contains_term(haystack, alias) for alias in aliases)


NEGATED_RESULT = re.compile(
    r"\b(no|not|without)\s+(?:\w+\s+){0,3}(result|results|winner|winners|votes?)\b",
    re.IGNORECASE,
)
POSITIVE_RESULT = re.compile(
    r"\b(won|polled|declared|returned elected|scored|defeated|came second)\b"
    r"|\b\d[\d,.]*\s*(?:votes?|percent|%)",
    re.IGNORECASE,
)


def _fact_matches(fact: str, text: str) -> bool:
    matcher = FACT_MATCHERS.get(fact)
    if matcher is None:
        return True
    if fact == "result":
        if matcher.search(text) is None:
            return False
        if NEGATED_RESULT.search(text) and not POSITIVE_RESULT.search(text):
            return False
        return True
    return matcher.search(text) is not None


def _is_administrative(analysis: QueryAnalysis) -> bool:
    return analysis.intent in {
        "election_schedule", "polling_procedure", "voter_registration",
    } or analysis.core_facts <= {"date", "procedure", "count", "contact"}


# "Phone number" is answered by a hotline or a number, whatever the page calls it.
PHONE_WORDS = frozenset({"phone", "telephone", "hotline", "helpline"})


def _base(term: str) -> str:
    """One form for "collect" and "collection", or "download" and "downloaded"."""
    for ending in ("ions", "ion", "ing", "ed", "s"):
        if term.endswith(ending) and len(term) - len(ending) >= 4:
            return term[: -len(ending)]
    return term


# Voting "starts" when polling units "open".
_OPENS = {"open", "start", "begin", "commence"}
_CLOSES = {"close", "clos", "end", "finish", "conclude", "stop"}
_CARD = re.compile(r"\b(?:PVCs?|voter(?:['’]?s)?\s+cards?)\b", re.IGNORECASE)
_CARD_WORDS = {"pvc", "voter", "card"}
_POLLS = re.compile(r"\b(?:vot(?:e|es|ing)|polls?|polling)\b", re.IGNORECASE)


def _specific_terms(analysis: QueryAnalysis) -> set[str]:
    framing = DATE_FRAME if any(r.predicate == "election.date" for r in analysis.fact_requests) else frozenset()
    return {
        term for term in analysis.content_terms
        if term not in GENERIC_QUERY_TERMS and term not in framing and len(term) >= 3
    }


def _specific_overlap(analysis: QueryAnalysis, text: str) -> int:
    specific = _specific_terms(analysis)
    if not specific:
        return 0
    same = 0
    if about_somebody_else(analysis.analysis_text) and about_somebody_else(text) or (
            asks_to_vote_for_another(analysis.analysis_text) and settles_voting_for_another(text)):
        # One shared idea, however many words either side needs for it.
        same = 1
        specific = {term for term in specific if term not in SOMEBODY_ELSE_WORDS}
    evidence_terms = {_base(term) for term in content_terms(text)}
    if CONTACT.search(text):
        evidence_terms |= PHONE_WORDS
    if evidence_terms.intersection(CAPITAL):
        evidence_terms.update(CAPITAL)
    if _CARD.search(analysis.analysis_text) and _CARD.search(text):
        evidence_terms |= _CARD_WORDS
    if _POLLS.search(analysis.analysis_text) and _POLLS.search(text):
        for same_act in (_OPENS, _CLOSES):
            if evidence_terms.intersection(same_act):
                evidence_terms |= same_act
    return same + sum(_base(term) in evidence_terms or term in evidence_terms for term in specific)


def _evidence_years_match(analysis: QueryAnalysis, evidence: QAEvidence) -> bool:
    if analysis.requires_history or analysis.clock.mode != "current":
        return True
    years = _years(evidence)
    if analysis.target_years:
        return bool(years.intersection(analysis.target_years))
    if analysis.lower_bound_year is not None and years:
        return max(years) > analysis.lower_bound_year
    if analysis.upper_bound_year is not None and years:
        return max(years) < analysis.upper_bound_year
    return True


def _entity_reasons(analysis: QueryAnalysis, evidence: QAEvidence) -> list[str]:
    text = _text(evidence)
    reasons: list[str] = []
    if (evidence.jurisdiction and analysis.states
            and evidence.jurisdiction.casefold() not in {*analysis.states, *NATIONAL_SCOPE}):
        reasons.append("jurisdiction_mismatch")
    if evidence.election_type and analysis.election_types and evidence.election_type not in analysis.election_types:
        # A reviewed "general" scope covers the elections held as part of a general
        # election; it never covers bye-elections or local government elections.
        # A national calendar that lists bye-elections row by row is the exception: the
        # date must then come from a row that names the place (see fact_grounding).
        covered = evidence.election_type == "general" and (
            set(analysis.election_types) <= GENERAL_ELECTION_COMPONENTS
            or (analysis.election_types == ("bye_election",)
                and any(r.predicate == "election.date" for r in analysis.fact_requests)))
        if not covered:
            reasons.append("entity_mismatch")
    if analysis.states:
        title_states = {
            state for state in NIGERIAN_STATES
            if contains_term(evidence.title or "", state)
        }
        if title_states and not title_states.intersection(analysis.states):
            reasons.append("jurisdiction_mismatch")
        elif not (any(_has_state(text, state) for state in analysis.states)
                  or _applies_nationwide(analysis, evidence, text)):
            reasons.append("jurisdiction_mismatch")
    if analysis.parties:
        party_haystack = f"{text} {evidence.source_name or ''} {evidence.publisher}"
        if not any(contains_term(party_haystack, party) for party in analysis.parties):
            reasons.append("entity_mismatch")
    if analysis.organisations and not any(
        _has_org(evidence, org) for org in analysis.organisations
    ):
        reasons.append("entity_mismatch")
    if analysis.person_names and not any(
        contains_term(text, name) for name in analysis.person_names
    ):
        reasons.append("entity_mismatch")
    hard_types = [
        election_type for election_type in analysis.election_types
        if election_type != "general"
    ]
    if hard_types and not any(
        re.search(
            r"\b" + re.escape(election_type).replace("_", r"[- ]") + r"\b",
            text,
            re.IGNORECASE,
        )
        for election_type in hard_types
    ):
        # "presidential" covers president, "governorship" covers governor.
        alias_text = text.casefold()
        aliases = {
            "presidential": ("presidential", "president"),
            "governorship": ("governorship", "governor", "gubernatorial"),
            "senatorial": ("senatorial", "senate"),
            "house_of_representatives": ("house of representatives", "representatives"),
            "national_assembly": ("national assembly",),
            "state_house_of_assembly": ("house of assembly", "houses of assembly", "state assembly"),
            "local_government": ("local government", "lga"),
            "bye_election": ("bye-election", "by-election", "bye election", "by election"),
            "general": ("general election", "general elections"),
        }
        if not any(
            any(alias in alias_text for alias in aliases.get(election_type, ()))
            for election_type in hard_types
        ):
            reasons.append("entity_mismatch")
    return reasons


def _fact_reasons(analysis: QueryAnalysis, evidence: QAEvidence) -> list[str]:
    text = _text(evidence)
    reasons = []
    for fact in analysis.core_facts:
        if not _fact_matches(fact, text):
            reasons.append("requested_fact_missing")
            break
    reasons.extend(_low_relevance_reasons(analysis, evidence))
    return list(dict.fromkeys(reasons))


# "Can I still register to vote?" asks whether registration is open. A page with a "Register to
# vote" link does not say so.
_ASKS_IF_REGISTRATION_IS_OPEN = re.compile(
    r"\b(?:can|may|could)\s+(?:i|we|people|someone|one)\s+(?:still\s+)?register\b|\bregistration\s+(?:still\s+)?(?:open|on|ongoing|closed)\b"
    r"|\bstill\s+register\b", re.IGNORECASE)
_SAYS_IF_REGISTRATION_IS_OPEN = re.compile(
    r"\bregistration\b(?!\s+areas?)[^.!?\n]{0,120}\b(?:open|ongoing|on-going|resum\w+|suspend\w*|clos\w+|end(?:s|ed)?|continu(?:es|ing)|until|deadline|start\w*|begin\w*|commenc\w+)\b"
    r"|\b(?:open|ongoing|resum\w+|suspend\w*|clos\w+|end(?:s|ed)?|deadline|start\w*|commenc\w+)\b[^.!?\n]{0,80}\bregistration\b(?!\s+areas?)", re.IGNORECASE)
# "Can soldiers enter a polling unit?" is only answered by a page that speaks of soldiers.
_WHETHER_THEY_MAY = re.compile(
    r"^\s*(?:(?:can|may|could)\s+(?:the\s+)?([a-z]{4,}s|police)\b|are\s+(?:the\s+)?([a-z]{4,}s|police)\s+(?:allowed|permitted)\b)", re.IGNORECASE)
_ANYBODY = frozenset({"voters", "citizens", "nigerians", "persons", "residents", "polls", "elections"})


def _leaves_out_who_or_whether(analysis: QueryAnalysis, text: str) -> bool:
    question = analysis.analysis_text
    if _ASKS_IF_REGISTRATION_IS_OPEN.search(question) and not _SAYS_IF_REGISTRATION_IS_OPEN.search(text):
        return True
    asked = _WHETHER_THEY_MAY.search(question)
    who = (asked[1] or asked[2]).casefold() if asked else ""
    return bool(who) and who not in _ANYBODY and _base(who) not in {_base(word) for word in re.findall(r"[a-z]+", text.casefold())}


def _low_relevance_reasons(analysis: QueryAnalysis, evidence: QAEvidence) -> list[str]:
    if _leaves_out_who_or_whether(analysis, _text(evidence)):
        return ["low_relevance"]
    specific = _specific_terms(analysis)
    if specific and not analysis.requires_history:
        overlap = _specific_overlap(analysis, _text(evidence))
        required = 1 if len(specific) <= 2 else min(2, len(specific))
        if overlap < required:
            return ["low_relevance"]
    return []


# --- requested relationship ---------------------------------------------------
# Topical overlap is not an answer. When the question form names the
# relationship it wants (see query_analysis.question_form), the passage must
# state that relationship: the requested attribute or topic, a quantity of the
# counted thing, a value of the requested kind bound to the question's scope,
# or the named instrument with its year.

# Three or more consecutive all-capital tokens: a headline or navigation label.
ALL_CAPS_RUN = re.compile(r"(?:(?<!\S)[(\"'\u201c\u2018]?[A-Z0-9][A-Z0-9'\u2019&().,:/-]*(?:\s+|$)){3,}")
QUANTITY = r"(?<![\w.,/])(?!(?:19|20)\d{2}\b)\d[\d,]*(?:\.\d+)?(?:[kKmM]\+?|\+)?(?![/\w])(?:\s*(?:million|thousand|billion)\b)?"
HONORIFIC_NAME = re.compile(
    r"\b(?:Prof|Professor|Dr|Sen|Senator|Hon|Chief|Mr|Mrs|Ms|Alhaji|Alh|Barr|Barrister|Engr|"
    r"Amb|Gen|Arc|Pastor|Bishop|Comrade|Prince|Sir|Mallam)\.?\s+[A-Z][\w'’-]+"
)
PARTY_LABELLED_NAME = re.compile(
    r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\s*\((?:" + "|".join(sorted(PARTIES)) + r")\)",
    re.IGNORECASE,
)
ELECTION_TYPE_ALIASES = {
    "presidential": ("presidential", "president"),
    "governorship": ("governorship", "governor", "gubernatorial"),
    "senatorial": ("senatorial", "senate"),
    "house_of_representatives": ("house of representatives", "representatives"),
    "state_house_of_assembly": ("state house of assembly", "state assembly", "houses of assembly"),
    "local_government": ("local government", "lga"),
    "bye_election": ("bye-election", "by-election", "bye election", "by election"),
}
ROLE_NOUNS = re.compile(r"\b(?:candidat\w*|contestant\w*|aspirant\w*)\b", re.IGNORECASE)
TYPED_WINDOW = 12


def _stem(term: str) -> str:
    term = term.casefold()
    if len(term) > 4 and term.endswith("ies"):
        return term[:-3] + "y"
    if len(term) > 3 and term.endswith("s") and not term.endswith("ss"):
        return term[:-1]
    return term


def _stems(text: str) -> set[str]:
    return {_stem(token) for token in re.findall(r"\w+", text or "", re.UNICODE)}


def _has_focus(text: str, terms: tuple[str, ...], mode: str) -> bool:
    present = _stems(text) | (PHONE_WORDS if CONTACT.search(text) else frozenset())
    hits = [_stem(term) in present for term in terms]
    return all(hits) if mode == "all" else any(hits)


def _noun_pattern(head: str) -> str:
    base = _stem(head)
    if base.endswith("y"):
        pattern = re.escape(base[:-1]) + r"(?:y|ies)"
    else:
        pattern = re.escape(base) + r"(?:s|es)?"
    return pattern.replace(r"\-", r"[- ]?")


def _quantifies(text: str, head: str) -> bool:
    """True when a number counts ``head``.

    Accepted: a number directly before the noun with at most two modifiers
    ("37 State Offices"), directly after it ("Bye-Elections 4", "LGAs: 23"),
    or a "number/total/maximum of <noun> ... <number>" statement in one clause.
    A number elsewhere in the passage (a date, a different counted thing, a
    per-device limit when devices are counted) is not a count of ``head``.
    """
    noun = _noun_pattern(head)
    before = re.compile(QUANTITY + r"\s+(?:[\w&'-]+\s+){0,2}?" + noun + r"\b", re.IGNORECASE)
    after = re.compile(r"\b" + noun + r"\s*[:\-\u2013]?\s*" + QUANTITY, re.IGNORECASE)
    stated = re.compile(
        r"\b(?:number|total|maximum|minimum|count)\s+(?:number\s+)?of\s+(?:[\w-]+\s+){0,2}?" + noun
        + r"\b[^.;:\n]{0,80}?" + QUANTITY, re.IGNORECASE)
    return bool(before.search(text) or after.search(text) or stated.search(text))


def _typed_spans(kind: str, text: str) -> list[tuple[int, int]]:
    if kind == "state":
        return [m.span() for state in NIGERIAN_STATES
                for m in re.finditer(r"(?<![\w])" + re.escape(state) + r"(?![\w])", text, re.IGNORECASE)]
    if kind == "party":
        spans = [m.span() for party in PARTIES
                 for m in re.finditer(r"\b" + re.escape(party.upper()) + r"\b", text)]
        spans += [m.span() for pattern, _ in PARTY_ALIASES for m in re.finditer(pattern, text, re.IGNORECASE)]
        return spans
    if kind == "person":
        return [m.span() for m in HONORIFIC_NAME.finditer(text)] + [
            m.span() for m in PARTY_LABELLED_NAME.finditer(text)]
    return []


SENTENCE_END = re.compile(r"[.!?]$")
ABBREVIATION = re.compile(r"^(?:[A-Z]|[A-Z][a-z]{1,4}|[A-Z]{2,5}|No|St|Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec)\.$")
SCOPE_SPAN = 4


def _typed_value_bound(analysis: QueryAnalysis, text: str) -> list[str]:
    """Values of the requested kind stated next to the question's scope.

    The scope is the requested election type bound to the requested year
    (within a few words of each other, e.g. "2031 governorship" or
    "governorship elections in 2031"). Enough distinct values of the requested
    kind (two for a plural list question) must sit within a short window of
    that scope phrase in the same sentence. An incidental mention of a state,
    party or person elsewhere on a page about the same election is not a list
    of the states, parties or candidates the question asks for.
    """
    tokens = [m for m in re.finditer(r"\S+", text)]
    starts = [m.start() for m in tokens]
    sentence = []
    current = 0
    for token in tokens:
        sentence.append(current)
        word = token.group(0)
        if SENTENCE_END.search(word) and not ABBREVIATION.match(word):
            current += 1

    def index(offset: int) -> int:
        lo, hi = 0, len(starts)
        while lo < hi:
            mid = (lo + hi) // 2
            if starts[mid] <= offset:
                lo = mid + 1
            else:
                hi = mid
        return max(0, lo - 1)

    def positions(pattern: str, flags=re.IGNORECASE) -> list[int]:
        return [index(m.start()) for m in re.finditer(pattern, text, flags)]

    type_positions: list[int] = []
    for election_type in analysis.election_types:
        aliases = ELECTION_TYPE_ALIASES.get(election_type)
        if aliases:
            type_positions += positions(r"\b(?:" + "|".join(re.escape(a) for a in aliases) + r")\b")
    year_positions = [p for year in analysis.target_years for p in positions(r"\b" + str(year) + r"\b", 0)]
    has_type = any(ELECTION_TYPE_ALIASES.get(t) for t in analysis.election_types)
    if has_type and analysis.target_years:
        scope = [t for t in type_positions
                 if any(abs(t - y) <= SCOPE_SPAN and sentence[t] == sentence[y] for y in year_positions)]
    elif has_type:
        scope = type_positions
    elif analysis.target_years:
        scope = year_positions
    else:
        scope = list(range(len(tokens)))
    roles = positions(ROLE_NOUNS.pattern) if (
        analysis.answer_type == "person" and ROLE_NOUNS.search(analysis.analysis_text)) else None
    values: dict[int, set[str]] = {}
    for start, end in _typed_spans(analysis.answer_type or "", text):
        position = index(start)
        label = " ".join(text[start:end].casefold().split())
        for anchor in scope:
            if abs(position - anchor) > TYPED_WINDOW or sentence[position] != sentence[anchor]:
                continue
            if roles is not None and not any(
                abs(position - r) <= TYPED_WINDOW and sentence[position] == sentence[r] for r in roles
            ):
                continue
            values.setdefault(anchor, set()).add(label)
    bound = sorted({sentence[anchor] for anchor, found in values.items()
                    if len(found) >= max(1, analysis.answer_min)})
    spans: dict[int, list[int]] = {}
    for position, number in enumerate(sentence):
        spans.setdefault(number, []).append(position)
    return [text[tokens[spans[n][0]].start():tokens[spans[n][-1]].end()] for n in bound]


# "UPDATED (FINAL) LIST" names the current version of a list, not a change to it.
_CURRENT_VERSION_LABEL = re.compile(r"\bupdated?\s+(?:\w+\s+){0,2}?list\b", re.IGNORECASE)


# Annulment: a list, rule or election declared of no effect. "void"/"invalid"
# count only when they describe the document or election itself, so "a ballot
# without a stamp is invalid" (a rule) is not a notice.
_ANNULMENT = re.compile(
    r"\b(?:annul\w*|nullif\w*)\b"
    r"|\b(?:this|the|these|that|those)\s+(?:\w+\s+){0,2}?(?:list|lists|rules?|guidelines?|instructions?|"
    r"notices?|elections?|polls?|timetables?|documents?|results?)(?:\s+\w+){0,2}?\s+(?:(?:has|have)\s+been\s+|is\s+|are\s+|"
    r"was\s+|were\s+)(?:now\s+|hereby\s+|declared\s+)?(?:null\s+and\s+)?(?:void|invalid(?:ated)?)\b",
    re.IGNORECASE,
)


def _page_notice(evidence: QAEvidence, *, current_label: bool = False) -> bool:
    """A change, scope or annulment notice in the title or the excerpt.

    With ``current_label`` an "UPDATED (FINAL) LIST" label is read as naming
    the current version of a list and is not itself a notice; any other notice
    on the page, in the title or the body, still counts.
    """
    text = f"{evidence.title or ''}. {evidence.excerpt}"
    if current_label:
        text = _CURRENT_VERSION_LABEL.sub(lambda m: " " * len(m.group(0)), text)
    return document_change_notice(text) is not None or _ANNULMENT.search(text) is not None


def _list_notice_reasons(evidence: QAEvidence, bound_sentences: list[str]) -> list[str]:
    """A list is only an answer when the page does not withdraw it.

    The fact-grounding path checks change markers per binding; list questions
    are decided by ``_typed_value_bound`` instead, so the same markers are
    applied here: a draft, superseded, postponed, withdrawn, proposed,
    unconfirmed, mock or annulment notice in the title or the excerpt, or an
    uncertainty cue in every sentence that carries the list, makes the passage
    ineligible.
    """
    if _page_notice(evidence, current_label=True):
        return ["change_notice", "requested_fact_missing"]
    if bound_sentences and all(UNCERTAIN.search(sentence) for sentence in bound_sentences):
        return ["uncertain_list", "requested_fact_missing"]
    return []


def _credential_notice_reasons(analysis: QueryAnalysis, evidence: QAEvidence) -> list[str]:
    """A voter-credential rule binds only when its page does not withdraw or limit it.

    Fact grounding rejects drafts and out-of-scope bodies; this adds the rest of
    the document-level notices: superseded, postponed, revised, withdrawn,
    proposed, and scope limits such as "does not apply to ..." or "for ...
    only", in the title or the excerpt. A context noun that closes an
    organisation's capitalised name ("... Union", "... Congress") is not a
    notice (``document_change_notice`` masks it).
    """
    if not any(request.predicate == "voter.credential" for request in analysis.fact_requests):
        return []
    if _page_notice(evidence):
        return ["rule_not_in_force", "requested_fact_missing"]
    return []


def _list_misread(analysis: QueryAnalysis) -> bool:
    """A list question whose only fact requests are a date, time or count.

    A question asking which states vote in a given election asks for states;
    a date request derived from the election wording is not the requested
    relationship, so its binding neither answers nor blocks the question. The
    list is checked by ``_typed_value_bound`` instead.
    """
    return bool(
        analysis.answer_type in {"state", "party", "person"} and analysis.fact_requests
        and all(request.answer_type in {"date", "time", "count"} for request in analysis.fact_requests)
    )


def _relationship_reasons(analysis: QueryAnalysis, evidence: QAEvidence) -> list[str]:
    text = _text(evidence)
    reasons: list[str] = []
    for name, year in analysis.instruments:
        pattern = r"\b" + r"\s+".join(map(re.escape, name.split())) + r"\s*,?\s*(?:of\s+)?" + str(year) + r"\b"
        if not re.search(pattern, text, re.IGNORECASE):
            reasons.extend(("instrument_mismatch", "entity_mismatch"))
            break
    if asks_to_vote_for_another(analysis.analysis_text) and not settles_voting_for_another(text):
        # "Can my friend vote for me?" shares "vote" and "polling unit" with the page about
        # opening hours, and was once answered with it.
        reasons.extend(("voting_for_another_missing", "requested_fact_missing"))
    if analysis.requires_history:
        return reasons
    if analysis.focus_terms:
        if not _has_focus(text, analysis.focus_terms, analysis.focus_mode):
            reasons.extend(("focus_missing", "requested_fact_missing"))
        elif analysis.content_question and not _has_focus(
            f"{evidence.title or ''} {ALL_CAPS_RUN.sub(' ', evidence.excerpt)}",
            analysis.focus_terms, "all",
        ):
            # The topic appears only as a headline or link label inside another
            # page: the passage names the statement but does not carry it.
            reasons.extend(("headline_only", "requested_fact_missing"))
    request_types = {request.answer_type for request in analysis.fact_requests}
    if analysis.count_head and "count" not in request_types:
        if not _quantifies(text, analysis.count_head):
            reasons.extend(("count_relationship_missing", "requested_fact_missing"))
    if analysis.answer_type in {"state", "party", "person"} and (
        not analysis.fact_requests or request_types & {"date", "time", "count"}
    ):
        # A list question (which states, parties or candidates) is not
        # answered by a date or a count of the same election, nor by topical
        # overlap: it needs values of the requested kind bound to the
        # question's scope, on a page that does not withdraw the list.
        bound = _typed_value_bound(analysis, text)
        if not bound:
            reasons.extend((
                "answer_type_mismatch" if analysis.fact_requests else "answer_type_missing",
                "requested_fact_missing",
            ))
        else:
            reasons.extend(_list_notice_reasons(evidence, bound))
    return reasons


def _premise_reasons(analysis: QueryAnalysis, evidence: QAEvidence) -> list[str]:
    if not analysis.premise_bearing or not analysis.premise_action:
        return []
    text = _text(evidence).casefold()
    action_present = contains_term(text, analysis.premise_action)
    if action_present:
        return []
    # A causal postponement/reschedule question can be corrected by a current
    # official date for the same election. A yes/no event premise needs the
    # event itself (or an explicit denial) in the evidence.
    if analysis.premise_action.startswith(("postpon", "reschedul")) and "date" in analysis.core_facts:
        return []
    return ["requested_fact_missing"]


def _requirement_matches(
    analysis: QueryAnalysis, evidence: QAEvidence, requirement_id: str
) -> bool:
    text = _text(evidence)
    years = _years(evidence)
    requirement = next(r for r in analysis.requirements if r.id == requirement_id)
    if evidence.series_key and evidence.version_number and analysis.requires_history:
        if requirement.kind == "historical":
            return evidence.superseded
        return (not evidence.superseded and evidence.temporal_status == "record"
                and (evidence.effective_until is None or evidence.effective_until > analysis.clock.valid_at))
    if requirement.kind == "current":
        if evidence.superseded:
            return False
        current_year = requirement.year or analysis.clock.known_at.year
        if years and max(years) < current_year:
            return False
    if requirement.kind == "historical":
        if years and min(years) < analysis.clock.known_at.year:
            return True
        return evidence.superseded or bool(HISTORY_MARKER.search(text))
    return any(contains_term(text, term) for term in requirement.terms)


HISTORY_MARKER = re.compile(
    r"\b(earlier|previous|original|revised|changed|rescheduled|"
    r"formerly|prior|old|before|after|correction|superseded)\b",
    re.IGNORECASE,
)


def _assess(
    analysis: QueryAnalysis, evidence: QAEvidence
) -> EvidenceDecision:
    authority = _authority(evidence)
    text = _text(evidence)
    reasons: list[str] = []
    if evidence.kind == "unreviewed_assessment":
        reasons.append("unreviewed_source")
    if authority == "synthetic":
        reasons.append("synthetic_source")
    if analysis.clock.mode == "ambiguous":
        reasons.append("temporal_clarification_required")
    if evidence.superseded and not (
        analysis.requires_history or analysis.clock.mode in ("previous", "withdrawn")
        or analysis.asks_about_past_year
    ):
        reasons.append("superseded_evidence")
    reasons.extend(_entity_reasons(analysis, evidence))
    if not _evidence_years_match(analysis, evidence):
        reasons.append("temporal_mismatch")
    fact_bindings: tuple[tuple[str, str, str], ...] = ()
    if analysis.fact_requests and not analysis.requires_history and not _list_misread(analysis):
        bindings, fact_reasons = assess_facts(analysis, evidence)
        fact_bindings = tuple((b.predicate, b.subject, b.value) for b in bindings)
        reasons.extend(fact_reasons)
        if "fact_relationship_missing" in fact_reasons:
            reasons.append("requested_fact_missing")
        # "All voters must present their PVC" answers "Can I vote without a PVC?" though
        # they share one word: a bound voter-ID rule is relevant by itself.
        if not any(b.predicate == "voter.credential" for b in bindings):
            reasons.extend(_low_relevance_reasons(analysis, evidence))
    else:
        reasons.extend(_fact_reasons(analysis, evidence))
    reasons.extend(_premise_reasons(analysis, evidence))
    reasons.extend(_relationship_reasons(analysis, evidence))
    reasons.extend(_credential_notice_reasons(analysis, evidence))
    reasons = list(dict.fromkeys(reasons))

    title_terms = set(content_terms(evidence.title or ""))
    body_terms = set(content_terms(evidence.excerpt))
    query_terms = set(analysis.content_terms)
    title_overlap = len(query_terms.intersection(title_terms))
    body_overlap = len(query_terms.intersection(body_terms))
    fact_score = sum(1 for fact in analysis.core_facts if _fact_matches(fact, text))
    score = (
        2.0 * title_overlap
        + body_overlap
        + 2.0 * fact_score
        + authority_weight(authority, intent=analysis.intent,
                           requested_facts=set(analysis.core_facts))
    )
    if evidence.superseded and not analysis.requires_history:
        score -= 1.0
    if evidence.published_at is not None:
        score += min(0.5, evidence.published_at.year / 10000.0)

    matched = tuple(
        requirement.id
        for requirement in analysis.requirements
        if _requirement_matches(analysis, evidence, requirement.id)
    )
    return EvidenceDecision(
        evidence_id=str(evidence.evidence_id),
        eligible=not reasons,
        reasons=tuple(reasons),
        score=round(score, 6),
        authority=authority,
        matched_requirements=matched,
        fact_bindings=fact_bindings,
    )


_POSITIVE_LABELS = {"SUPPORTED"}
_NEGATIVE_LABELS = {"CONTRADICTED"}


CLAIM_QUANTITY = re.compile(r"\b\d[\d,]*(?:\.\d+)?(?= (?:votes|ballots|polling units|registered voters)\b)")


def _canonical_value(value: str):
    numeric = re.fullmatch(r"[-+]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value.strip())
    return Decimal(value.replace(",", "")) if numeric else value.strip().casefold()


def _contradictory_claims(candidates: list[QAEvidence]) -> list[list[QAEvidence]]:
    """Return current reviewed reports that assert opposite verdicts on one claim.

    Only non-superseded published reports are compared. A single claim with a
    newer reviewed version is a correction, not a live contradiction, because
    the older version is already marked superseded. The comparison uses the
    claim text (the report evidence title) so two independently reviewed
    records that assert the same claim cannot silently both be authoritative.
    """
    groups: dict[str, list[QAEvidence]] = {}
    for evidence in candidates:
        if evidence.kind != "published_report" or evidence.superseded:
            continue
        label = (evidence.report_label or "").upper()
        if label not in _POSITIVE_LABELS | _NEGATIVE_LABELS:
            continue
        signature = " ".join(re.findall(r"\w+", (evidence.title or "").casefold()))
        if not signature:
            continue
        groups.setdefault(signature, []).append(evidence)
    conflicts: list[list[QAEvidence]] = []
    for items in groups.values():
        labels = {(item.report_label or "").upper() for item in items}
        if labels & _POSITIVE_LABELS and labels & _NEGATIVE_LABELS:
            conflicts.append(items)
    facts = {}
    for item in candidates:
        if item.superseded or item.kind != "official_source":
            continue
        if all((item.jurisdiction, item.election_type, item.fact_key, item.fact_value)):
            key = ("reviewed", item.jurisdiction.casefold(), item.election_type.casefold(), item.fact_key.casefold())
            facts.setdefault(key, []).append((item, _canonical_value(item.fact_value)))
        elif item.title:
            # Only compare otherwise identical statements with one explicit quantity.
            # Keep names, word order, units and dates in the claim signature.
            body = " ".join(item.excerpt.casefold().split())
            quantities = list(CLAIM_QUANTITY.finditer(body))
            if len(quantities) == 1:
                number = quantities[0]
                key = ("literal", item.jurisdiction, item.election_type, item.title.strip().casefold(),
                       body[:number.start()] + "#" + body[number.end():])
                facts.setdefault(key, []).append((item, _canonical_value(number.group())))
    for items in facts.values():
        for (left, first), (right, second) in combinations(items, 2):
            if left.evidence_id in right.predecessors or right.evidence_id in left.predecessors:
                continue
            if first == second:
                continue
            if left.effective_until and right.effective_from and left.effective_until <= right.effective_from:
                continue
            if right.effective_until and left.effective_from and right.effective_until <= left.effective_from:
                continue
            conflicts.append([left, right])
    return conflicts


def _fact_binding_conflicts(
    candidates: list[QAEvidence], decisions: list[EvidenceDecision]
) -> set[str]:
    """Return evidence IDs whose eligible fact bindings disagree on a value.

    Two otherwise-eligible official records that bind different values for the
    same requested relationship (same predicate and subject) cannot both be
    forwarded without choosing between them, so the whole selection abstains.
    A supersession relationship (one record is a predecessor of the other) is
    a correction, not a contradiction, and never counts as a conflict.
    """
    by_id = {str(evidence.evidence_id): evidence for evidence in candidates}
    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for evidence, decision in zip(candidates, decisions):
        if not decision.eligible or not decision.fact_bindings:
            continue
        for predicate, subject, value in decision.fact_bindings:
            key = (predicate, subject.casefold())
            groups.setdefault(key, []).append(
                (str(evidence.evidence_id), value.casefold())
            )

    def linked(left: str, right: str) -> bool:
        left_evidence = by_id.get(left)
        right_evidence = by_id.get(right)
        if left_evidence is None or right_evidence is None:
            return False
        return (
            right_evidence.predecessors
            and left in {str(predecessor) for predecessor in right_evidence.predecessors}
        ) or (
            left_evidence.predecessors
            and right in {str(predecessor) for predecessor in left_evidence.predecessors}
        )

    conflicting: set[str] = set()
    for bindings in groups.values():
        if len({value for _, value in bindings}) <= 1:
            continue
        if any(
            value_a != value_b and not linked(id_a, id_b)
            for index, (id_a, value_a) in enumerate(bindings)
            for id_b, value_b in bindings[index + 1:]
        ):
            conflicting.update(id for id, _ in bindings)
    return conflicting


def select_evidence(
    candidates: list[QAEvidence],
    analysis: QueryAnalysis,
    *,
    max_selected: int = 8,
    simple_max_selected: int = 3,
) -> EvidenceSelection:
    decisions = [_assess(analysis, evidence) for evidence in candidates]
    if analysis.non_factual:
        # A forecast, a request for voting advice or an unattributed judgement
        # has no factual answer in any source: abstain explicitly, whatever
        # the overlap of the retrieved passages.
        return EvidenceSelection(
            selected=(), status_only=(), decisions=tuple(decisions), sufficient=False,
            coverage="none",
            reasons=("non_factual_question", f"{analysis.non_factual}_not_answerable"),
            analysis=analysis,
        )
    by_id = {str(evidence.evidence_id): evidence for evidence in candidates}
    status_only = tuple(
        evidence for evidence, decision in zip(candidates, decisions)
        if decision.reasons == ("unreviewed_source",)
        or "unreviewed_source" in decision.reasons
    )
    scope_exclusions = {"jurisdiction_mismatch", "entity_mismatch", "temporal_mismatch",
                        "unreviewed_source", "synthetic_source", "low_relevance"}
    relevant_scopes = {(i.jurisdiction, i.election_type, i.fact_key) for i, d in zip(candidates, decisions)
                       if i.fact_key and d.eligible}
    conflicts = _contradictory_claims([
        item for item, decision in zip(candidates, decisions)
        if not scope_exclusions.intersection(decision.reasons) or (item.fact_key and
            (item.jurisdiction, item.election_type, item.fact_key) in relevant_scopes
            and not {"unreviewed_source", "synthetic_source"}.intersection(decision.reasons))
    ])
    if conflicts:
        conflict_ids = {
            str(evidence.evidence_id) for group in conflicts for evidence in group
        }
        decisions = [
            replace(
                decision,
                eligible=False,
                reasons=tuple(dict.fromkeys(
                    decision.reasons + ("contradictory_evidence",)
                )),
            )
            if decision.evidence_id in conflict_ids
            else decision
            for decision in decisions
        ]
        reasons: list[str] = ["contradictory_evidence"]
        if status_only:
            reasons.append("unreviewed_source")
        for decision in decisions:
            reasons.extend(decision.reasons)
        return EvidenceSelection(
            selected=(), status_only=status_only,
            decisions=tuple(decisions), sufficient=False,
            coverage="none", reasons=tuple(dict.fromkeys(reasons)), analysis=analysis,
        )
    fact_conflict_ids = _fact_binding_conflicts(candidates, decisions)
    if fact_conflict_ids:
        decisions = [
            replace(
                decision,
                eligible=False,
                reasons=tuple(dict.fromkeys(
                    decision.reasons + ("conflicting_fact_values",)
                )),
            )
            if decision.evidence_id in fact_conflict_ids
            else decision
            for decision in decisions
        ]
        reasons: list[str] = ["conflicting_fact_values"]
        if status_only:
            reasons.append("unreviewed_source")
        for decision in decisions:
            reasons.extend(decision.reasons)
        return EvidenceSelection(
            selected=(), status_only=status_only,
            decisions=tuple(decisions), sufficient=False,
            coverage="none", reasons=tuple(dict.fromkeys(reasons)), analysis=analysis,
        )
    searched = {evidence.evidence_id: rank for rank, evidence in enumerate(candidates)}
    eligible: list[tuple[QAEvidence, EvidenceDecision]] = [
        (evidence, decision)
        for evidence, decision in zip(candidates, decisions)
        if decision.eligible
    ]
    for_somebody_else = about_somebody_else(analysis.analysis_text)
    eligible.sort(
        key=lambda pair: (
            # A page that speaks of voting for others comes before one that only speaks of voting.
            for_somebody_else and not about_somebody_else(_text(pair[0])),
            -pair[1].score,
            -(pair[0].published_at.timestamp() if pair[0].published_at else 0.0),
            searched[pair[0].evidence_id],  # equal scores keep the order search gave them
        )
    )

    if not analysis.requires_history and _is_administrative(analysis) and any(
        decision.authority in {"primary_official", "official_correction"}
        for _, decision in eligible
    ):
        eligible = [
            (evidence, decision)
            for evidence, decision in eligible
            if decision.authority in {"primary_official", "official_correction"}
        ]

    if not eligible:
        reasons = []
        if status_only:
            reasons.append("unreviewed_source")
        for decision in decisions:
            reasons.extend(decision.reasons)
        return EvidenceSelection(
            selected=(), status_only=status_only,
            decisions=tuple(decisions), sufficient=False,
            coverage="none", reasons=tuple(dict.fromkeys(reasons)), analysis=analysis,
        )

    if analysis.requires_history:
        current = [
            (evidence, decision)
            for evidence, decision in eligible
            if "current" in decision.matched_requirements
        ]
        historical = [
            (evidence, decision)
            for evidence, decision in eligible
            if "historical" in decision.matched_requirements
        ]
        current.sort(key=lambda pair: (-pair[1].score, pair[0].evidence_id))
        historical.sort(key=lambda pair: (-pair[1].score, pair[0].evidence_id))
        chosen: list[QAEvidence] = []
        seen: set = set()
        linked = [(new, old) for new, _ in current for old, _ in historical
                  if old.evidence_id in new.predecessors]
        if linked:
            new, old = linked[0]
            chosen.extend([new, old][:max_selected])
            seen.update(item.evidence_id for item in chosen)
        for group in (() if linked else (current[:2], historical[:2], eligible)):
            for evidence, _decision in group:
                if evidence.evidence_id in seen:
                    continue
                seen.add(evidence.evidence_id)
                chosen.append(evidence)
                if len(chosen) >= max_selected:
                    break
            if len(chosen) >= max_selected:
                break
        sufficient = bool(current and historical)
        coverage = "complete" if sufficient else (
            "partial" if chosen else "none"
        )
        reasons = () if sufficient else ("insufficient_coverage",)
    else:
        chosen = [evidence for evidence, _decision in eligible[:simple_max_selected]]
        sufficient = bool(chosen)
        coverage = "complete" if sufficient else "none"
        reasons = ()

    # Deduplicate by canonical URL/content hash while preserving rank order.
    # For secondary/reviewed reporting, the same independence group through
    # different URLs is one origin, not independent corroboration. Primary
    # official documents in the same group may cover different facts and are
    # retained.
    deduped: list[QAEvidence] = []
    seen_docs = set()
    seen_independence_groups = set()
    for evidence in chosen:
        key = evidence.evidence_id if evidence.series_key else evidence.content_hash or evidence.url
        if key in seen_docs:
            continue
        group = (evidence.independence_group or "").strip().casefold()
        official = evidence.source_authority in {"primary_official", "official_correction"}
        if group and not official:
            if group in seen_independence_groups:
                continue
            seen_independence_groups.add(group)
        seen_docs.add(key)
        deduped.append(evidence)

    if analysis.requires_history:
        current_ids = {d.evidence_id for _, d in current}
        historical_ids = {d.evidence_id for _, d in historical}
        sufficient = any(
            str(new.evidence_id) in current_ids and str(old.evidence_id) in historical_ids
            and new.evidence_id != old.evidence_id
            and (not (new.series_key or old.series_key) or old.evidence_id in new.predecessors)
            for new in deduped for old in deduped
        )
        coverage = "complete" if sufficient else "partial" if deduped else "none"
        reasons = () if sufficient else ("insufficient_coverage",)

    return EvidenceSelection(
        selected=tuple(deduped), status_only=status_only,
        decisions=tuple(decisions), sufficient=sufficient,
        coverage=coverage if deduped else "none",
        reasons=tuple(reasons), analysis=analysis,
    )
