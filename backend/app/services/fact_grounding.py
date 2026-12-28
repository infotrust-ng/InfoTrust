"""Conservative English fact frames for the public evidence gate.

A value must occupy a supported grammatical slot. Unknown constructions go
to review. These patterns do not establish the truth of a publisher's claim.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.modules.ai.qa_schemas import QAEvidence
    from app.services.query_analysis import QueryAnalysis

MONTHS = "|".join(calendar.month_name[1:])
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
DATE_VALUE = rf"(?:{DAY}\s+(?:{MONTHS}),?\s+\d{{4}}|(?:{MONTHS})\s+{DAY},?\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})"
CALENDAR_DATE = re.compile(rf"\b{DATE_VALUE}\b", re.I)
WEEKDAY = r"(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?"
TIME_VALUE = r"(?:\d{1,2}[:.]\d{2}\s*(?:[ap]m)?|\d{1,2}\s*[ap]m)\b"
NAME = r"[A-Z][a-zÀ-ž’'-]+(?:\s+[A-Z][a-zÀ-ž’'-]+){1,3}"
N = r"\d+(?:,\d{3})*"
UNCERTAIN = re.compile(r"\b(?:not|never|if|unless|rumou?r|unconfirmed|might|could|fake|alleged\w*|proposed|purported|claims?|disputed|denied|training|rehearsal)\b|n['’]t\b|\?", re.I)
ELECTION = r"(?:elections?|poll)"
SCOPED_TYPES = {
    "presidential": r"president(?:ial)?", "governorship": r"govern(?:orship|or)|gubernatorial",
    "senatorial": r"senat(?:orial|e)", "general": r"general",
    "local_government": "local government", "bye_election": "bye?[- ]election",
    "house_of_representatives": "house of representatives",
    "state_house_of_assembly": r"houses? of assembly|state assembl(?:y|ies)",
    "national_assembly": "national assembly",
}


def has(pattern: str, text: str) -> bool:
    return bool(re.search(r"\b(?:" + pattern + r")\b", text, re.I))


def date_value(raw: str) -> str:
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        pass
    parts = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", raw, flags=re.I).replace(",", "").split()
    if len(parts) == 3:
        day, month, year = parts if parts[0].isdigit() else [parts[1], parts[0], parts[2]]
        try:
            return date(int(year), list(calendar.month_name).index(month.title()), int(day)).isoformat()
        except ValueError:
            pass
    return ""


@dataclass(frozen=True)
class FactRequest:
    predicate: str
    answer_type: str
    subject: str = ""
    supplied: str = ""


@dataclass(frozen=True)
class Binding:
    predicate: str
    subject: str
    value: str
    passage: str


def requests(text: str) -> tuple[FactRequest, ...]:
    q = text.casefold()
    # Compound requests require a known join. Never silently discard a conjunct.
    winner = has(r"won|winner", q)
    votes = has(r"votes", q)
    if winner and votes and has("winner", q):
        return FactRequest("winner", "person"), FactRequest("votes", "count", "winner")
    if re.search(r"\band\s+(?:how|what|which|who|where|when|is|was|did)\b", q) and not has(r"changed?|rescheduled", q):
        return ()
    dates = CALENDAR_DATE.findall(q)
    explicit = date_value(dates[0]) if len(dates) == 1 else ""
    if len(dates) > 1 or (dates and not explicit):
        return ()
    if has(r"registrations?|register", q) and has(r"close[ds]?|end[sed]*|deadline|closing", q):
        subject = "online" if has("online", q) else "in-person" if has("in[- ]person", q) else ""
        return (FactRequest("registration.close", "date", subject, explicit),)
    if votes and has(r"many|number|polled|received|scored|total", q):
        person = re.search(rf"\b(?:did|that|whether)\s+({NAME})\s+(?:receive|get|poll|score)", text)
        party = re.search(r"\b(?:the )?([A-Z]{2,5}|Labour Party) candidate\b", text)
        subject = person[1] if person else party[1] if party else ""
        supplied = re.search(rf"\b({N})\s+votes\b", q)
        return (FactRequest("votes", "count", subject, supplied[1].replace(",", "") if supplied else ""),)
    if winner and not has(r"true|fake|why|letter|ensure", q):
        return (FactRequest("winner", "person"),)
    if has("candidate", q) and has(r"who|name", q):
        return (FactRequest("candidate", "person"),)
    office = re.search(r"\b(chairman|chairperson|governor|president|presiding officer)\b", q)
    if office and has(r"who|name", q):
        return (FactRequest("officeholder", "person", office[1]),)
    if has(r"law|legal|statute", q):
        return (FactRequest("legal.filing", "document") ,) if has(r"file|filing", q) else ()
    to_vote = has(r"voters?|vote|voting", q)
    at_the_polls = has(r"i|we|you|voters?|people", q) and has(r"polling units?", q) and not has(
        r"agents?|observers?|officials?|staff|journalists?|candidates?", q)
    if (has(r"present|bring|without", q) and (to_vote or at_the_polls)) or (
            to_vote and re.search(r"\b(?:instead of|in place of)\s+(?:a |my |the )?(?:pvc|(?:permanent )?voter'?s? card)\b", q)):
        # A requirement to show one credential cannot establish whether a
        # voter needs a different credential, so keep the one the question names.
        return (FactRequest("voter.credential", "document", supplied=_named_credential(q)),)
    if has("where", q) and has("vote", q):
        return (FactRequest("voter.location", "place"),)
    if has(r"polling|polls?|voting", q) and has(r"hours?|time|open|close", q):
        prop = "open" if has("open", q) else "close" if has("close", q) else "hours"
        return (FactRequest("polls." + prop, "time"),)
    if has("vote", q) and has(r"(?:what|which) time|how late", q):
        # "Until what time can we vote?" is not answered by the day registration ended.
        return (FactRequest("polls." + ("close" if has(r"until|till|latest|late|stop", q) else "hours"), "time"),)
    if has(r"how many|number of", q):
        for unit in ("polling units", "registered voters", "ballots"):
            if unit in q:
                return (FactRequest("total", "count", unit),)
        return ()
    if has(r"elections?|poll", q) and (has(
            r"when|date|schedule|held|take place|hold|(?:what|which) (?:day|week|month)"
            r"|time of (?:the |a )?(?:[\w-]+ ){0,3}elections?", q) or dates):
        # Keep dates of other activities out of the election-day frame.
        if has(r"candidates?|publish|list|registration|accreditation|collection|campaign|first|why|release|results?|announc\w*|cancel\w*", q):
            return ()
        return (FactRequest("election.date", "date", "correction" if has("correction notice", q) else "", explicit),)
    return ()


_DET = r"(?:an?|my|our|their|the|your|his|her)"
_NAMED = re.compile(
    rf"\b(?:without\s+(?:{_DET}\s+)?|(?:bring|present|show|carry)\s+{_DET}\s+)(?!(?:to|at|for|on)\b)"
    r"(.+?)(?:\s+(?:to|at|on|for|when|before|during|in)\b.*)?\s*[?.!]*$")
# Wording that makes a credential rule inapplicable to a current public election:
# drafts, lapsed or withdrawn rules, invented scenarios and other bodies' rules.
_RULE_NOT_IN_FORCE = re.compile(
    r"\b(?:drafts?|expired?|expires|lapsed|repealed|revoked|rescinded|withdrawn|suspended|obsolete|"
    r"no longer|consultation|fictional|fictitious|hypothetical|imaginary|illustrative|example|sample|"
    r"scenario|simulation|simulated|mock|students?|pupils?|schools?|campus|universit(?:y|ies)|club|"
    r"union|association|society|council|congress|convention|primar(?:y|ies)|shareholders?|members?)\b", re.I)
_CREDENTIAL = r"(?:{d}\s+)?(?:valid\s+)?([\w' -]+?)(?:\s*\(([A-Za-z]{{2,10}})\))?".format(d=_DET)
_CREDENTIAL_RULES = (
    # "[All|Every] voters must|shall [physically] present their <credential> ..."
    re.compile(r"(?:^|,\s+)(?:(?:all|every|each|the|registered|eligible)\s+)*voters?\s+(?:must|shall)\s+"
               rf"(?:physically\s+)?present\s+{_CREDENTIAL}(?=\s+(?:at|for|to|and|before|when)\b|\s*$)", re.I),
    # "Only voters who [physically] present their <credential> [and ...] are permitted to vote"
    re.compile(r"(?:^|,\s+)only\s+voters?\s+who\s+(?:physically\s+)?present\s+"
               rf"{_CREDENTIAL}(?:\s+and\s+[\w ]{{1,60}}?)?\s+(?:are|is)\s+(?:permitted|allowed|entitled)\s+to\s+(?:vote|be accredited)\b", re.I),
)


def _named_credential(q: str) -> str:
    m = _NAMED.search(q)
    return " ".join(m[1].split()) if m else ""


def _initials_alias(words: list[str], alias: str) -> str:
    """Return the trailing words whose initials spell ``alias``, else ''."""
    tail = words[-len(alias):] if len(alias) <= len(words) else []
    return " ".join(tail).casefold() if tail and "".join(w[0] for w in tail).casefold() == alias.casefold() else ""


def _stated_aliases(body: str) -> dict[str, str]:
    """Aliases the evidence itself defines, e.g. ``Full Name (FN)``."""
    aliases: dict[str, str] = {}
    for m in re.finditer(r"((?:[A-Za-z][\w'-]*\s+){0,7}[A-Za-z][\w'-]*)\s*\(([A-Za-z]{2,10})\)", body):
        name = _initials_alias(m[1].split(), m[2])
        if name:
            aliases.setdefault(m[2].casefold(), name)
            if aliases[m[2].casefold()] != name:
                aliases[m[2].casefold()] = ""  # one alias, two names: ambiguous
    return aliases


def _credential_identity(named: str, body: str) -> str:
    """Resolve the question's credential to a full name, or '' when unsupported.

    The name must be stated exactly; an acronym counts only when the same
    evidence defines it. Alternatives and conflicting aliases do not resolve.
    """
    m = re.fullmatch(r"(.+?)(?:\s*\(([a-z]{2,10})\))?", named.casefold())
    if not m or re.search(r"\b(?:or|and|nor)\b|[,/]", named):
        return ""
    name, alias = m[1].strip(), m[2]
    aliases = _stated_aliases(body)
    if alias:
        defined = aliases.get(alias)
        return name if defined in (None, name) and _initials_alias(name.split(), alias) == name else ""
    if " " not in name and name in aliases:
        return aliases[name]
    return name


_VOTER_CARD = re.compile(r"voter(?:['’]?s)? cards?")
_PVC = re.compile(r"pvcs?|permanent voter(?:['’]?s)? cards?(?: \(pvc\))?")


def _sentences(body: str):
    # Keep decimal times, ordinals and comma-separated calendar dates intact.
    return [s.strip() for s in re.split(r"(?<!\bMr)(?<!\bDr)(?<!\bProf)[.!?](?:\s+|$)|[;\n]|,?\s+while\s+", body, flags=re.I) if s.strip()]


def _scope(a: QueryAnalysis, e: QAEvidence, sentence: str, req: FactRequest) -> bool:
    # Reviewed document metadata can complete an omitted scope but must never
    # contradict an explicit local scope. For ordinary prose scope stays local.
    from app.services.query_analysis import NIGERIAN_STATES
    for state in a.states:
        if not has(re.escape(state), sentence):
            if (e.jurisdiction or "").casefold() != state or any(has(re.escape(s), sentence) for s in NIGERIAN_STATES if s != state):
                return False
    for kind in a.election_types:
        if not has(SCOPED_TYPES[kind], sentence) and e.election_type != kind:
            return False
    ward = re.search(r"\bin ([A-Z][\w'-]+(?: [A-Z][\w'-]+)* Ward)\b", a.analysis_text)
    if ward and not has(re.escape(ward[1]), sentence):
        return False
    if a.target_years and not a.requires_history and a.clock.mode == "current":
        # A publication year cannot rescue a conflicting election cycle.
        years = set(re.findall(r"\b(?:19|20)\d{2}\b", sentence))
        if years and not set(map(str, a.target_years)) <= years:
            if req.predicate != "registration.close":
                return False
        if not years and req.predicate in ("election.date","winner","votes","candidate","legal.filing"):
            return False
    return True


def _schedule(sentence: str, req: FactRequest, history: bool):
    if req.subject == "correction" and not has(r"correction|corrected|revised|rescheduled", sentence):
        return []
    if not has(ELECTION, sentence) or has(r"registration|deadline|publication|briefing|rally|meeting|training|campaign|exercise|discussed", sentence):
        return []
    if not history and has(r"earlier|previously|originally|original|formerly", sentence) and not has("rescheduled", sentence):
        return []
    # Require a scheduling verb with the date as its complement (either order),
    # or a calendar row with an explicit subject and a date after a dash.
    patterns = [
        rf"{ELECTION}\s+(?:(?:is|was|are|were|will|now|be|has|been|earlier)\s+)*(?:scheduled for|held on|hold on|take[s]? place on|took place on|fixed for|rescheduled (?:to|for))\s+{WEEKDAY}({DATE_VALUE})",
        rf"(?:scheduled|sets?|fixed)\s+(?:the\s+)?[\w /-]{{0,105}}{ELECTION}\s+for\s+{WEEKDAY}({DATE_VALUE})",
        rf"(?:scheduled|fixed|set)\s+{WEEKDAY}({DATE_VALUE}),?\s+(?:as the (?:new )?date )?for the\s+[\w /-]{{1,90}}{ELECTION}",
        rf"{ELECTION}(?:\s+(?:nationwide|participating states)[\w &()/]{{0,60}})?\s*[—–]\s*({DATE_VALUE})",
        rf"{ELECTION},\s*earlier fixed for {WEEKDAY}{DATE_VALUE},\s*has been rescheduled (?:to|for) {WEEKDAY}({DATE_VALUE})",
    ]
    return [("", date_value(m[1])) for p in patterns for m in re.finditer(p, sentence, re.I) if date_value(m[1])]


# Table-flattened schedule rows: "<n> <title …> <date> <status>". Only these
# statuses end a row; only the first two describe a date still in force.
_ROW_END = re.compile(
    rf"({DATE_VALUE})\s+(upcoming|scheduled|concluded|completed|held|cancell?ed|postponed|suspended|"
    r"ongoing|rescheduled|deferred|tbd)\b(?:\s+actions?\b)?", re.I)
_ROW_SERIAL = re.compile(r"(?<!\S)\d{1,3}(?=\s+[A-Z])")
# Document-level change markers. Any of them anywhere in the title or in the
# text outside the row statuses withholds every row binding.
_TIMETABLE_CHANGED = re.compile(
    r"\b(?:proposed|tentative|provisional|archived|unofficial|unconfirmed|alleged|fake|rumou?rs?|"
    r"supersed\w*|revis\w*|amend\w*|replac\w*|updated?|corrigendum|correction|"
    r"postpon\w*|reschedul\w*|cancel\w*|suspend\w*|defer\w*|shift\w*|moved)\b", re.I)
# Row statuses that say nothing about a change to the document. Any other
# status (postponed, cancelled, rescheduled …) counts as a change marker.
_NEUTRAL_ROW_STATUS = re.compile(
    rf"({DATE_VALUE})(\s+(?:upcoming|scheduled|concluded|completed|held|ongoing|tbd)\b(?:\s+actions?\b)?)", re.I)


def document_change_marker(text: str) -> re.Match | None:
    """First draft/superseded/changed/uncertain marker in ``text``, if any.

    Shared by the row parser (title + excerpt) and by retrieval, which uses it to
    keep a far-away notice in the excerpt so the gate can see it. Neutral row
    statuses are blanked in place, so match offsets refer to ``text``.
    """
    masked = _NEUTRAL_ROW_STATUS.sub(lambda m: m[1] + " " * len(m[2]), text)
    found = [m for rx in (_RULE_NOT_IN_FORCE, _TIMETABLE_CHANGED, UNCERTAIN) if (m := rx.search(masked))]
    return min(found, key=lambda m: m.start()) if found else None


# A context noun that closes a capitalised proper name ("African Action Congress",
# "Nigerian Bar Association") names an organisation; it says nothing about the
# document. The same noun in running text ("the students union election", "party
# convention delegates") still places a rule out of scope and stays a marker.
_CONTEXT_NOUN_WORDS = (r"\b(?:students?|pupils?|schools?|campus|universit(?:y|ies)|club|union|association|"
                       r"society|council|congress|convention|primar(?:y|ies)|shareholders?|members?)\b")
_CAPITALISED_CONTEXT_NOUN = re.compile(
    r"\b(?:Students?|Pupils?|Schools?|Campus|Universit(?:y|ies)|Club|Union|Association|"
    r"Society|Council|Congress|Convention|Primar(?:y|ies)|Shareholders?|Members?)\b")
_NAME_BEFORE = re.compile(r"\b[A-Z][\w'&-]*\s+$")
# Wording that limits where a document's rules apply. Such a notice must reach the
# gate wherever it sits, even when the body it limits is named as above.
_SCOPE_LIMIT = re.compile(
    r"\b(?:(?:apply|applies|applicable|valid)\s+only\b|only\s+(?:apply|applies|for|to)\b|"
    r"(?:does|do|shall|will)\s+not\s+apply\b|not\s+applicable\b|for\s+(?:[\w,'&-]+\s+){1,8}?only\b)", re.I)


def _notice_text(text: str) -> str:
    masked = _NEUTRAL_ROW_STATUS.sub(lambda m: m[1] + " " * len(m[2]), text)
    return _CAPITALISED_CONTEXT_NOUN.sub(
        lambda m: " " * len(m[0]) if _NAME_BEFORE.search(masked, max(0, m.start() - 40), m.start()) else m[0],
        masked)


def document_change_notices(text: str) -> tuple[re.Match | None, re.Match | None]:
    """``(first change or scope notice, first uncertainty cue)`` in one pass.

    A change or scope notice announces a change to, or a limit on, the document
    itself: draft, superseded, postponed, revised, withdrawn, "applies only to ...",
    a rule of a union or convention. Unlike :func:`document_change_marker`, a
    context noun that only closes an organisation's capitalised name ("African
    Action Congress") is not a notice. Offsets refer to ``text``."""
    masked = _notice_text(text)
    found = [m for rx in (_SCOPE_LIMIT, _RULE_NOT_IN_FORCE, _TIMETABLE_CHANGED) if (m := rx.search(masked))]
    return (min(found, key=lambda m: m.start()) if found else None), UNCERTAIN.search(masked)


