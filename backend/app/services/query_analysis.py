"""Deterministic, inspectable question analysis for evidence retrieval.

This layer extracts only what the question states. It never invents an entity,
year, jurisdiction or election type. Model-provided intent/entities may be
passed in by the caller, but deterministic text evidence remains authoritative
for the gate's scope checks.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from app.modules.ai.countdown import countdown_event
from app.services.fact_grounding import FactRequest, requests as fact_requests_of
from app.services.question_wording import IN_THE_NAME_OF, WHO_DESCRIBES, usual_words
from app.services.temporal_query import TemporalQuery, interpret
from app.services.text_terms import STOPWORDS, content_terms

NIGERIAN_STATES = frozenset(
    {
        "abia", "adamawa", "akwa ibom", "anambra", "bauchi", "bayelsa",
        "benue", "borno", "cross river", "delta", "ebonyi", "edo", "ekiti",
        "enugu", "gombe", "imo", "jigawa", "kaduna", "kano", "katsina",
        "kebbi", "kogi", "kwara", "lagos", "nasarawa", "niger", "ogun",
        "ondo", "osun", "oyo", "plateau", "rivers", "sokoto", "taraba",
        "yobe", "zamfara", "federal capital territory", "fct", "abuja",
    }
)

PARTIES = frozenset({"apc", "pdp", "lp", "apga", "nnpp", "ypp", "adc", "sdp"})
PARTY_ALIASES = (
    (r"\blabour party\b", "LP"),
    (r"\ball progressives congress\b", "APC"),
    (r"\bpeoples democratic party\b", "PDP"),
    (r"\ball progressives grand alliance\b", "APGA"),
    (r"\bnew nigeria peoples party\b", "NNPP"),
    (r"\byoung progressives party\b", "YPP"),
    (r"\bafrican democratic congress\b", "ADC"),
    (r"\bsocial democratic party\b", "SDP"),
)
ORGANISATIONS = frozenset(
    {
        "inec", "nba", "us", "united states", "federal high court",
        "supreme court", "european union", "commonwealth",
    }
)
ORGANISATION_PATTERN = re.compile(
    r"\b(" + "|".join(sorted(map(re.escape, ORGANISATIONS | PARTIES), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

ELECTION_TYPES: dict[str, tuple[str, ...]] = {
    "presidential": (r"\bpresidential\b", r"\bpresident\b"),
    "governorship": (r"\bgovernorship\b", r"\bgubernatorial\b", r"\bgovernor\b"),
    "senatorial": (r"\bsenatorial\b", r"\bsenate\b"),
    "house_of_representatives": (r"\bhouse of representatives\b", r"\brepresentatives\b"),
    "national_assembly": (r"\bnational assembly\b",),
    "state_house_of_assembly": (r"\bhouses? of assembly\b", r"\bstate assembl(?:y|ies)\b"),
    "local_government": (r"\blocal government\b", r"\blga\b"),
    "bye_election": (r"\bbye[- ]election\b", r"\bby[- ]election\b"),
    "general": (r"\bgeneral election\b", r"\bgeneral elections\b"),
}

FACT_PATTERNS: dict[str, re.Pattern] = {
    "date": re.compile(
        r"\b(when|what date|what time|date|time|hours?|timetable|schedule|day|month|year)\b"
        r"|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
        r"|\b(?:january|february|march|april|june|july|august|september|october|november|december)\b"
        # "May I vote for my father?" is not about the month.
        r"|\b(?:in|of|by|until|since|next|last|this|\d{1,2}(?:st|nd|rd|th)?)\s+may\b|\bmay\s+\d",
        re.IGNORECASE,
    ),
    "result": re.compile(
        r"\b(result|results|won|winner|winners|vote|votes|polled|score|scored|"
        r"declared|returned elected|came second|runner[- ]up)\b",
        re.IGNORECASE,
    ),
    "count": re.compile(
        r"\b(how many|number of|total|maximum|minimum|figure|figures|statistic|statistics)\b",
        re.IGNORECASE,
    ),
    "procedure": re.compile(
        r"\b(can i|am i|allowed|must|require|required|need|where|how do|how can|"
        r"open|close|accredit|accreditation|pvc|bvas|polling unit|presiding officer|"
        r"register|eligible|vote|voting)\b",
        re.IGNORECASE,
    ),
    "correction": re.compile(
        r"\b(change|changed|correction|corrected|revised|reschedul\w*|original|previous|"
        r"earlier|supersed\w*|history)\b",
        re.IGNORECASE,
    ),
    "veracity": re.compile(
        r"\b(true|false|fake|real|genuine|fabricated|misleading|rumou?r|viral|debunk|"
        r"disown|no evidence|did .{0,60}(release|write|call|order|cancel|postpone|rig|delete))\b",
        re.IGNORECASE,
    ),
    "identity": re.compile(
        r"\b(who is|who was|chairman|chairperson|president|governor|candidate|"
        r"presiding officer|name)\b",
        re.IGNORECASE,
    ),
    "first": re.compile(r"\b(first|since|history|ever)\b", re.IGNORECASE),
}

_MAY_VOTE = re.compile(r"\b(?:can|could|may|might|must|should|able|allow(?:ed)?|let|cannot|need|bring|required?)\b", re.IGNORECASE)
_TO_VOTE = re.compile(r"\bvote\b(?!\s+(?:counts?|shares?|tall(?:y|ies)|margins?|totals?)\b)", re.IGNORECASE)

# "How can I contact INEC?" asks for contact details, not a polling procedure.
CONTACT_ASK = re.compile(
    r"\b(?:how|where)\s+(?:can|do|could|should|to|may)\s+"
    r"(?:(?:i|we|you|one|people|citizens|voters)\s+)?"
    r"(?:contact|reach|call|phone|e-?mail|get in touch with)\b"
    # "Where is the INEC headquarters?", "What is INEC's phone number?"
    r"|\b(?:where|what)(?:['’]s|\s+(?:is|are))\s+(?:the\s+)?(?:inec(?:['’]s)?\s+)?"
    r"(?:headquarters|head\s+office|(?:phone|telephone|hotline|contact)\s+numbers?|e-?mail(?:\s+address)?|hotlines?)\b",
    re.IGNORECASE,
)
PREMISE_ACTION = re.compile(
    r"\b(postpon(?:e|ed|ement)|reschedul(?:e|ed|ing)|cancel(?:led|ed)?|"
    r"rig(?:ged|ging)?|delet(?:e|ed|ing)|arrest(?:ed)?|resign(?:ed)?|"
    r"ban(?:ned)?|died?|won)\b",
    re.IGNORECASE,
)
PREMISE_CUE = re.compile(r"\b(why|did|does|has|have|was|were|is it true)\b", re.IGNORECASE)
YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
HISTORY_WORDS = re.compile(
    r"\b(change|changed|corrected|revised|reschedul\w*|original|previous|earlier|supersed\w*|history)\b"
    r"|\bcorrection\b(?!\s+notice)",
    re.IGNORECASE,
)
CURRENT_WORDS = re.compile(
    r"\b(current|now|today|latest|next|upcoming|this|present)\b", re.IGNORECASE
)
PAST_WORDS = re.compile(
    r"\b(last|previous|former|history|historical|before|was|were|past)\b", re.IGNORECASE
)
PERSON_TITLE = re.compile(
    r"\b(?:President|Governor|Senator|Mr|Mrs|Miss|Prof|Professor|Dr|Chief)\s+"
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
)
NOT_NAMES = frozenset(
    {
        "when", "what", "which", "who", "whom", "whose", "why", "how",
        "where", "whether", "did", "does", "has", "have", "was", "were",
        "is", "can", "could", "should", "the", "this", "that", "these",
        "those", "on", "in", "at", "for", "from", "with", "and", "or",
        "january", "february", "march", "april", "may", "june", "july",
        "august", "september", "october", "november", "december",
        "president", "governor", "senator", "mr", "mrs", "prof", "professor",
        "dr", "abeg", "wetin", "kedu", "wane", "kí", "ní", "àwọn",
    }
)


@dataclass(frozen=True)
class EvidenceRequirement:
    id: str
    kind: str
    terms: tuple[str, ...]
    year: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class QueryAnalysis:
    clock: TemporalQuery
    original_text: str
    analysis_text: str
    language: str
    intent: str
    topics: tuple[str, ...]
    election_types: tuple[str, ...]
    years: tuple[int, ...]
    boundary_years: tuple[int, ...]
    target_years: tuple[int, ...]
    lower_bound_year: int | None
    upper_bound_year: int | None
    states: tuple[str, ...]
    organisations: tuple[str, ...]
    parties: tuple[str, ...]
    person_names: tuple[str, ...]
    requested_facts: frozenset[str]
    core_facts: frozenset[str]
    temporal_mode: str
    requires_history: bool
    multi_fact: bool
    premise_bearing: bool
    premise_action: str | None
    national: bool
    content_terms: tuple[str, ...]
    requirements: tuple[EvidenceRequirement, ...]
    fact_requests: tuple[FactRequest, ...] = field(default_factory=tuple)
    notes: tuple[str, ...] = field(default_factory=tuple)
    # Question form (see ``question_form``). These describe the relationship the
    # question asks for, so the gate can tell topical overlap from an answer.
    non_factual: str | None = None
    answer_type: str | None = None
    focus_terms: tuple[str, ...] = ()
    focus_mode: str = "all"
    content_question: bool = False
    count_head: str | None = None
    instruments: tuple[tuple[str, int], ...] = ()
    answer_min: int = 1

    @property
    def asks_about_past_year(self) -> bool:
        return bool(self.clock.mode == "current" and self.temporal_mode == "historical" and self.target_years
                    and re.search(r"\b(was|were|did|during|historically)\b", self.analysis_text, re.I)
                    and not re.search(r"\b(current(?:ly)?|today|now|latest|still)\b", self.analysis_text, re.I))

    def to_dict(self) -> dict:
        value = asdict(self)
        value["clock"] = {"mode": self.clock.mode, "known_at": self.clock.known_at.isoformat(), "valid_at": self.clock.valid_at.isoformat()}
        value["requested_facts"] = sorted(self.requested_facts)
        value["core_facts"] = sorted(self.core_facts)
        value["requirements"] = [requirement.to_dict() for requirement in self.requirements]
        value["fact_requests"] = [
            {"predicate": req.predicate, "answer_type": req.answer_type,
             "subject": req.subject, "supplied": req.supplied}
            for req in self.fact_requests
        ]
        return value


# --- question form ------------------------------------------------------------
# A question can share every topic word with a passage and still ask for a
# relationship the passage does not state: a forecast, a judgement, a list of a
# given kind, a count of a given thing, or the content of a named statement.
# These patterns describe the requested relationship; they never name a party,
# person, date or document.

# Forecasts of an electoral outcome. Scheduled facts ("when will the election
# hold", "will polls open at 8:30") are not forecasts; neither are rules about
# what a candidate needs to win.
PREDICTION = re.compile(
    r"\b(?:will|would|shall|go|going\s+to|likely\s+to|expected\s+to)\s+(?:\S+\s+){0,6}?"
    r"(?:win|lose|sweep|clinch|be\s+(?:re-?)?elected|emerge\s+(?:as\s+)?(?:the\s+)?winner|"
    r"(?:retain|keep|hold\s+on\s+to)\s+(?:\w+\s+)?(?:power|seat|presidency|office))\b"
    r"|\b(?:who|which\s+\w+)\s+(?:will|would|is\s+going\s+to)\s+(?:be\s+the\s+next\s+|become\s+(?:the\s+)?(?:next\s+)?)"
    r"(?:president|governor|senator|winner)\b"
    r"|\b(?:predict\w*|forecast\w*|projected\s+winner|favou?rite\s+to\s+win|front[- ]?runner|"
    r"likely\s+winner|odds\s+of|chances?\s+(?:of|to)\s+win\w*)\b",
    re.IGNORECASE,
)
PREDICTION_EXEMPT = re.compile(
    r"\b(?:need|needs|needed|required|require|requires|must)\s+(?:\S+\s+){0,3}?to\s+(?:win|be\s+elected)\b"
    r"|\bto\s+be\s+declared\b"
    # A rule about any candidate under a stated condition ("will a candidate
    # lose if they fall below the threshold?") asks what the law provides.
    r"|\b(?:a|any|every|each)\s+(?:candidate|party|contestant)\b.*\b(?:if|unless|without|fails?\s+to)\b",
    re.IGNORECASE,
)
# Requests for advice or a value ranking between parties or candidates.
OPINION = re.compile(
    r"\bshould\s+(?:i|we|nigerians|people|voters|one)\s+vote\s+for\b"
    r"|\b(?:who|which\s+(?:party|candidate))\s+should\s+(?:i|we|nigerians|people|voters|one)\s+(?:vote|support|choose|pick)\b"
    r"|\b(?:best|better|worst|greatest)\s+(?:political\s+)?(?:party|parties|candidate|candidates|choice)\b"
    r"|\b(?:right|wise|correct|smart)\s+(?:choice|party|candidate)\b"
    r"|\bwho\s+deserves\b|\brecommend\w*\s+(?:a\s+|which\s+)?(?:party|candidate)\b",
    re.IGNORECASE,
)
# Judgements of quality or success. An attributed judgement ("did observers
# say it went well?") is a factual question about a statement and is exempt.
EVALUATIVE = re.compile(
    r"\b(?:go|goes|went|gone|going)\s+(?:well|smoothly|badly|fine)\b"
    r"|\bhow\s+well\b"
    r"|\b(?:successful|a\s+success|a\s+failure|free\s+and\s+fair|well[- ]organi[sz]ed)\b",
    re.IGNORECASE,
)
# Questions about the standard itself ("what makes a poll free and fair under
# the law?") ask for criteria, not for a judgement of a particular event.
EVALUATIVE_EXEMPT = re.compile(
    r"\bwhat\s+makes\b|\b(?:criteria|criterion|requirements?|conditions?|standards?|definitions?|"
    r"defined?|means?|meaning)\b"
    r"|\bunder\s+(?:the\s+)?(?:[\w-]+\s+){0,4}?(?:act|law|constitution|guidelines|regulations|code)\b",
    re.IGNORECASE,
)
ATTRIBUTION = re.compile(
    r"\b(?:say|says|said|state|states|stated|according\s+to|describe[ds]?|report(?:ed|s)?|"
    r"rate[ds]?|assess(?:ed|es|ment)?|claim(?:ed|s)?|announce[ds]?|confirm(?:ed|s)?|"
    r"declare[ds]?|observers?|call(?:ed|s)?)\b",
    re.IGNORECASE,
)
_CONTENT_VERBS = r"(?:say|said|says|state|stated|announce|announced|reveal|revealed|provide|provides|stipulate|stipulates)"
CONTENT_ABOUT = re.compile(
    r"\bwhat\s+(?:does|did|do|has|have)\s+(?P<speaker>.+?)\s+" + _CONTENT_VERBS
    + r"\s+(?:about|on|regarding|concerning)\s+(?P<topic>.+?)\s*\??\s*$",
    re.IGNORECASE,
)
SUBJECT_ABOUT = re.compile(
    r"\bwhat\s+(?:is|are|was|were)\s+(?P<topic>.+?)\s+(?:all\s+)?about\s*[?.]?\s*$"
    r"|\bwhat\s+(?P<topic2>.+?)\s+(?:is|are|was|were)\s+(?:all\s+)?about\s*[?.]?\s*$",
    re.IGNORECASE,
)
ATTRIBUTE = re.compile(
    r"^\s*what\s+(?:is|are|was|were)\s+(?:the\s+)?(?P<np>.+?)"
    r"(?:\s+(?:in|of|for|at|on|during|by|from|to|ahead|across|under|between|among|amongst|with|per)\b.*)?\s*\??\s*$",
    re.IGNORECASE,
)
HOW_MANY = re.compile(
    r"\b(?:how\s+many|number\s+of)\s+(?P<np>(?:[\w'-]+\s+){0,3}?[\w'-]+?)"
    r"(?=\s+(?:are|is|was|were|does|do|did|can|could|will|would|has|have|had|in|on|at|for|of|per|there)\b|\s*\??\s*$)",
    re.IGNORECASE,
)
# A topic phrase ends at a preposition, relative clause or participle.
TOPIC_END = re.compile(
    r"\s+(?:in|of|for|to|linked|that|which|who|by|from|at|during|with|ahead|under|on|against)\b.*$",
    re.IGNORECASE,
)
# Attribute heads that name a slot rather than a topic ("email address").
LIGHT_HEADS = frozenset({
    "address", "addresses", "number", "numbers", "name", "names", "details", "detail",
    "information", "list", "figure", "figures", "value", "status", "title", "role",
    "type", "kind", "line", "lines",
})
# Attribute phrases that request a date/time are handled by the date matchers.
TIME_HEADS = frozenset({
    "date", "dates", "time", "times", "day", "days", "deadline", "hours", "hour",
    "month", "year", "schedule", "timetable",
})
INSTRUMENT = re.compile(
    r"\b(?P<name>[a-z]+\s+(?:act|law|constitution|policy|guidelines|regulations|bill|code))"
    r"\s*,?\s*(?:of\s+)?(?P<year>(?:19|20)\d{2})\b",
    re.IGNORECASE,
)
ANSWER_TYPES = (
    (re.compile(r"\b(?:which|what)\s+(?:nigerian\s+)?states?\b", re.I), "state"),
    (re.compile(r"\b(?:which|what)\s+(?:political\s+)?part(?:y|ies)\b", re.I), "party"),
    (re.compile(r"\b(?:which|what)\s+(?:\w+\s+)?(?:candidates?|persons?|people|officials?)\b", re.I), "person"),
    (re.compile(r"\bwho\s+(?:is|are|was|were)\s+the\s+(?:\w+\s+){0,3}?(?:candidates|contestants|aspirants)\b", re.I), "person"),
)


def _phrase_terms(phrase: str, *, drop: set[str]) -> list[str]:
    phrase = re.sub(r"['’]s\b", "", phrase)
    # "What is BVAS used for?" asks about BVAS, not about "used".
    return [term for term in content_terms(phrase)
            if term not in drop and term not in {"used", "called", "meant"} and not YEAR.fullmatch(term)]


def question_form(text: str, *, organisations: tuple[str, ...] = (),
                  parties: tuple[str, ...] = (), states: tuple[str, ...] = ()) -> dict:
    """Describe the relationship a question requests (deterministic, inspectable)."""
    form: dict = {"non_factual": None, "answer_type": None, "focus_terms": (),
                  "focus_mode": "all", "content_question": False, "count_head": None,
                  "instruments": (), "answer_min": 1}
    attributed = bool(ATTRIBUTION.search(text))
    if PREDICTION.search(text) and not PREDICTION_EXEMPT.search(text):
        form["non_factual"] = "prediction"
    elif OPINION.search(text):
        form["non_factual"] = "opinion"
    elif EVALUATIVE.search(text) and not attributed and not EVALUATIVE_EXEMPT.search(text):
        form["non_factual"] = "evaluative"
    for pattern, kind in ANSWER_TYPES:
        match = pattern.search(text)
        if match:
            form["answer_type"] = kind
            # A plural list question ("which states", "who are the candidates")
            # is answered by at least two values, not one incidental mention.
            if re.search(r"(?:states|parties|candidates|persons|people|officials|contestants|aspirants)\b",
                         match.group(0), re.I):
                form["answer_min"] = 2
            break
    drop = {org.casefold() for org in organisations} | {p.casefold() for p in parties}
    drop |= {"inec", "nigeria", "nigerian", "nigerians"} | set(states)
    content = CONTENT_ABOUT.search(text) or SUBJECT_ABOUT.search(text)
    if content:
        raw = content.groupdict().get("topic") or content.groupdict().get("topic2") or ""
        topic = TOPIC_END.sub("", raw.strip(" ?."))
        terms = _phrase_terms(topic, drop=drop)
        if terms:
            form.update(content_question=True, focus_terms=tuple(terms), focus_mode="all")
    else:
        count = HOW_MANY.search(text)
        attribute = ATTRIBUTE.search(text)
        if count:
            words = [w for w in re.findall(r"[\w'-]+", count.group("np").casefold())
                     if w not in STOPWORDS and not YEAR.fullmatch(w)]
            if words:
                form["count_head"] = words[-1].strip("'-")
                form["answer_type"] = form["answer_type"] or "count"
        elif attribute:
            terms = _phrase_terms(attribute.group("np"), drop=drop)
            if terms and terms[-1] not in TIME_HEADS and terms[0] not in TIME_HEADS:
                head = terms[-1]
                if head in LIGHT_HEADS:
                    modifiers = tuple(term for term in terms[:-1] if term not in LIGHT_HEADS)
                    if modifiers:
                        form.update(focus_terms=modifiers, focus_mode="any")
                else:
                    form.update(focus_terms=(head,), focus_mode="all")
    form["instruments"] = tuple(dict.fromkeys(
        (" ".join(match.group("name").casefold().split()), int(match.group("year")))
        for match in INSTRUMENT.finditer(text)
        if match.group("name").split()[0].casefold() not in STOPWORDS
    ))
    return form


def _intent(text: str, facts: set[str], premise: bool) -> str:
    if "veracity" in facts or premise:
        return "claim_check"
    if "result" in facts:
        return "results"
    if "identity" in facts and "date" not in facts:
        return "candidates_parties"
    if "correction" in facts or "date" in facts:
        return "election_schedule"
    if "procedure" in facts or "count" in facts:
        return "polling_procedure"
    return "other_electoral"


def _proper_names(text: str) -> tuple[str, ...]:
    names = []
    for match in PERSON_TITLE.finditer(text):
        word = match.group(1)
        if word.casefold() in NOT_NAMES:
            continue
        names.append(word)
    return tuple(dict.fromkeys(names))


def _year_contexts(text: str):
    years = []
    boundaries = set()
    lower = None
    upper = None
    for match in YEAR.finditer(text):
        value = int(match.group(1))
        years.append(value)
        prefix = text[max(0, match.start() - 18):match.start()].casefold()
        if re.search(r"\b(before|until|up to)\s*$", prefix):
            boundaries.add(value)
            upper = value if upper is None else min(upper, value)
        elif re.search(r"\b(after|since)\s*$", prefix):
            boundaries.add(value)
            lower = value if lower is None else max(lower, value)
    return tuple(dict.fromkeys(years)), tuple(sorted(boundaries)), lower, upper


def analyze_question(
    text: str,
    *,
    original_text: str | None = None,
    language: str = "en",
    intent: str | None = None,
    topics: tuple[str, ...] | list[str] = (),
    entities: tuple[dict, ...] | list[dict] = (),
    asked_at: datetime | None = None,
) -> QueryAnalysis:
    asked_at = asked_at or datetime.now(timezone.utc)
    original_text = original_text or text
    event = countdown_event(text)  # the date is needed; code counts the days
    if event:
        text = f"When is the {event}?"
    text = usual_words(text)
    facts: set[str] = set()
    for name, pattern in FACT_PATTERNS.items():
        asked = WHO_DESCRIBES.sub(" ", IN_THE_NAME_OF.sub(" ", text)) if name == "identity" else text
        if name == "result" and _MAY_VOTE.search(text):
            asked = _TO_VOTE.sub(" ", text)  # it asks whether somebody may vote, not how people voted
        if pattern.search(asked):
            facts.add(name)
    if CONTACT_ASK.search(text):
        facts.add("contact")
        if not FACT_PATTERNS["procedure"].search(CONTACT_ASK.sub(" ", text)):
            facts.discard("procedure")

    premise_match = PREMISE_ACTION.search(text)
    premise = bool(premise_match and PREMISE_CUE.search(text))
    action = premise_match.group(1).casefold() if premise_match else None
    if premise and action:
        # Causal postponement questions need a current date to correct the
        # premise; yes/no event questions need explicit veracity evidence.
        if action.startswith("postpon") or action.startswith("reschedul"):
            facts.discard("veracity")
            facts.add("date")
        else:
            facts.add("veracity")

    states = tuple(
        state for state in sorted(NIGERIAN_STATES, key=len, reverse=True)
        if re.search(r"(?<![\w])" + re.escape(state) + r"(?![\w])", text.casefold())
    )
    # Collapse aliases to the full state name when both occur.
    if "abuja" in states and "federal capital territory" in states:
        states = tuple(s for s in states if s != "abuja")

    orgs = tuple(dict.fromkeys(
        match.group(1).upper() if match.group(1).casefold() in ORGANISATIONS
        else match.group(1).upper()
        for match in ORGANISATION_PATTERN.finditer(text)
    ))
    parties = {org for org in orgs if org.casefold() in PARTIES}
    for pattern, party in PARTY_ALIASES:
        if re.search(pattern, text, re.IGNORECASE):
            parties.add(party)
    parties = tuple(sorted(parties))
    organisations = tuple(sorted({org for org in orgs if org.casefold() not in PARTIES}))

    model_names = tuple(
        str(entity.get("text", "")).strip()
        for entity in entities
        if str(entity.get("kind", "")) == "person" and str(entity.get("text", "")).strip()
    )
    person_names = tuple(dict.fromkeys(model_names + _proper_names(text)))

    election_types = tuple(
        name for name, patterns in ELECTION_TYPES.items()
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
    )
    years, boundary_years, lower_bound, upper_bound = _year_contexts(text)
    target_years = tuple(year for year in years if year not in boundary_years)
    clock = interpret(text, asked_at)
    requires_history = bool(HISTORY_WORDS.search(text)) and clock.mode == "current"
    if target_years:
        if any(year > asked_at.year for year in target_years):
            temporal_mode = "future"
        elif any(year == asked_at.year for year in target_years):
            temporal_mode = "current"
        else:
            temporal_mode = "historical"
    elif CURRENT_WORDS.search(text):
        temporal_mode = "current"
    elif PAST_WORDS.search(text):
        temporal_mode = "historical"
    else:
        temporal_mode = "neutral"

    core_facts = frozenset(fact for fact in facts if fact != "correction")
    multi_fact = requires_history or len(target_years) > 1
    national = bool(
        not states and re.search(r"\b(nigeria|nationwide|national|federal)\b", text, re.I)
    )
    resolved_intent = intent or _intent(text, facts, premise)

    base_terms = [
        term for term in content_terms(text)
        if term not in {str(year) for year in boundary_years}
    ]
    base_terms += [str(year) for year in target_years]
    base_terms += list(election_types)
    base_terms += list(states)
    base_terms += [party.casefold() for party in parties]
    base_terms += [name.casefold() for name in person_names]
    base_terms = list(dict.fromkeys(base_terms))

    requirements: list[EvidenceRequirement] = []
    if requires_history:
        current_terms = list(dict.fromkeys(
            base_terms + ["current", str(asked_at.year), "now", "today"]
        ))
        historical_terms = list(dict.fromkeys(
            base_terms + [
                *[str(year) for year in target_years],
                "earlier", "previous", "original", "revised", "changed", "was",
            ]
        ))
        requirements.append(EvidenceRequirement(
            id="current", kind="current", terms=tuple(current_terms),
            year=asked_at.year,
        ))
        requirements.append(EvidenceRequirement(
            id="historical", kind="historical", terms=tuple(historical_terms),
            year=min(target_years) if target_years else None,
        ))
    else:
        requirements.append(EvidenceRequirement(
            id="primary", kind="primary", terms=tuple(base_terms),
            year=target_years[0] if len(target_years) == 1 else None,
        ))

    notes = []
    if lower_bound is not None:
        notes.append(f"lower_bound_year={lower_bound}")
    if upper_bound is not None:
        notes.append(f"upper_bound_year={upper_bound}")
    if premise:
        notes.append(f"premise_action={action}")

    return QueryAnalysis(
        clock=clock,
        original_text=original_text,
        analysis_text=text,
        language=language,
        intent=resolved_intent,
        topics=tuple(topics),
        election_types=election_types,
        years=years,
        boundary_years=boundary_years,
        target_years=target_years,
        lower_bound_year=lower_bound,
        upper_bound_year=upper_bound,
        states=states,
        organisations=organisations,
        parties=parties,
        person_names=person_names,
        requested_facts=frozenset(facts),
        core_facts=core_facts,
        temporal_mode=temporal_mode,
        requires_history=requires_history,
        multi_fact=multi_fact,
        premise_bearing=premise,
        premise_action=action,
        national=national,
        content_terms=tuple(base_terms),
        requirements=tuple(requirements),
        fact_requests=fact_requests_of(text),
        notes=tuple(notes),
        **question_form(text, organisations=organisations, parties=parties, states=states),
    )
