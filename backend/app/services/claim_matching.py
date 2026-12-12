"""Match a new claim against previously *published* fact-checks (Track 1B).

Privacy boundary: the only corpus is the public payload of published, public
report versions (the same text anyone can read at ``GET /reports/{id}``).
Private submissions, unpublished claims and draft assessments are never read,
so no uploader can learn about another person's private submission.

Equivalence is decided in two steps:

1. A lexical similarity that tolerates typos, word order, abbreviations and a
   small Nigerian Pidgin vocabulary (character trigrams plus content words).
2. Hard guards that *veto* a match whenever the two claims differ on meaning
   that the similarity cannot see: negation polarity, numbers and dates,
   Nigerian states, election type, and modality (has happened vs may happen).
   "The election was postponed" never matches "the election was not postponed".

A match is a pointer for a human, never a verdict: the earlier report may be
outdated, corrected or about a different event. ``reuse`` is always
``reviewer_must_confirm``.

Limitation (stated in the API notice): matching is lexical. A small offline
glossary (:mod:`app.services.claim_lexicon`) maps common Hausa, Yoruba, Igbo and
Pidgin election terms to English concept words, so short claims built from that
vocabulary can match; anything else in those languages still needs translation by
the live provider, and without it is reported as not matched.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.db.models import Report, ReportVersion
from app.modules.ai.negation import negation_markers
from app.services.claim_lexicon import HOOKED, QUESTION_WORDS as _LEXICON_QUESTIONS, STOP as _LEXICON_STOP
from app.services.claim_lexicon import extra_negations, localise, mark_yoruba_pronoun, tentative as _lexicon_tentative

MATCH_VERSION = "match-v2"
MATCH_THRESHOLD = 0.42
CORPUS_LIMIT = 2000
STALE_AFTER_DAYS = 30
NOTICE = (
    "A match points to an earlier published fact-check. It is not a verdict on this claim: "
    "a reviewer must confirm the earlier report still applies (same event, date, place and current evidence). "
    "Matching is lexical. A small offline glossary covers common Hausa, Yoruba, Igbo and Pidgin election terms; "
    "other text in those languages is only matched after translation."
)

# Abbreviations, common misspellings and Pidgin forms -> canonical tokens.
_CANON = {
    "inec": "commission", "electoral": "commission", "commission": "commission",
    "pvc": "votercard", "pvcs": "votercard", "voters": "voter", "votes": "vote", "voting": "vote", "voted": "vote",
    "pu": "pollingunit", "pus": "pollingunit", "lga": "lga", "lgas": "lga",
    "elections": "election", "election": "election", "elction": "election", "eletion": "election", "electon": "election",
    "postponed": "postpone", "postpone": "postpone", "postponement": "postpone", "postpned": "postpone",
    "postponned": "postpone", "shifted": "postpone", "shift": "postpone", "moved": "postpone", "rescheduled": "postpone",
    "cancelled": "cancel", "canceled": "cancel", "cancel": "cancel", "cancellation": "cancel",
    "dem": "they", "una": "you", "wetin": "what", "pikin": "child", "sabi": "know",
    "results": "result", "rigged": "rig", "rigging": "rig",
    "bvas": "bvas", "ballots": "ballot", "posponed": "postpone", "relocated": "postpone",
    "guber": "governorship", "elex": "election", "pty": "party", "pus": "pollingunit",
    "arived": "arrived", "materails": "materials", "withdrwn": "withdrawn",
}
_STOP = frozenset(
    "a an the of to in on at for and or is are was were be been has have had it its this that these those "
    "by with from as dey don go na di de say said says don't do does did will would shall should can could fit wey sef "
    "may might must just also than then there their they them we our you your i my me he she his her".split()
)
_WORD = re.compile(r"[a-z0-9]+")
_NUMBER = re.compile(r"(?<!\d)\d+(?:\.\d+)?(?!\d)")
_MONTHS = ("january", "february", "march", "april", "june", "july", "august",
           "september", "october", "november", "december")
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_STATES = (
    "abia", "adamawa", "akwa ibom", "anambra", "bauchi", "bayelsa", "benue", "borno", "cross river", "delta",
    "ebonyi", "edo", "ekiti", "enugu", "gombe", "imo", "jigawa", "kaduna", "kano", "katsina", "kebbi", "kogi",
    "kwara", "lagos", "nasarawa", "niger", "ogun", "ondo", "osun", "oyo", "plateau", "rivers", "sokoto",
    "taraba", "yobe", "zamfara", "fct", "abuja",
)
_ELECTION_TYPES = {
    "presidential": "presidential", "president": "presidential",
    "governorship": "governorship", "governor": "governorship", "gubernatorial": "governorship",
    "senate": "senatorial", "senatorial": "senatorial", "senator": "senatorial",
    "house of representatives": "house_of_reps", "reps": "house_of_reps",
    "house of assembly": "state_assembly", "state assembly": "state_assembly",
    "local government": "local_government", "council": "local_government", "chairmanship": "local_government",
    "guber": "governorship", "gov": "governorship",
    "bye-election": "bye_election", "bye election": "bye_election", "by-election": "bye_election", "rerun": "rerun",
}
_MAY_DATE = re.compile(r"\b(?:\d{1,2}(?:st|nd|rd|th)?\s+may|may\s+\d{1,2})\b")
_TENTATIVE = re.compile(r"\b(?:may|might|could|possibly|plans?\s+to|planning\s+to|considering|likely|"
                        r"rumou?red|expected\s+to|fit\s+(?:shift|postpone)|wan\s+(?:shift|postpone))\b", re.I)
_CONDITIONAL = re.compile(r"\b(?:if|unless|in\s+case)\b", re.I)


_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "hundred": 100, "thousand": 1000,
}
_MONTH_ABBR = {"jan": "january", "feb": "february", "apr": "april", "jun": "june", "jul": "july",
               "aug": "august", "sep": "september", "sept": "september", "oct": "october",
               "nov": "november", "dec": "december"}
_UNIT_ABBR = {"hrs": "hours", "hr": "hour", "mins": "minutes", "ur": "your", "pple": "people",
              "natl": "national", "sth": "south", "nth": "north"}
MAX_PROFILE_CHARS = 2000   # claims are sentences; longer text is cut before matching
_MAX_DIGITS = 18           # longer digit runs are compared as opaque strings
_MONEY = re.compile(r"(?<![a-z0-9])(?:n|ngn|#)?\s?(\d[\d,]*)(\.\d+)?\s?(k|m|million|thousand)?(?![a-z0-9])")
_ORDINAL = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b")


def _money(match: re.Match) -> str:
    digits = match.group(1).replace(",", "") or "0"
    frac = (match.group(2) or "")[1:]
    if len(digits) + len(frac) > _MAX_DIGITS:
        return f" {digits}{'.' + frac if frac else ''} "  # opaque, never int()-parsed
    factor = {"k": 1000, "thousand": 1000, "m": 1_000_000, "million": 1_000_000}.get(match.group(3) or "", 1)
    value = Decimal(f"{digits}.{frac}" if frac else digits) * factor
    text = format(value.normalize(), "f")
    return f" {text} "  # "2.5" stays distinct from "2"


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").translate(HOOKED).casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _ORDINAL.sub(r"\1", text)
    words = []
    for word in re.split(r"(\s+)", text):
        bare = word.strip(".,;:!?")
        if bare in _NUMBER_WORDS:
            word = word.replace(bare, str(_NUMBER_WORDS[bare]))
        elif bare in _MONTH_ABBR:
            word = word.replace(bare, _MONTH_ABBR[bare])
        elif word.strip(",;:!?") in _UNIT_ABBR:
            word = _UNIT_ABBR[word.strip(",;:!?")]
        words.append(word)
    text = _MONEY.sub(_money, "".join(words))
    return re.sub(r"\s+", " ", text).strip()


def _tokens(folded: str, glossary_stop: bool = False) -> list[str]:
    out = []
    for word in _WORD.findall(folded):
        word = _CANON.get(word, word)
        if word in _STOP or (glossary_stop and word in _LEXICON_STOP) or len(word) < 2:
            continue
        out.append(word)
    return out


def _trigrams(tokens: list[str]) -> set[str]:
    grams: set[str] = set()
    for token in tokens:
        padded = f" {token} "
        grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return grams


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _edit_distance(a: str, b: str, cap: int = 2) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def _phrases(folded: str, table, fuzzy: bool = False) -> frozenset[str]:
    found = set()
    words = _WORD.findall(folded)
    for phrase in table:
        value = table[phrase] if isinstance(table, dict) else phrase
        if re.search(rf"\b{re.escape(phrase)}\b", folded):
            found.add(value)
        elif fuzzy and " " not in phrase and len(phrase) >= 7 and any(
                len(w) >= 6 and _edit_distance(w, phrase) <= 2 for w in words):
            found.add(value)
    return frozenset(found)


# Pairs where one side reverses the other's meaning without a negation word.
_ANTONYMS = (
    ("late", "on time"), ("closed", "opened"), ("failed", "worked"), ("won", "lost"), ("valid", "invalid"),
    ("present", "absent"), ("increased", "decreased"), ("real", "fake"), ("allowed", "banned"),
    ("cancelled", "confirmed"), ("arrived", "not arrived"), ("used", "bypassed"), ("approved", "rejected"),
    ("released", "withheld"), ("paid", "refused"), ("disqualified", "cleared"), ("accepted", "rejected"),
    ("legal", "illegal"), ("true", "false"), ("started", "stopped"), ("extended", "shortened"),
)
# Words that may start a sentence without being a name (sentence-initial
# capitals are otherwise treated as possible names, parties or speakers).
_COMMON_STARTERS = frozenset(
    "breaking urgent news update alert election elections voting voters voter polls poll results result "
    "people everybody everyone nobody somebody all some many most no yes please share forward pass "
    "today tomorrow yesterday now tonight this that these those there here they we you he she it i "
    "if when while after before because so but and or also again only even still just officials "
    "official agents agent thugs police soldiers party parties candidate candidates governor president "
    "polling ballot ballots materials collation counting vote votes rumour rumours report reports "
    "dem e una na make abeg oga my our your their his her its how what why where who whom whose which".split())
# Pidgin "no work" means "failed": a predicate, not a negation of the claim.
_PIDGIN_PREDICATES = ((re.compile(r"\bno\s+(?:dey\s+)?work\b"), "failed"),)
_SENTENCE_START = re.compile(r"(?:^|[.!?:;]\s+)(\w+)")
_ENTITY_IGNORE = frozenset({"inec", "commission", "electoral", "state", "lga", "pu", "pus", "the", "a", "an",
                            "bvas", "pvc", "sms", "breaking", "urgent", "national", "stadium"})


_KNOWN_VOCAB = frozenset(
    set(_CANON) | set(_CANON.values()) | {w for k in _ELECTION_TYPES for w in k.split()}
    | set(_MONTHS) | set(_DAYS) | {"may"} | set(_NUMBER_WORDS) | {w for pair in _ANTONYMS for p in pair for w in p.split()}
)


def _polarity_terms(folded: str) -> frozenset[str]:
    found = set()
    for left, right in _ANTONYMS:
        has_left = re.search(rf"\b{re.escape(left)}\b", folded) is not None
        has_right = re.search(rf"\b{re.escape(right)}\b", folded) is not None
        if has_left and not has_right:
            found.add(f"{left}|{right}:L")
        elif has_right and not has_left:
            found.add(f"{left}|{right}:R")
    return frozenset(found)


def _entity_words(text: str, not_names: frozenset[str] = frozenset(),
                  starters: frozenset[str] = frozenset()) -> frozenset[str]:
    """Capitalised words that are not sentence-initial: names, places, parties, speakers."""
    letters = [ch for ch in text if ch.isalpha()]
    all_caps = bool(letters) and sum(ch.isupper() for ch in letters) / len(letters) > 0.6
    starts = {m.start(1) for m in _SENTENCE_START.finditer(text)}
    found = set()
    for match in re.finditer(r"[^\W\d_][\w'’-]*", text):
        word = match.group(0)
        if not word[0].isupper() or any(ch.isdigit() for ch in word):
            continue
        if match.start() in starts or all_caps:
            # Sentence-initial or ALL-CAPS: still a possible name unless it is
            # common vocabulary (a missed match is safer than a wrong one).
            bare = _fold(word)
            if bare in _COMMON_STARTERS or bare in _KNOWN_VOCAB or bare in _STOP or bare in not_names \
                    or bare in starters:
                continue
        for part in re.split(r"[-'’]", _fold(word)):
            part = _CANON.get(part, part)
            if part and part not in _ENTITY_IGNORE and part not in _STOP and part not in not_names:
                found.add(part)
    return frozenset(found)


@dataclass(frozen=True)
class _Profile:
    tokens: tuple[str, ...]
    grams: frozenset[str]
    negated: bool
    numbers: frozenset[str]
    dates: frozenset[str]
    states: frozenset[str]
    election_types: frozenset[str]
    tentative: bool
    conditional: bool
    negations: int = 0
    polarity: frozenset[str] = frozenset()
    entities: frozenset[str] = frozenset()
    words: frozenset[str] = frozenset()


_ALL_LANGUAGES = frozenset({"en", "pcm", "ha", "yo", "ig"})


def profile(text: str, language: str | None = None) -> _Profile:
    """Profile a claim. ``language`` is accepted for API stability; negation
    cues of every supported language are counted on both sides so that the
    comparison is symmetric whatever language label each side carries."""
    return _profile_cached((text or "")[:MAX_PROFILE_CHARS])


@lru_cache(maxsize=8192)
def _profile_cached(text: str) -> _Profile:
    unlocalised = _fold(mark_yoruba_pronoun(text))
    local = localise(unlocalised)
    folded, languages = local.text, local.languages
    # Only words inside a matched glossary phrase of a detected language are "not a name"; the
    # glossary's question words are exempt only at the start of a sentence of a question. Its pronoun and
    # filler list is never exempt (many of those words are also names: Ita, Kai, Temi, Abi).
    not_names = local.vocabulary
    starters = _LEXICON_QUESTIONS if languages and text.rstrip().endswith("?") else frozenset()
    # Count negation before diacritics are folded away (Yoruba "kò",
    # Igbo "-ghị"), after the same Pidgin predicate rewrite.
    raw = unicodedata.normalize("NFC", text.casefold())
    for pattern, replacement in _PIDGIN_PREDICATES:
        folded = pattern.sub(replacement, folded)
        raw = pattern.sub(replacement, raw)
    tokens = _tokens(folded, glossary_stop=bool(languages))
    markers = negation_markers(raw, _ALL_LANGUAGES)
    negations = sum(markers.values()) + extra_negations(
        text, languages, sum(n for cue, n in markers.items() if cue.startswith("ig:")))
    return _Profile(
        tokens=tuple(tokens), grams=frozenset(_trigrams(tokens)),
        negated=negations % 2 == 1, negations=negations,
        polarity=_polarity_terms(folded), entities=_entity_words(text, not_names, starters),
        # A name is present if it appears before or after glossary rewriting.
        words=frozenset(_CANON.get(w, w) for w in _WORD.findall(folded) + _WORD.findall(unlocalised)),
        numbers=frozenset(n.replace(",", "") for n in _NUMBER.findall(folded)),
        dates=_phrases(folded, _MONTHS + _DAYS) | (
            frozenset({"may"}) if _MAY_DATE.search(folded) else frozenset()),
        states=_phrases(folded, _STATES),
        election_types=_phrases(folded, _ELECTION_TYPES, fuzzy=True),
        tentative=bool(_TENTATIVE.search(folded)) or _lexicon_tentative(unlocalised, languages),
        conditional=bool(_CONDITIONAL.search(folded)),
    )


def similarity(a: _Profile, b: _Profile) -> float:
    words = _jaccard(set(a.tokens), set(b.tokens))
    chars = _jaccard(set(a.grams), set(b.grams))
    return round(0.4 * words + 0.6 * chars, 4)


def _inflection_of(word: str, others: tuple[str, ...]) -> bool:
    """'holds'/'hold', 'postponed'/'postpones': same word, different ending."""
    for other in others:
        if abs(len(word) - len(other)) > 3:
            continue
        shorter = min(len(word), len(other))
        prefix = 0
        while prefix < shorter and word[prefix] == other[prefix]:
            prefix += 1
        # "hold"/"holds" (one is a prefix), "postponed"/"postpones" (differ in the last 2)
        if (prefix == shorter and shorter >= 3) or (prefix >= 4 and prefix >= shorter - 2):
            return True
    return False


def guard_differences(a: _Profile, b: _Profile) -> list[str]:
    """Meaning differences that veto equivalence, whatever the similarity."""
    diffs = []
    # Any difference in the number of negation cues vetoes (conservative: a
    # missed match is safer than reusing a fact-check with the opposite meaning).
    if a.negations != b.negations or a.polarity != b.polarity:
        diffs.append("negation")
    # A name, place, party or speaker present in one claim must appear in the other.
    missing = {e for e in a.entities if e not in b.words} | {e for e in b.entities if e not in a.words}
    if missing:
        diffs.append("named_entity")
    if a.numbers != b.numbers:
        diffs.append("number_or_date")
    if a.dates != b.dates and (a.dates or b.dates):
        diffs.append("date")
    if a.states != b.states and (a.states or b.states):
        diffs.append("place")
    if a.election_types != b.election_types and (a.election_types or b.election_types):
        diffs.append("election_type")
    if a.tentative != b.tentative or a.conditional != b.conditional:
        diffs.append("modality")
    # One or two words swapped for other unknown words in an otherwise identical
    # claim ("APC won…" / "PDP won…", "approved" / "rejected"): treat as a
    # different claim. Known shared vocabulary (canonical synonyms) is exempt.
    only_a = {t for t in set(a.tokens) - set(b.tokens) if not _inflection_of(t, b.tokens)}
    only_b = {t for t in set(b.tokens) - set(a.tokens) if not _inflection_of(t, a.tokens)}
    if 1 <= len(only_a) <= 2 and len(only_a) == len(only_b) and \
            len(set(a.tokens) & set(b.tokens)) >= 2 * len(only_a):
        diffs.append("substituted_term")
    return diffs


def compare(claim: str, candidate: str, *, claim_language: str | None = None) -> dict[str, object]:
    """Pure comparison of two texts; used by the matcher and the evaluation."""
    a, b = profile(claim, claim_language), profile(candidate)
    score = similarity(a, b)
    diffs = guard_differences(a, b)
    return {"similarity": score, "differences": diffs,
            "equivalent": score >= MATCH_THRESHOLD and not diffs}


def published_corpus(db: Session) -> list[ReportVersion]:
    """Latest version of every public, published report (bounded)."""
    newer = aliased(ReportVersion)
    return list(db.scalars(
        select(ReportVersion).join(Report, ReportVersion.report_id == Report.id)
        .where(Report.visibility == "public", Report.publication_status == "published",
               ~select(newer.id).where(newer.report_id == ReportVersion.report_id,
                                       newer.version_number > ReportVersion.version_number).exists())
        .order_by(ReportVersion.published_at.desc(), ReportVersion.id).limit(CORPUS_LIMIT)
    ))


def match_published_reports(db: Session, claim_text: str, *, claim_language: str | None = None,
                            exclude_report_ids: set[str] | None = None, limit: int = 3,
                            now: datetime | None = None,
                            corpus: list[ReportVersion] | None = None) -> dict[str, object]:
    """Earlier published fact-checks that state the same claim, best first."""
    now = now or datetime.now(timezone.utc)
    target = profile(claim_text, claim_language)
    exclude = exclude_report_ids or set()
    matches = []
    for version in (published_corpus(db) if corpus is None else corpus):
        payload = version.public_payload_json or {}
        if str(version.report_id) in exclude:
            continue
        text = payload.get("claim")
        if not isinstance(text, str) or not text.strip():
            continue
        try:
            other = profile(text)
        except Exception:  # one malformed report must not break every claim view
            continue
        score = similarity(target, other)
        if score < MATCH_THRESHOLD or guard_differences(target, other):
            continue
        published = version.published_at
        if published is not None and published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        age_days = (now - published).days if published else None
        matches.append({
            "report_id": str(version.report_id), "version": version.version_number,
            "claim": text, "label": payload.get("label"),
            "published_at": payload.get("published_at"), "age_days": age_days,
            "similarity": score,
            "stale": age_days is None or age_days > STALE_AFTER_DAYS,
            "reuse": "reviewer_must_confirm",
            "public_url": f"/api/v1/reports/{version.report_id}",
        })
    matches.sort(key=lambda m: (-float(m["similarity"]), str(m["report_id"])))
    return {"version": MATCH_VERSION, "matches": matches[:max(0, limit)], "notice": NOTICE}