def document_change_notice(text: str, *, uncertain: bool = False) -> re.Match | None:
    """The first change or scope notice; with ``uncertain`` the first of either."""
    notice, cue = document_change_notices(text)
    if not uncertain or cue is None:
        return notice
    return cue if notice is None or cue.start() < notice.start() else notice



# Kinds of notice. One kind shown (in the title or the excerpt) never stands in for
# another: an "UPDATED TIMETABLE" title says nothing about a body "postponed
# indefinitely", and a "MOCK ..." headline already covers a repeated "mock". Together
# the kinds cover every word of _SCOPE_LIMIT, _RULE_NOT_IN_FORCE and _TIMETABLE_CHANGED.
_NOTICE_KINDS = (
    ("scope", re.compile(_SCOPE_LIMIT.pattern + "|" + _CONTEXT_NOUN_WORDS, re.I)),
    ("not_in_force", re.compile(
        r"\b(?:expired?|expires|lapsed|repealed|revoked|rescinded|withdrawn|suspend\w*|obsolete|"
        r"no longer|supersed\w*|replac\w*|postpon\w*|reschedul\w*|cancel\w*|defer\w*|shift\w*|moved)\b",
        re.I)),
    ("not_real", re.compile(
        r"\b(?:drafts?|consultation|fictional|fictitious|hypothetical|imaginary|illustrative|example|"
        r"sample|scenario|simulation|simulated|mock|proposed|tentative|provisional|unofficial|"
        r"unconfirmed|alleged|fake|rumou?rs?)\b", re.I)),
    ("edition", re.compile(r"\b(?:revis\w*|amend\w*|updated?|corrigendum|correction|archived)\b", re.I)),
)


