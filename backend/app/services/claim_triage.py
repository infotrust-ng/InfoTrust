"""Transparent review-priority triage for incoming electoral claims (Track 1A).

The score answers one question: *if this claim were false, how quickly should a
human fact-checker look at it?* It is not a truth estimate. It never marks a
claim true or false, and it never removes, hides or publicly labels anything.

Inputs are the claim text plus two neutral counters: the recorded impact level
and how many times the same claim has been seen. The score uses no party,
candidate, ethnic, religious, regional or other identity features. Party and
candidate names are ignored on purpose. A test swaps them to prove that the
output stays the same.

Repetition (reach) can raise urgency slightly, because a widely shared false
claim causes more harm. It never says anything about truth.

Every point in the score is explained by a reason a reviewer can read.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

TRIAGE_VERSION = "triage-v1"

# Harm categories, weighted by how directly a false version could stop people
# voting or endanger them. Patterns run on accent-folded, lower-case text and
# cover English, Nigerian Pidgin and a small, unvalidated seed vocabulary for
# Hausa, Yoruba and Igbo (see LANGUAGE_FLOOR for the safeguard).
_HARM: tuple[tuple[str, int, str, re.Pattern[str]], ...] = (
    ("participation_disruption", 50,
     "could stop people voting (wrong date or place, postponement, 'stay at home', fake voting method)",
     re.compile(
         r"\b(?:stay\s+(?:at\s+)?home|siddon\s+(?:for\s+)?house|no\s+(?:go|come)\s+(?:out|vote)|don'?t\s+(?:go|come)\s+(?:out|to\s+vote)|"
         r"pos?t?pon\w*|shift(?:ed)?\s+(?:the\s+)?(?:election|poll|vote)|cancel+(?:ed|led)?|cancell?ation|suspend\w*|"
         r"(?:election|poll|polls|voting|vote)\s+(?:has\s+been\s+|have\s+been\s+|is\s+|was\s+)?(?:moved|shifted)|"
         r"moved\s+(?:\w+\s+){0,3}polling\s+units?|polling\s+units?\s+(?:\w+\s+){0,3}(?:moved|relocated)|relocat\w*|rescheduled|"
         r"vote\s+(?:by|via|through)\s+(?:sms|text|whatsapp|phone|online)|vote\s+from\s+(?:home|house)|"
         r"(?:text|send|sms)\s+(?:your\s+|ur\s+)?(?:pvc|voter'?s?\s+card)|vote\s+at\s+any\s+polling|"
         r"(?:will\s+(?:now\s+)?hold|holds|now\s+holds?)\s+on|vote\s+on\s+(?:monday|tuesday|wednesday|thursday|friday|sunday)|"
         r"(?:polling|voting)\s+(?:unit|units|station|centre|center)s?\s+(?:are\s+|is\s+)?(?:closed|shut)|"
         # Hausa / Yoruba / Igbo seed cues (postpone, stay home, do not go out, vote by phone)
         r"dage\s+zabe\w*|zauna\s+a\s+gida|kada\s+ku\s+fita|zabe\s+ta\s+waya|"
         r"sun\s+idibo|duro\s+sile|ma\s+jade|"
         r"egbugh\w*|nor\w*\s+n['’]?\s?ulo|apula)", re.I)),
    ("violence_or_safety", 50, "warns of violence or danger around voting",
     re.compile(r"\b(?:violen\w*|attack\w*|kill\w*|shoot\w*|gun\w*|bomb\w*|thugs?|riot\w*|kidnap\w*|curfew|unsafe|danger\w*|"
                r"seized\s+(?:all\s+)?(?:the\s+)?polling|taken\s+over\s+polling|"
                r"'?yan\s+daba|mamaye|janduku|omekome)\b", re.I)),
    ("vote_buying_or_secrecy", 30, "concerns vote buying or ballot secrecy",
     re.compile(r"\b(?:cash\s+reward|paid\s+to\s+vote|pay\w*\s+(?:for|per)\s+(?:a\s+)?vote|vote\s+buying|"
                r"buy\w*\s+votes?|photo\s+of\s+(?:your|their|the)\s+ballot|snap\s+(?:your\s+)?ballot|money\s+for\s+vote|"
                r"(?:shar\w*|giv\w*|distribut\w*|hand\w*|offer\w*|dash\w*)\s+(?:out\s+)?(?:n\s?\d[\d,]*k?|\d[\d,]*\s*naira|money|cash|owo|ego)|"
                r"show\s+(?:their\s+|your\s+|the\s+)?(?:marked\s+)?ballot|show\s+who\s+(?:dem|they|you)\s+vote|"
                r"raba\s+(?:naira|kudi)|pin\s+owo|ekesa\s+ego)\b", re.I)),
    ("results_integrity", 30, "concerns results, collation, winners or alleged rigging",
     re.compile(r"\b(?:rig+(?:ed|ing)?|result\w*|tall(?:y|ies)|collat\w*|vote\s+count|declared\s+(?:\w+\s+){0,3}winner|"
                r"ballot\s+stuff\w*|inflated|overvot\w*|turnout|nullif\w*|tribunal|"
                r"(?:has\s+|have\s+|don\s+)?(?:won|win)\s+(?:the\s+|di\s+)?(?:\w+\s+)?(?:election|governorship|seat|race)|did\s+not\s+win|"
                r"wanda\s+ya\s+lashe|olubori|onye\s+meriri|nsonaazu)\b", re.I)),
    ("candidacy_change", 30, "concerns a candidate withdrawing or being replaced",
     re.compile(r"\b(?:withdr[ae]w\w*|withdrawn|stepped\s+down|disqualif\w*|replaced\s+as\s+candidate|don\s+withdraw)\b", re.I)),
    ("impersonation_or_synthetic_media", 30, "may involve impersonation or synthetic media",
     re.compile(r"\b(?:deepfake|ai[-\s]generated|fake\s+(?:video|audio|voice|letter|statement)|cloned\s+voice|"
                r"doctored|photoshopped|impersonat\w*|leaked\s+(?:audio|video|memo)|na\s+ai|video\s+(?:dey\s+go\s+round|circulating))\b", re.I)),
    ("voting_procedure", 15, "concerns voting procedure, eligibility or materials",
     re.compile(r"\b(?:pvcs?|voter'?s?\s+cards?|voter\s+register|register\w*|accredit\w*|bvas|card\s+readers?|"
                r"ballot\s+papers?|materials|materails|polling\s+(?:unit|units|station)s?|eligib\w*|id\s+card|"
                r"opened|closing\s+time|queue|ohun\s+elo\s+idibo|kayan\s+zabe)\b", re.I)),
)

_ELECTORAL = re.compile(
    r"\b(?:elect\w*|elex|elcton|electon|vot\w*|poll\w*|ballot\w*|inec|candidate\w*|party|parties|campaign\w*|pvcs?|bvas|"
    r"result\w*|collation|governorship|guber|presidential|senat\w*|assembly|lga|ward|accredit\w*|register|tribunal|turnout|"
    r"zabe\w*|idibo|ntuli|votu|vote|pu)\b", re.I)

_CALL_TO_ACTION = re.compile(
    r"\b(?:share|forward|broadcast|send\s+(?:this|to)|tell\s+(?:everyone|others|your)|warn\s+(?:others|everyone)|"
    r"pass\s+(?:it|this)\s+on|spread\s+the\s+word|make\s+una\s+share|abeg\s+(?:share|forward)|breaking|urgent\w*|"
    r"ku\s+tura|fi\s+ranse|zisa)\b", re.I)

# Statement kinds that are not fact-checkable as written. Order matters: the
# first match wins, so satire and opinion are recognised before hearsay.
_KINDS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("satire", "is marked as satire or parody",
     re.compile(r"(?:#?\bsatire\b|\bparody\b|\bjust\s+(?:a\s+)?joke\b|\bjoking\b|\bnot\s+real\s+news\b)", re.I)),
    ("opinion", "states an opinion or value judgement, not a checkable fact",
     re.compile(r"\b(?:i\s+(?:think|believe|feel)|in\s+my\s+(?:opinion|view)|the\s+best|the\s+worst|"
                r"should\s+(?:be\s+(?:the|our)|win)|deserves?|is\s+(?:better|worse)\s+than|i\s+(?:like|love|hate)|na\s+the\s+best|"
                r"only\s+party\s+that|truly\s+cares|too\s+good|sweet\s+pass|pass\s+all\s+of\s+dem|"
                r"ina\s+ganin|fi\s+na\s+kowa|dara\s+ju\s+lo|kacha\s+mma)\b", re.I)),
    ("conditional", "is conditional ('if … then'), so it does not assert that something happened",
     re.compile(r"^\s*(?:if|unless|in\s+case|assuming|idan|o\s+buru\s+na)\b|\b(?:if|unless)\b[^.?!]{3,80}\b(?:will|would|go|shall|could)\b", re.I)),
    ("prediction", "predicts a future outcome, which cannot be checked yet",
     re.compile(r"\b(?:will\s+(?:win|lose|sweep|defeat|take)|is\s+going\s+to\s+(?:win|lose)|go\s+win|"
                r"predict\w*|forecast\w*|bound\s+to\s+(?:win|lose)|za\s+ta\s+lashe|zai\s+lashe|yoo\s+bori|ga-?emeri)\b", re.I)),
    ("hearsay_insufficient_context", "is hearsay or too vague to check (no who, what, where or when)",
     re.compile(r"\b(?:i\s+heard|i\s+hear|dem\s+say|they\s+(?:say|said)|people\s+(?:are\s+)?saying|rumou?rs?|"
                r"my\s+(?:cousin|friend|brother|sister|uncle|aunt|neighbou?r)\s+(?:says|said|told)|nobody\s+knows|"
                r"something\s+is\s+wrong|something\s+dey\s+happen|somebody\s+(?:said|talk)|something\s+will\s+happen|"
                r"na\s+ji|anuru\s+m|mo\s+gbo\s+pe)\b", re.I)),
)
_QUESTION = re.compile(r"\?\s*$")
_STATES = (r"abia|adamawa|akwa\s+ibom|anambra|bauchi|bayelsa|benue|borno|cross\s+river|delta|ebonyi|edo|ekiti|enugu|"
           r"gombe|imo|jigawa|kaduna|kano|katsina|kebbi|kogi|kwara|lagos|nasarawa|niger|ogun|ondo|osun|oyo|plateau|"
           r"rivers|sokoto|taraba|yobe|zamfara|fct|abuja")
# A specific detail a fact-checker can check: a number, a date, a named place or office.
_SPECIFIC = re.compile(
    r"\b(?:\d+|monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"lga|ward|state|polling\s+unit|inec|commission|governorship|presidential|senat\w*|" + _STATES + r")\b", re.I)
# Any named place ("in Ikeja", "at Port Harcourt"), so that towns and LGAs count
# like state names; checked on the original casing.
_NAMED_PLACE = re.compile(r"\b(?:in|at|from|for)\s+[A-Z][\w'’-]{2,}")
MAX_TRIAGE_CHARS = 4000


def _specific(original: str, clean: str) -> bool:
    return bool(_SPECIFIC.search(clean) or _NAMED_PLACE.search(original))


_UNSAFE_OVERGENERALISATION = re.compile(r"\b(?:proves?|entire|whole|all\s+(?:the\s+)?(?:results|votes)|everywhere)\b", re.I)
# Languages for which the rules hold only a thin seed vocabulary.
LOW_COVERAGE_LANGUAGES = frozenset({"ha", "yo", "ig"})
LANGUAGE_FLOOR = 12


@dataclass(frozen=True)
class TriageResult:
    score: int
    band: str
    kind: str
    checkworthy: bool
    electoral_relevant: bool
    harm_categories: tuple[str, ...]
    reasons: tuple[str, ...]
    version: str = TRIAGE_VERSION
    notice: str = field(default=(
        "Priority orders the review queue only. It is not a verdict and says nothing about whether the claim is true."
    ))

    def as_dict(self) -> dict[str, object]:
        return {
            "score": self.score, "band": self.band, "kind": self.kind,
            "checkworthy": self.checkworthy, "electoral_relevant": self.electoral_relevant,
            "harm_categories": list(self.harm_categories), "reasons": list(self.reasons),
            "version": self.version, "notice": self.notice,
        }


def _clean(text: str) -> str:
    """Lower-case and strip diacritics so 'ìdìbò' matches 'idibo' and 'ụlọ' matches 'ulo'."""
    text = unicodedata.normalize("NFKD", (text or "").casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip()


def classify_kind(text: str) -> tuple[str, str | None]:
    """Return (kind, reason). ``factual`` has no reason."""
    for kind, reason, pattern in _KINDS:
        if pattern.search(text):
            return kind, reason
    if _QUESTION.search(text):
        return "question", "is a question, not an assertion"
    return "factual", None


def triage_claim(text: str, *, impact_level: str | None = None, occurrences: int = 1,
                 synthetic_media_attached: bool = False, language: str | None = None) -> TriageResult:
    """Score how urgently a human should review ``text``. Deterministic; no I/O."""
    text = (text or "")[:MAX_TRIAGE_CHARS]
    clean = _clean(text)
    reasons: list[str] = []
    score = 0
    kind, kind_reason = classify_kind(clean)
    electoral = bool(_ELECTORAL.search(clean))
    harms = tuple(name for name, _, _, pattern in _HARM if pattern.search(clean))
    if harms:
        weights = sorted((w for name, w, _, _ in _HARM if name in harms), reverse=True)
        # The strongest harm counts in full; further categories add a little.
        score += weights[0] + sum(w // 4 for w in weights[1:])
        for name, weight, label, _ in _HARM:
            if name in harms:
                reasons.append(f"Harm if false: {label}.")
    if not electoral and not harms:
        reasons.append("No electoral subject was recognised.")
    if impact_level in {"high", "critical"}:
        score += 10
        reasons.append(f"Recorded impact level is {impact_level}.")
    if _CALL_TO_ACTION.search(clean):
        score += 10
        reasons.append("Asks people to share or act, so a false version could spread quickly.")
    if _UNSAFE_OVERGENERALISATION.search(clean) and harms:
        score += 5
        reasons.append("Generalises from one event to the whole process.")
    if synthetic_media_attached:
        score += 5
        reasons.append("Media is attached; its provenance needs a separate check.")
    occurrences = max(1, int(occurrences or 1))
    if occurrences > 1:
        bump = min(10, round(3 * math.log2(occurrences)))
        score += bump
        reasons.append(f"Seen {occurrences} times (reach raises urgency; it says nothing about truth).")

    checkworthy = kind == "factual" and (electoral or bool(harms))
    specific = _specific(text, clean)
    specific_hearsay = kind == "hearsay_insufficient_context" and specific and bool(harms)
    if specific_hearsay or (kind == "question" and harms and specific):
        # Hearsay or a question that still names a specific harmful event stays
        # reviewable at full priority ("they say the election was moved to Sunday").
        checkworthy = True
        reasons.append("Reported or asked about, but names a specific event that can be checked.")
        kind_reason = None
    if kind_reason:
        reasons.append(f"Not directly fact-checkable: it {kind_reason}.")
        # Non-checkable kinds keep only part of their harm score: a human should
        # still see a vague 'stay at home' rumour, but after concrete claims.
        score = score // 3 if kind != "hearsay_insufficient_context" else score // 2
    if checkworthy and not specific:
        reasons.append("Few specific details (place, date, number); context may be needed.")
    if not electoral and not harms:
        score = min(score, 5)
        checkworthy = False
    lang = (language or "").lower()
    if lang in LOW_COVERAGE_LANGUAGES and electoral and kind == "factual" and score < LANGUAGE_FLOOR:
        # Fairness safeguard: thin Hausa/Yoruba/Igbo vocabulary must not bury these claims.
        score = LANGUAGE_FLOOR
        reasons.append("Triage rules cover few words in this language; placed at normal priority so a person reads it.")
    score = max(0, min(100, score))
    band = "urgent" if score >= 50 else "high" if score >= 30 else "normal" if score >= 12 else "low"
    if not reasons:
        reasons.append("No harm category was recognised; routine review order.")
    return TriageResult(score=score, band=band, kind=kind, checkworthy=checkworthy,
                        electoral_relevant=electoral or bool(harms), harm_categories=harms,
                        reasons=tuple(reasons))