def document_notices_by_kind(text: str) -> dict[str, re.Match]:
    """The first change or scope notice of each kind in ``text`` (offsets refer to
    ``text``), with organisation names masked as in :func:`document_change_notices`."""
    masked = _notice_text(text)
    return {kind: m for kind, rx in _NOTICE_KINDS if (m := rx.search(masked))}


# Distinct contests: a row naming two of them is not about one election.
_ROW_CONTESTS = ("presidential", "governorship", "senatorial", "local_government", "bye_election")
# Contests INEC prints in one row because they are held on one day, with the contest
# each is paired with ("Governorship / State House Of Assembly Election").
_ROW_PARTNER = {"national_assembly": "presidential", "state_house_of_assembly": "governorship"}
_PAST_ASK = re.compile(r"\b(?:was|were|did|held|took place)\b", re.I)


def _schedule_rows(sentence: str, req: FactRequest, a: QueryAnalysis, e: QAEvidence, history: bool):
    """Bind a date to an election only inside one numbered calendar row.

    The row must hold exactly one serial number and one date, name the asked
    contest and no other contest, and carry an in-force status.
    """
    kinds = set(a.election_types)
    if history or req.subject or len(kinds) != 1 or not kinds <= {*_ROW_CONTESTS, *_ROW_PARTNER}:
        return []
    (kind,) = kinds
    # Anything that marks the document as draft, superseded or changed, including
    # a postponed/cancelled row for any contest, withholds the whole table.
    if document_change_marker(f"{e.title or ''}. {e.excerpt}"):
        return []
    pairs, previous = [], 0
    for m in _ROW_END.finditer(sentence):
        row, previous = sentence[previous:m.end()], m.end()
        serials = _ROW_SERIAL.findall(row[: len(row) - len(m[0])])
        if len(serials) != 1 or len(CALENDAR_DATE.findall(row)) != 1:
            continue
        row = row[row.find(serials[0], 0):] if serials else row
        # A finished bye-election row answers only a question about the past.
        finished = kind == "bye_election" and _PAST_ASK.search(a.analysis_text)
        if m[2].casefold() not in (("concluded", "completed", "held") if finished else ("upcoming", "scheduled")):
            continue
        if has(r"postponed|cancell?ed|suspended|deferred|rescheduled|concluded|mock|rehearsal|training|exercise", row[: -len(m[0])]):
            continue
        others = [k for k in _ROW_CONTESTS if k not in (kind, _ROW_PARTNER.get(kind))]
        if not has(SCOPED_TYPES[kind], row) or any(has(SCOPED_TYPES[k], row) for k in others):
            continue
        if not _scope(a, e, row, req) or not date_value(m[1]):
            continue
        if not req.supplied and _long_ago(date_value(m[1]), a, row):
            continue
        pairs.append(("", date_value(m[1])))
    return pairs


def _registration(sentence: str, req: FactRequest, a: QueryAnalysis, body: str):
    channel = r"online |in[- ]person " if not req.subject else re.escape(req.subject) + " "
    explicit = re.search(rf"\b(?:{channel})(?:voter )?registration\b", sentence, re.I)
    # An unqualified reference can follow a single explicitly scoped event.
    context = body[:body.find(sentence)] if sentence in body else ""
    previous = _sentences(context)
    reference = previous[-1] if previous else ""
    if not explicit and (not has("registration", reference) or (req.subject and not has(re.escape(req.subject), reference))
                         or has(r"in[- ]person|offline|physical", sentence)):
        if req.subject:
            return []
    if a.target_years and not all(str(y) in sentence or str(y) in reference for y in a.target_years):
        return []
    m = re.search(rf"\bregistration(?:\s+(?:for|ahead of)\s+(?:the )?[\w -]{{1,80}}?election)?\s+(?:(?:has|was|is|will)\s+)?(?:closed?|closes|ends?|ended)\s+(?:on\s+)?({DATE_VALUE})", sentence, re.I)
    return [("", date_value(m[1]))] if m and date_value(m[1]) else []


def _people(sentence: str, req: FactRequest):
    if req.predicate == "votes":
        pattern = rf"\b({NAME})\s+(?i:polled|received|scored|won)\s+({N})\s+(?i:votes)\b"
        return [(m[1], m[2].replace(",", "")) for m in re.finditer(pattern, sentence)
                if req.subject == "winner" or m[1].casefold() == req.subject.casefold()]
    if req.predicate == "winner":
        pattern = rf"\b({NAME})\s+(?i:won (?:the |a )?[\w -]{{0,70}}(?:election|poll)|was (?:declared |returned )?(?:the )?winner)"
    elif req.predicate == "candidate":
        pattern = rf"\b({NAME})\s+(?i:is|was) (?:the |an? )?(?:[A-Z]{{2,6}} )?(?i:candidate)\b"
    else:
        pattern = rf"\b({NAME})\s+(?i:is|was) (?:the )?(?:current )?{re.escape(req.subject)}\b"
    return [("", m[1]) for m in re.finditer(pattern, sentence)]


def _other(sentence: str, req: FactRequest):
    if req.predicate.startswith("polls."):
        if not has(r"polling|polls?|voting|accreditation", sentence):
            return []
        action = r"close|closes|conclude|concludes|end" if req.predicate == "polls.close" else r"open|opens|commence|begins?|proceed"
        matches = re.findall(rf"\b(?:{action})\s+(?:(?:nationwide|simultaneously|concurrently|for accreditation and voting)\s+)*(?:at|from)\s+({TIME_VALUE})", sentence, re.I)
        return [("", t.lower().replace(" ", "").replace(".", ":")) for t in matches]
    if req.predicate == "legal.filing":
        pattern = r"\b(?:the law|statute|act) requires candidates to file (?:an? |the )?([\w -]+?)(?: before| at| for|$)"
    elif req.predicate == "voter.credential":
        # The rule must bind a credential to voters for voting or accreditation;
        # words inside the credential's own name (e.g. "Poll") do not count.
        action = r"vote|voting|accredit\w*|polling|polls?|ballots?"
        # A rule limited to a period (future start, past end) is not a current rule.
        if has(r"effective|with effect|takes? effect|starting|from next|next year|until|till|"
               r"valid (?:through|to)|(?:from|after|before|since|by|in) (?:19|20)\d{2}", sentence):
            return []
        return [("", " ".join(m[1].split()).casefold()) for rule in _CREDENTIAL_RULES
                for m in rule.finditer(sentence)
                if not re.search(r"\b(?:or|nor)\b|/", m[1])
                and has(action, sentence[:m.start(1)] + " " + sentence[m.end(1):])]
    elif req.predicate == "voter.location":
        pattern = r"\b(?:can|may) only vote at (the polling unit where [\w ]+)"
    elif req.predicate == "total":
        pattern = rf"\b{re.escape(req.subject)}\s+(?:stood at |totalled )?({N})\b"
        if req.subject == "registered voters":  # "INEC registered 90,000,000 voters"
            pattern = rf"(?:{pattern}|\bregistered\s+({N})\s+(?:voters|people|nigerians)\b)"
    else:
        return []
    return [("", next(filter(None, m.groups())).strip().casefold()) for m in re.finditer(pattern, sentence, re.I)]


# "When did it take place?" does; "What date did INEC pick?" does not.
_ASKS_ABOUT_THE_PAST = re.compile(
    r"\b(?:was|were|took place|last|previous|past|ago)\b|\bdid\b.*\b(?:hold|take place|happen|occur|vote)\b", re.I)


def _long_ago(value: str, a: QueryAnalysis, sentence: str) -> bool:
    """Whether this is an earlier election than the one that "when is the election?" asks about.

    For a year after an election, "it was held on ..." is still the answer. A date from an
    earlier round never is, unless the question names a year or speaks of the past. Nor is one
    state's election that is over, when no state was named.
    """
    from app.services.query_analysis import NIGERIAN_STATES
    if a.requires_history or a.clock.mode != "current" or a.target_years or a.upper_bound_year or _ASKS_ABOUT_THE_PAST.search(a.analysis_text):
        return False
    try:
        day, today = date.fromisoformat(value), a.clock.valid_at.date()
    except ValueError:
        return False
    # INEC writes "Nationwide (36 States & FCT)" beside the presidential election.
    named = re.sub(r"\bnationwide\b(?: \([^)]*\))?", " ", sentence, flags=re.I)
    one_state = not a.states and any(has(re.escape(state), named) for state in NIGERIAN_STATES)
    return day < today - timedelta(days=0 if one_state else 366)


def assess_facts(a: QueryAnalysis, e: QAEvidence) -> tuple[list[Binding], list[str]]:
    if not a.fact_requests:
        return [], []
    bindings: list[Binding] = []
    reasons: list[str] = []
    body = e.excerpt
    for req in a.fact_requests:
        found = []
        if req.predicate == "voter.credential" and document_change_notice(f"{e.title or ''}. {body}"):
            # A draft, lapsed, invented or other-body rule never binds a voter.
            reasons.extend(("rule_not_in_force", "fact_relationship_missing"))
            continue
        for sentence in _sentences(body):
            if UNCERTAIN.search(sentence) or not _scope(a, e, sentence, req):
                continue
            if req.predicate == "election.date":
                history = a.requires_history or a.clock.mode == "previous"
                pairs = _schedule(sentence, req, history)
                if pairs and not req.supplied:
                    pairs = [pair for pair in pairs if not _long_ago(pair[1], a, sentence)]
                elif not pairs:  # the other rows of a calendar say nothing about this one
                    pairs = _schedule_rows(sentence, req, a, e, history)
            elif req.predicate == "registration.close":
                pairs = _registration(sentence, req, a, body)
            elif req.predicate in ("candidate", "votes", "winner", "officeholder"):
                pairs = _people(sentence, req)
            else:
                pairs = _other(sentence, req)
            found.extend(Binding(req.predicate, subject, value, sentence) for subject, value in pairs)
        if not found:
            reasons.append("fact_relationship_missing")
            if req.answer_type == "date" and CALENDAR_DATE.search(body):
                reasons.append("unrelated_date")
            if req.answer_type == "count":
                reasons.append("unsupported_numeric_claim")
            if req.subject and req.answer_type in ("count","person"):
                reasons.append("entity_value_mismatch")
        values = {b.value.casefold() for b in found}
        supplied = req.supplied.casefold()
        if req.predicate == "voter.credential" and supplied:
            supplied = _credential_identity(req.supplied, body)
            # "Voter card" is what everybody calls the PVC. A temporary card is another one.
            if _VOTER_CARD.fullmatch(supplied):
                supplied = next((value for value in sorted(values) if _PVC.fullmatch(value)), supplied)
        if req.supplied and values and (not supplied or supplied not in values):
            reasons.append("wrong_fact_value")
        if len(values) > 1 and not a.requires_history:
            reasons.append("ambiguous_fact_binding")
        bindings.extend(found)
    if any(r.subject == "winner" for r in a.fact_requests):
        winners = {b.value.casefold() for b in bindings if b.predicate == "winner"}
        subjects = {b.subject.casefold() for b in bindings if b.predicate == "votes"}
        if not winners or subjects != winners:
            reasons.append("entity_value_mismatch")
    return bindings, list(dict.fromkeys(reasons))
