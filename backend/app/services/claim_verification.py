"""Evidence-grounded claim verification (assessment-v2).

Pipeline per claim (see delivery-evidence/factcheck/PLAN.md):

1. fact-checkability gate from the extracted claim structure (no model call);
2. retrieval through the QA stack: approved, current, temporally eligible
   official documents with windowed excerpts (``qa_retrieval``), then the
   deterministic evidence gate (``evidence_gate.select_evidence``);
3. deterministic grounding of supported fact predicates (``fact_grounding``);
4. one structured model judgement: per-passage stance and verbatim quote;
5. deterministic validators with final authority over the label.

The model judgement is advisory input. Validators decide. Nothing here
publishes anything: results are private preliminary assessments for review.
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Assessment, AuditEvent, Claim, Document, EvidenceItem, Source
from app.modules.ai.qa_schemas import QAEvidence, RetrievalQuery, RetrievalRequest
from app.schemas.assessment import (
    ClaimAssessmentInput,
    ContextJudgement,
    ClaimAssessmentOutput,
    ClaimJudgementInput,
    ClaimJudgementOutput,
    EvidenceContext,
    EvidenceStance,
    JudgementPassage,
    ProviderJudgement,
    ProviderStatus,
    VerdictCategory,
    coerce_judgement,
)
from app.schemas.common import VerificationLabel
from app.services.assessment import apply_jev_advisory, assess_claim, assessment_impact
from app.services.evidence_gate import ORG_ALIASES, EvidenceSelection, select_evidence
from app.services.fact_grounding import (
    CALENDAR_DATE,
    FactRequest,
    _credential_identity,
    assess_facts,
    date_value,
    document_change_marker,
)
from app.services.qa_retrieval import RetrievalError, retrieve_qa_evidence_resilient
from app.services.query_analysis import NIGERIAN_STATES, QueryAnalysis, analyze_question
from app.services.temporal_eligibility import current_document
from app.services.temporal_query import TemporalQuery
from app.services.text_terms import STOPWORDS, content_terms, contains_term, tokens

logger = logging.getLogger(__name__)

PROMPT_VERSION = "assessment-v3"
VERIFICATION_EVENT = "claim.verification"
STRUCTURE_EVENT = "claim.structure"
NOT_CHECKABLE_MODALITIES = frozenset({"conditional", "hypothetical", "question", "prediction", "opinion"})
MIN_CONFIDENCE = 0.65
MAX_PASSAGES = 8
_QA_LANGUAGES = {"en", "pcm", "ha", "yo", "ig"}
_DEFINITIVE = {
    VerificationLabel.SUPPORTED, VerificationLabel.CONTRADICTED, VerificationLabel.PARTIALLY_SUPPORTED,
    VerificationLabel.MISLEADING_CONTEXT, VerificationLabel.OUTDATED,
}
_QUOTED_STANCES = {EvidenceStance.SUPPORTS, EvidenceStance.CONTRADICTS, EvidenceStance.PARTIAL, EvidenceStance.OUTDATED}
_VERDICT_LABEL = {
    "supported": VerificationLabel.SUPPORTED,
    "false": VerificationLabel.CONTRADICTED,
    "misleading": VerificationLabel.MISLEADING_CONTEXT,
    "partially_true": VerificationLabel.PARTIALLY_SUPPORTED,
    "outdated": VerificationLabel.OUTDATED,
    "unverified": VerificationLabel.INSUFFICIENT_EVIDENCE,
    "conflicting": VerificationLabel.REVIEW_REQUIRED,
}
_LABEL_CATEGORY = {
    VerificationLabel.SUPPORTED: VerdictCategory.SUPPORTED,
    VerificationLabel.CONTRADICTED: VerdictCategory.FALSE,
    VerificationLabel.MISLEADING_CONTEXT: VerdictCategory.MISLEADING,
    VerificationLabel.PARTIALLY_SUPPORTED: VerdictCategory.PARTIALLY_TRUE,
    VerificationLabel.OUTDATED: VerdictCategory.OUTDATED,
    VerificationLabel.INSUFFICIENT_EVIDENCE: VerdictCategory.UNVERIFIED,
}
_NEGATION = re.compile(
    r"\b(?:not|no|never|neither|nor|cannot|denied|denies|deny|false|falsely|fake|untrue|wrong|wrongly|"
    r"incorrect|incorrectly|disowned?)\b|n['’]t\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"(?<![\d.,:])\d[\d,]*(?:\.\d+)?")
_YEAR = re.compile(r"(?:19|20)\d{2}")
_TYPOGRAPHIC = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', " ": " "})
_CORRECTION_AUTHORITY = "official_correction"


class JudgementAdapter(Protocol):
    provider: str

    def judge(self, request: ClaimJudgementInput) -> ClaimJudgementOutput: ...


# --- claim structure (EXTRACT contract) ----------------------------------------


def load_structure(db: Session, claim_id: uuid.UUID) -> dict | None:
    """Read ``claim.structure`` via EXTRACT's helper when present; never fail."""
    try:
        from app.services.claim_pipeline import claim_structure  # type: ignore[attr-defined]
    except ImportError:
        claim_structure = None
    try:
        # Savepoint: a failing optional read must not abort the outer transaction.
        with db.begin_nested():
            value = _read_structure(db, claim_id, claim_structure)
    except Exception as error:  # noqa: BLE001 - structure is optional input
        logger.warning("claim structure unavailable claim_id=%s reason=%s", claim_id, type(error).__name__)
        return None
    return value if isinstance(value, dict) else None


def _read_structure(db: Session, claim_id: uuid.UUID, claim_structure) -> Any:
    if claim_structure is not None:
        return claim_structure(db, claim_id)
    event = db.scalar(
        select(AuditEvent)
        .where(AuditEvent.event_type == STRUCTURE_EVENT, AuditEvent.entity_id == claim_id)
        .order_by(AuditEvent.created_at.desc()).limit(1)
    )
    return event.event_payload_json if event is not None else None


def not_fact_checkable(structure: dict | None, text: str) -> str | None:
    """Return the detail reason when the claim is not a checkable factual assertion."""
    if structure:
        kind = structure.get("kind")
        modality = structure.get("modality")
        if isinstance(kind, str) and kind and kind != "factual":
            return f"kind_{kind}"
        if modality in NOT_CHECKABLE_MODALITIES:
            return f"modality_{modality}"
        return None
    if text.strip().endswith("?"):
        return "modality_question"
    return None


def is_negated(structure: dict | None, proposition: str) -> bool:
    if structure and isinstance(structure.get("negated"), bool):
        return structure["negated"]
    return bool(_NEGATION.search(proposition))


def proposition_of(claim: Claim, structure: dict | None) -> str:
    value = structure.get("proposition") if structure else None
    if isinstance(value, str) and value.strip():
        return value.strip()[:4_000]
    return claim.claim_text.strip()[:4_000]


# --- deterministic text checks ---------------------------------------------------


def normalise_quote(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").translate(_TYPOGRAPHIC).split())


def quote_is_verbatim(quote: str, passage: str) -> bool:
    """A quote counts only as a whitespace-normalised substring of its own passage."""
    normalised = normalise_quote(quote).strip(" \"'")
    if len(normalised.split()) < 3 or "…" in normalised or "..." in normalised:
        return False
    return normalised in normalise_quote(passage)


def dates_in(text: str) -> set[str]:
    return {value for raw in CALENDAR_DATE.findall(text or "") if (value := date_value(raw))}


def numbers_in(text: str) -> set[str]:
    """Quantities outside calendar dates; bare years are dates, not quantities."""
    stripped = CALENDAR_DATE.sub(" ", text or "")
    values = set()
    for raw in _NUMBER.findall(stripped):
        value = raw.rstrip(",.").replace(",", "")
        if value and not _YEAR.fullmatch(value):
            values.add(value)
    return values


def claim_dates(proposition: str, structure: dict | None) -> set[str]:
    values = dates_in(proposition)
    for raw in (structure or {}).get("dates") or []:
        if isinstance(raw, str) and (value := date_value(raw.strip())):
            values.add(value)
    return values


# --- citation checks ------------------------------------------------------------------
#
# A quote that is verbatim in its passage is necessary but not sufficient. Before a
# definitive verdict is shown, each citation must also come from the current text of
# the document version that was retrieved, be that document's own statement (not the
# headline of another item listed on the page), relate to the claim, and match the
# claim's temporal and geographic scope. Failing citations are dropped, never repaired.

_YEAR_TOKEN = re.compile(r"\b(?:19|20)\d{2}\b")
_UPPER_RUN = re.compile(r"(?:\b[A-Z0-9][A-Z0-9'’&(),./:!-]*\s+){4,}[A-Z0-9][A-Z0-9'’&(),./:!-]*")
_GENERIC_TERMS = frozenset({
    "inec", "independent", "national", "electoral", "commission", "election", "elections", "nigeria",
    "nigerian", "nigerians", "says", "said", "official", "officially",
})
_POLARITY = re.compile(r"\b(?:no|not|never|without|cannot|nor|neither|none|nobody|nothing)\b|n['’]t\b", re.IGNORECASE)


def _stem(term: str) -> str:
    """Tiny suffix stripper so 'voting'/'vote'/'votes' compare equal; never used for display."""
    for suffix in ("ing", "ed", "es", "s", "e"):
        if len(term) > len(suffix) + 2 and term.endswith(suffix):
            return term[: -len(suffix)]
    return term


def stems(text: str) -> set[str]:
    return {_stem(term) for term in content_terms(text) if not _POLARITY.fullmatch(term)}


def years_in(text: str) -> set[str]:
    return set(_YEAR_TOKEN.findall(text or ""))


def states_in(text: str) -> set[str]:
    found = {state for state in NIGERIAN_STATES if contains_term(text or "", state)}
    if {"fct", "abuja", "federal capital territory"} & found:
        found |= {"fct", "abuja", "federal capital territory"}
    return found


@dataclass(frozen=True)
class ClaimScope:
    """What a citation must relate to: the claim's terms, years and states."""

    text: str
    years: frozenset[str] = frozenset()
    states: frozenset[str] = frozenset()
    comparable: bool = True  # False when no English text exists to compare terms with

    @classmethod
    def of(cls, *texts: str | None, comparable: bool = True) -> ClaimScope:
        joined = " ".join(t for t in texts if t)
        return cls(joined, frozenset(years_in(joined)), frozenset(states_in(joined)), comparable)


@dataclass(frozen=True)
class DocumentVersion:
    """The stored text and identity of a cited document at verification time."""

    text: str
    content_hash: str | None
    title: str | None
    citable: bool = True


def headline_of_other_item(quote: str, evidence: QAEvidence, text: str) -> bool:
    """An all-caps headline that is not this document's own title, on a page that lists
    several headlines, is a link to another item (index page or related-links block)."""
    letters = [c for c in quote if c.isalpha()]
    if len(quote.split()) < 5 or not letters or sum(c.isupper() for c in letters) < 0.8 * len(letters):
        return False
    if normalise_quote(quote).casefold().strip(" .!") in normalise_quote(evidence.title or "").casefold():
        return False
    return len(_UPPER_RUN.findall(text)) >= 3


def citation_problem(
    quote: str,
    evidence: QAEvidence,
    stance: EvidenceStance | str,
    scope: ClaimScope | None = None,
    document: DocumentVersion | None = None,
) -> str | None:
    """Return why a verbatim quote cannot back a verdict, or ``None`` when it can."""
    stance = EvidenceStance(stance)
    if document is not None:
        if not document.citable:
            return "document_not_citable"
        if evidence.content_hash and document.content_hash and evidence.content_hash != document.content_hash:
            return "document_version_mismatch"
        if not quote_is_verbatim(quote, document.text):
            return "quote_not_in_document_version"
    if headline_of_other_item(quote, evidence, document.text if document is not None else evidence.excerpt):
        return "headline_of_other_item"
    if scope is None:
        return None
    if scope.comparable and not (
        (stems(quote) - _GENERIC_TERMS) & (stems(scope.text) - _GENERIC_TERMS)
        or dates_in(quote) & dates_in(scope.text) or numbers_in(quote) & numbers_in(scope.text)
    ):
        return "quote_unrelated_to_claim"
    backs_claim = stance in {EvidenceStance.SUPPORTS, EvidenceStance.PARTIAL}
    if backs_claim and evidence.temporal_status == "withdrawn":
        return "withdrawn_evidence"
    if backs_claim and (evidence.superseded or evidence.temporal_status == "previous") and not (
        scope.years and years_in(quote) & scope.years
    ):
        return "superseded_evidence"
    if stance == EvidenceStance.SUPPORTS and scope.years and years_in(quote) and not years_in(quote) & scope.years:
        return "temporal_scope_mismatch"
    if scope.states:
        quoted_states = states_in(quote)
        if quoted_states and not quoted_states & scope.states:
            return "jurisdiction_mismatch"
        jurisdiction = (evidence.jurisdiction or "").casefold()
        if jurisdiction in NIGERIAN_STATES and jurisdiction not in scope.states:
            return "jurisdiction_mismatch"
    return None


# --- compound claims ---------------------------------------------------------------------
#
# A claim joining independent factual assertions ("X is A and Y is B") is split
# deterministically into atomic parts that are verified separately. Splitting is
# conservative: a segment without its own verb (a coordinated noun phrase such as
# "senatorial and governorship elections") stays attached; questions,
# conditionals, quotations and negated frames are never split; a shared attribution
# frame ("INEC says ...") or leading scope ("In Lagos, ...") is copied to every part.

MAX_PARTS = 4
_AUXILIARIES = frozenset({
    "is", "are", "was", "were", "will", "would", "has", "have", "had", "must", "can", "cannot", "could",
    "should", "may", "might", "shall", "does", "do", "did", "be", "been", "isn't", "aren't", "wasn't",
    "weren't", "won't", "can't", "didn't", "doesn't", "don't", "hasn't", "haven't",
})
_CLAUSE_VERBS = _AUXILIARIES | frozenset({
    "hold", "holds", "held", "open", "opens", "opened", "close", "closes", "closed", "end", "ends", "ended",
    "begin", "begins", "began", "start", "starts", "started", "run", "runs", "ran", "take", "takes", "took",
    "win", "wins", "won", "lose", "loses", "lost", "get", "gets", "got", "register", "registers", "registered",
    "announce", "announces", "announced", "fix", "fixes", "fixed", "set", "sets", "cut", "cuts", "reduce",
    "reduces", "reduced", "increase", "increases", "increased", "raise", "raises", "raised", "postpone",
    "postpones", "postponed", "cancel", "cancels", "cancelled", "ban", "bans", "banned", "require", "requires",
    "required", "allow", "allows", "allowed", "publish", "publishes", "published", "release", "releases",
    "released", "declare", "declares", "declared", "conduct", "conducts", "conducted", "collect", "collects",
    "collected", "need", "needs", "needed", "remain", "remains", "remained", "became", "become", "becomes",
    "serve", "serves", "served", "lead", "leads", "led", "chair", "chairs", "chaired", "polled", "scored",
    "approve", "approves", "approved", "introduce", "introduces", "introduced", "build", "builds", "built",
    "move", "moves", "moved", "shift", "shifts", "shifted",
    "say", "says", "said", "bring", "brings", "brought", "vote", "votes", "voted", "extend", "extends",
    "extended", "confirm", "confirms", "confirmed",
})
_SUBORDINATORS = frozenset({
    "which", "who", "whom", "whose", "that", "where", "when", "because", "although", "though", "if", "unless",
    "since", "as", "after", "before", "until", "so", "following", "including", "except",
})
_REPORTING = (r"says?|said|claims?|claimed|states?|stated|announced|announces|confirms?|confirmed|reports?|"
              r"reported|admits?|admitted|insists?|insisted|declared?|declares|denied|denies|deny|disowned?|refuted|refutes")
_ATTRIBUTION_FRAME = re.compile(
    rf"^(?P<frame>[^,;:\"“”]{{2,80}}?\b(?:{_REPORTING})\b(?:\s+that)?\s+|[^,;:\"“”\s][^,;:\"“”]{{0,58}}:\s+)",
    re.IGNORECASE,
)
_SCOPE_FRAME = re.compile(r"^(?P<scope>(?:in|for|on|by|during|across|at)\s+[^,]{2,60},\s+)", re.IGNORECASE)
_NO_SPLIT = re.compile(r"[\"“”?]|\b(?:if|unless|whether|either|neither|suppose|assuming)\b", re.IGNORECASE)
# Anything that negates, disputes or reframes the conjunction as a whole. Splitting would
# strip it from the parts ("Reports that A and B are wrong" → "A", "B"), so these claims
# are never split: when in doubt, do not split.
_REFRAME = re.compile(
    r"\b(?:wrong|wrongly|false|falsely|untrue|fake|hoax|lies?|myth|rumou?rs?|misleading|incorrect|incorrectly|"
    r"inaccurate|debunk\w*|baseless|unfounded|fabricated|alleg\w*|supposedly|reportedly|purported\w*|"
    r"claims?|claimed|reports?|reported|according|instead|rather|contrary|"
    r"doctored|forged|edited|altered|photoshopped|nobody|nothing|none|believes?|"
    r"(?:moved|shifted|changed|postponed|rescheduled|brought|pushed|cancel+ed|withdrawn|replaced)\s+(?:\w+\s+)?from)\b"
    r"|^\s*(?:old|outdated|previous|former|archived|expired|superseded)\b[^:]{0,60}:",
    re.IGNORECASE,
)
# A single quotation mark opening or closing a token (not an in-word apostrophe).
_SINGLE_QUOTE = re.compile(r"(?:^|[\s(])['‘]|['’](?=[\s.,;:!?)]|$)")
_SEPARATOR = re.compile(r"(\s*;\s*|,?\s+(?:and|while|whereas|but)\s+)", re.IGNORECASE)
_LIST_SEPARATOR = re.compile(r"(\s*;\s*|,\s+(?:and\s+|but\s+|while\s+|whereas\s+)?|\s+(?:and|while|whereas|but)\s+)",
                             re.IGNORECASE)


@dataclass(frozen=True)
class ClaimPart:
    index: int
    text: str
    negated: bool


def _words(segment: str) -> list[str]:
    return [w.casefold().strip(".,;:!'’\"()") for w in segment.split()]


def _verb_flags(segment: str) -> list[bool]:
    """Which words are verbs. A capitalised "May" mid-sentence is the month, not the modal."""
    flags = []
    for position, raw in enumerate(segment.split()):
        word = raw.strip(".,;:!'’\"()")
        is_month = word == "May" and position > 0
        flags.append(word.casefold() in _CLAUSE_VERBS and not is_month)
    return flags


def _has_clause(segment: str) -> bool:
    return len(segment.split()) >= 2 and any(_verb_flags(segment))


def _starts_with_verb(segment: str) -> bool:
    words = _words(segment)
    return bool(words) and words[0] in _CLAUSE_VERBS


def _borrowed_subject(clause: str, right: str) -> str | None:
    """Subject (and auxiliaries) of ``clause`` for an elliptical right conjunct, or None."""
    words = clause.split()
    lowered = _words(clause)
    first = next((i for i, verb in enumerate(_verb_flags(clause)) if verb), None)
    if not first:
        return None
    end = first
    if _words(right)[0] not in _AUXILIARIES:
        while end < len(lowered) and lowered[end] in _AUXILIARIES:
            end += 1
    return " ".join(words[:end])


def split_claim(proposition: str) -> list[ClaimPart]:
    """Split a proposition into at most ``MAX_PARTS`` independently verifiable parts.

    Returns a single part (the whole proposition) whenever the split is not safe.
    """
    text = " ".join((proposition or "").split()).rstrip(" .")
    whole = [ClaimPart(0, proposition, bool(_NEGATION.search(proposition or "")))]
    if not text or _NO_SPLIT.search(text) or _NEGATION.search(text) or _REFRAME.search(text) \
            or _SINGLE_QUOTE.search(text):
        return whole
    frame = ""
    if match := _ATTRIBUTION_FRAME.match(text):
        frame = match.group("frame")
        if _NEGATION.search(frame):
            return whole  # "X denied that A and B": the negation scopes over the conjunction
        text = text[len(frame):]
    if match := _SCOPE_FRAME.match(text):
        frame += match.group("scope")
        text = text[len(match.group("scope")):]
    pieces = (_LIST_SEPARATOR if re.search(r",\s+(?:and|but)\s+", text, re.IGNORECASE) else _SEPARATOR).split(text)
    clauses: list[str] = []
    for position in range(0, len(pieces), 2):
        segment = pieces[position].strip()
        joiner = pieces[position - 1] if position else ""
        if not segment:
            continue
        lowered = _words(segment)
        attach = (
            not clauses or not _has_clause(clauses[-1]) or not _has_clause(segment)
            or lowered[0] in _SUBORDINATORS
        )
        if not attach and _starts_with_verb(segment):
            subject = _borrowed_subject(clauses[-1], segment)
            if subject is None or _NEGATION.search(clauses[-1]):
                attach = True  # no subject to share, or "did not A and B": ambiguous scope
            else:
                segment = f"{subject} {segment}"
        if attach and clauses:
            clauses[-1] = f"{clauses[-1]}{joiner}{segment}"
        elif attach:
            clauses.append(segment)
        else:
            clauses.append(segment)
    clauses = [c for c in clauses if c.strip()]
    if len(clauses) < 2 or len(clauses) > MAX_PARTS or any(len(c.split()) < 3 for c in clauses):
        return whole
    return [ClaimPart(i, f"{frame}{clause}".strip(), bool(_NEGATION.search(clause)))
            for i, clause in enumerate(clauses)]


# --- retrieval -------------------------------------------------------------------


@dataclass
class Retrieval:
    analysis: QueryAnalysis
    claim_requests: tuple[FactRequest, ...]
    candidates: list[QAEvidence]
    selection: EvidenceSelection


def _analysis(text: str, original: str, now: datetime) -> QueryAnalysis:
    analysis = analyze_question(text, original_text=original, language="en", asked_at=now)
    if analysis.clock.mode == "ambiguous":
        # A claim states a fact; it is not a temporal question to clarify.
        analysis = replace(analysis, clock=TemporalQuery("current", now, now))
    return analysis


def translated_text(db: Session, claim: Claim) -> str | None:
    if not claim.claim_language or claim.claim_language in {"en", "und"}:
        return None
    try:
        with db.begin_nested():
            event = db.scalar(
                select(AuditEvent)
                .where(AuditEvent.event_type == "claim.translated", AuditEvent.entity_id == claim.id)
                .order_by(AuditEvent.created_at.desc()).limit(1)
            )
    except Exception:  # noqa: BLE001 - translation is optional input
        return None
    payload = event.event_payload_json if event is not None else None
    text = payload.get("translated_text") if isinstance(payload, dict) else None
    return text if isinstance(text, str) and text.strip() else None


def retrieve_for_claim(
    db: Session,
    claim: Claim,
    proposition: str,
    *,
    english: str | None = None,
    now: datetime | None = None,
    candidate_limit: int = 24,
) -> Retrieval:
    """Reuse the QA retrieval and evidence gate for a claim proposition.

    The claim's asserted value is removed from the gate's fact requests so that
    evidence stating a different value stays eligible and can contradict it;
    the asserted value is compared afterwards by :func:`ground`.
    """
    now = now or datetime.now(timezone.utc)
    raw_language = (claim.claim_language or "").casefold()
    language = raw_language if raw_language in _QA_LANGUAGES else "en" if raw_language in {"", "und"} else "und"
    queries = [RetrievalQuery(text=proposition[:2_000], language=language, origin="original_question")]
    if english and language != "en":
        queries.append(RetrievalQuery(text=english[:2_000], language="en", origin="model_rewrite"))
    analysis_text = english if english and language != "en" else proposition
    analysis = _analysis(analysis_text, proposition, now)
    gate_analysis = replace(
        analysis, fact_requests=tuple(replace(req, supplied="") for req in analysis.fact_requests),
    )
    request = RetrievalRequest(
        question_id=claim.id, queries=queries, scopes=["official_source"],
        include_review_status=False, as_of=now, max_results=12,
    )
    candidates = retrieve_qa_evidence_resilient(
        db, request, analysis=gate_analysis, candidate_limit=candidate_limit,
    )
    # A claim never corroborates itself through its own source document.
    candidates = [item for item in candidates if item.evidence_id != claim.document_id]
    selection = select_evidence(candidates, gate_analysis)
    return Retrieval(analysis, analysis.fact_requests, candidates, selection)


# --- deterministic grounding --------------------------------------------------------


@dataclass(frozen=True)
class Grounding:
    signal: str = "none"  # support | contradiction | none
    predicate: str | None = None
    claimed: str | None = None
    grounded: str | None = None
    evidence_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"signal": self.signal, "predicate": self.predicate, "claimed": self.claimed,
                "grounded": self.grounded, "evidence_ids": list(self.evidence_ids)}


_VALUE_PREDICATES = {"election.date", "registration.close", "votes", "total"}


def _canonical(predicate: str, value: str) -> str:
    if predicate in {"election.date", "registration.close"}:
        return date_value(value) or value
    if predicate in {"votes", "total"}:
        return value.replace(",", "")
    return value.casefold().strip()


def ground(
    claim_requests: tuple[FactRequest, ...] | list[FactRequest],
    selection: EvidenceSelection,
    *,
    negated: bool,
    proposition: str = "",
) -> Grounding:
    """Compare the claim's asserted value with the value grounded in selected evidence.

    Equal → support; a single different grounded value → contradiction; anything
    else (no value, several values, unsupported predicate) → none. Absence of a
    value is never a contradiction. A negated claim inverts an equal value into
    a contradiction; a negated claim with a different value is left to review.
    """
    selected = {str(item.evidence_id): item for item in selection.selected}
    decisions = [d for d in selection.decisions if d.evidence_id in selected]
    for req in claim_requests:
        if not req.supplied:
            continue
        if req.predicate == "voter.credential":
            if re.search(r"\bwithout\b", proposition, re.IGNORECASE):
                continue
            hits = []
            for decision in decisions:
                values = {v.casefold() for p, _, v in decision.fact_bindings if p == req.predicate}
                identity = _credential_identity(req.supplied, selected[decision.evidence_id].excerpt)
                if identity and identity.casefold() in values:
                    hits.append(decision.evidence_id)
            if hits:
                # A required credential supports "voters must present X"; other
                # credentials never contradict it (several may be accepted).
                return Grounding("contradiction" if negated else "support", req.predicate,
                                 req.supplied, req.supplied, tuple(hits))
            continue
        if req.predicate not in _VALUE_PREDICATES:
            continue
        claimed = _canonical(req.predicate, req.supplied)
        values: dict[str, list[str]] = {}
        for decision in decisions:
            for predicate, _subject, value in decision.fact_bindings:
                if predicate == req.predicate and value:
                    values.setdefault(_canonical(predicate, value), []).append(decision.evidence_id)
        if len(values) != 1:
            continue
        grounded, ids = next(iter(values.items()))
        if grounded == claimed:
            signal = "contradiction" if negated else "support"
        else:
            signal = "none" if negated else "contradiction"
        if signal != "none":
            return Grounding(signal, req.predicate, claimed, grounded, tuple(dict.fromkeys(ids)))
    return Grounding()


# --- validators ---------------------------------------------------------------------


@dataclass
class JudgedPassage:
    evidence: QAEvidence
    stance: EvidenceStance
    quote: str | None
    proposed_stance: EvidenceStance
    quote_rejected: bool = False
    rejection: str | None = None  # why a proposed quote was dropped


@dataclass(frozen=True)
class JudgedContext:
    """Validated verbatim context that the claim omits or distorts."""

    evidence: QAEvidence
    quote: str


@dataclass
class ValidatedJudgement:
    passages: list[JudgedPassage]
    quotes_verified: int
    quotes_rejected: int
    out_of_set: bool
    context: JudgedContext | None = None
    rejections: dict[str, int] = field(default_factory=dict)


def validate_judgement(
    judgement: ProviderJudgement,
    selected: list[QAEvidence],
    *,
    scope: ClaimScope | None = None,
    documents: dict[uuid.UUID, DocumentVersion] | None = None,
) -> ValidatedJudgement:
    """Quotes must be verbatim in their own passage; ids must be in the selected set.

    With ``scope``/``documents`` every quote must also pass :func:`citation_problem`
    (document version, own statement, relevance, temporal and geographic scope).
    """
    by_id = {item.evidence_id: item for item in selected}
    out_of_set = any(item.evidence_id not in by_id for item in judgement.passages)
    if judgement.context is not None and judgement.context.evidence_id not in by_id:
        out_of_set = True
    proposed = {}
    for item in judgement.passages:
        if item.evidence_id in by_id and item.evidence_id not in proposed:
            proposed[item.evidence_id] = item
    passages: list[JudgedPassage] = []
    rejections: dict[str, int] = {}
    verified = rejected = 0
    for evidence in selected:
        item = proposed.get(evidence.evidence_id)
        stance = item.stance if item else EvidenceStance.CONTEXT
        if stance == EvidenceStance.IRRELEVANT:
            passages.append(JudgedPassage(evidence, EvidenceStance.IRRELEVANT, None, stance))
            continue
        if stance in _QUOTED_STANCES:
            problem = "quote_not_verbatim"
            if item.quote and quote_is_verbatim(item.quote, evidence.excerpt):
                problem = citation_problem(item.quote, evidence, stance, scope,
                                           (documents or {}).get(evidence.evidence_id) if documents is not None
                                           else None)
                if documents is not None and evidence.evidence_id not in documents:
                    problem = problem or "document_not_citable"
            if problem is None:
                verified += 1
                passages.append(JudgedPassage(evidence, stance, normalise_quote(item.quote).strip(" \"'"), stance))
            else:
                rejected += 1
                rejections[problem] = rejections.get(problem, 0) + 1
                passages.append(JudgedPassage(evidence, EvidenceStance.CONTEXT, None, stance, quote_rejected=True,
                                              rejection=problem))
            continue
        passages.append(JudgedPassage(evidence, EvidenceStance.CONTEXT, None, stance))
    context = _validated_context(judgement.context, by_id, scope, documents, rejections)
    return ValidatedJudgement(passages, verified, rejected, out_of_set, context, rejections)


def _validated_context(context: ContextJudgement | None, by_id, scope, documents, rejections) -> JudgedContext | None:
    if context is None or context.evidence_id not in by_id:
        return None
    evidence = by_id[context.evidence_id]
    problem = "quote_not_verbatim"
    if quote_is_verbatim(context.quote, evidence.excerpt):
        document = (documents or {}).get(evidence.evidence_id) if documents is not None else None
        problem = citation_problem(context.quote, evidence, EvidenceStance.PARTIAL, scope, document)
        if documents is not None and document is None:
            problem = problem or "document_not_citable"
    if problem is not None:
        rejections[problem] = rejections.get(problem, 0) + 1
        return None
    return JudgedContext(evidence, normalise_quote(context.quote).strip(" \"'"))


def temporal_signal(evidence: QAEvidence) -> bool:
    """Supersession/correction evidence from the reused temporal machinery."""
    return bool(
        evidence.predecessors or evidence.superseded or evidence.temporal_status in {"previous", "withdrawn"}
        or evidence.source_authority == _CORRECTION_AUTHORITY
        or document_change_marker(f"{evidence.title or ''}. {evidence.excerpt}")
    )


@dataclass
class Decision:
    label: VerificationLabel
    category: VerdictCategory
    reasons: list[str]
    summary: str
    uncertainty: str | None
    confidence: float | None = None


_MESSAGES = {
    "compound_claim": "The claim makes more than one statement; each needs its own check.",
    "conflicting_evidence": "Selected sources contain both supporting and contradicting statements.",
    "grounding_disagreement": "The model judgement disagrees with the value grounded in official evidence.",
    "invalid_citation": "The model cited evidence outside the selected set.",
    "unsupported_verdict": "No verified quote supports the proposed verdict.",
    "contradiction_without_quote": "A contradiction needs a verified contradicting quote or grounded value.",
    "outdated_without_supersession": "An outdated verdict needs an official supersession or correction signal.",
    "date_mismatch": "A date in the claim conflicts with the quoted evidence.",
    "date_not_in_evidence": "A date in the claim does not appear in the quoted evidence.",
    "number_mismatch": "A number in the claim does not appear in the quoted evidence.",
    "negation_unverified": "The claim is negated and no quote verifies the negation.",
    "low_confidence": "Model confidence is missing or below the routing threshold.",
    "model_conflicting": "The model reported conflicting evidence.",
    "misleading_without_context": "A misleading verdict needs evidence of omitted or distorted context.",
    "part_conflict": "Evidence both supports and contradicts one part of the claim.",
    "part_disagreement": "The overall judgement disagrees with the part-by-part evidence.",
    "part_unverified": "At least one part of the claim could not be verified.",
    "attribution_unverified": "No approved source shows the named speaker making this statement.",
}


def _quote_negates(quote: str) -> bool:
    """Does a supporting quote carry any negation cue ("not", "never", "no", "without" ...)?"""
    return bool(_NEGATION.search(quote) or _POLARITY.search(quote))


def _review(reasons: list[str], category: VerdictCategory = VerdictCategory.UNVERIFIED) -> Decision:
    return Decision(
        VerificationLabel.REVIEW_REQUIRED, category, reasons,
        "Automated checks could not confirm a verdict; human review is required.",
        " ".join(_MESSAGES.get(reason, reason) for reason in reasons),
    )


def decide(
    *,
    judgement: ProviderJudgement,
    validated: ValidatedJudgement,
    grounding: Grounding,
    negated: bool,
    asserted_dates: set[str],
    asserted_numbers: set[str],
) -> Decision:
    """Deterministic validators with final authority over the model verdict."""
    if validated.out_of_set:
        return _review(["invalid_citation"])
    by_stance: dict[EvidenceStance, list[JudgedPassage]] = {}
    for passage in validated.passages:
        if passage.quote:
            by_stance.setdefault(passage.stance, []).append(passage)
    supports = by_stance.get(EvidenceStance.SUPPORTS, [])
    contradicts = by_stance.get(EvidenceStance.CONTRADICTS, [])
    partial = by_stance.get(EvidenceStance.PARTIAL, [])
    outdated = by_stance.get(EvidenceStance.OUTDATED, [])

    if supports and contradicts:
        return _review(["conflicting_evidence"], VerdictCategory.CONFLICTING)
    if (grounding.signal == "support" and (contradicts or outdated)) or (
        grounding.signal == "contradiction" and supports
    ):
        return _review(["conflicting_evidence", "grounding_disagreement"], VerdictCategory.CONFLICTING)
    if judgement.verdict == "conflicting":
        return _review(["model_conflicting"], VerdictCategory.CONFLICTING)
    label = _VERDICT_LABEL[judgement.verdict]
    if grounding.signal == "support" and label != VerificationLabel.SUPPORTED:
        return _review(["grounding_disagreement"])
    if grounding.signal == "contradiction" and label not in {VerificationLabel.CONTRADICTED, VerificationLabel.OUTDATED}:
        return _review(["grounding_disagreement"])

    if label == VerificationLabel.SUPPORTED:
        if not supports:
            return _review(["unsupported_verdict"])
        quoted = " ".join(p.quote for p in supports if p.quote)
        if grounding.signal != "support":
            missing_dates = asserted_dates - dates_in(quoted)
            if missing_dates:
                return _review(["date_mismatch" if dates_in(quoted) else "date_not_in_evidence"])
            if asserted_numbers - numbers_in(quoted):
                return _review(["number_mismatch"])
            if negated and not _quote_negates(quoted):
                return _review(["negation_unverified"])
    elif label == VerificationLabel.CONTRADICTED:
        if not contradicts and grounding.signal != "contradiction":
            return _review(["contradiction_without_quote"])
    elif label == VerificationLabel.OUTDATED:
        candidates = outdated + contradicts
        if not candidates and grounding.signal != "contradiction":
            return _review(["unsupported_verdict"])
        if not any(temporal_signal(p.evidence) for p in candidates) and not (
            grounding.signal == "contradiction"
            and any(temporal_signal(p.evidence) for p in validated.passages
                    if str(p.evidence.evidence_id) in grounding.evidence_ids)
        ):
            return _review(["outdated_without_supersession"])
    elif label == VerificationLabel.MISLEADING_CONTEXT:
        # Misleading needs evidence of omitted or distorted context (a validated
        # context quote, or a passage that only partly bears the claim out). A
        # contradicting quote alone shows a wrong claim, not a misleading one.
        if not (partial or validated.context):
            return _review(["misleading_without_context" if contradicts else "unsupported_verdict"])
    elif label == VerificationLabel.PARTIALLY_SUPPORTED:
        if not (partial or supports):
            return _review(["unsupported_verdict"])

    grounded_agrees = grounding.signal != "none"
    if label in _DEFINITIVE and not grounded_agrees and (
        judgement.confidence is None or judgement.confidence < MIN_CONFIDENCE
    ):
        return _review(["low_confidence"], _LABEL_CATEGORY[label])
    if label == VerificationLabel.INSUFFICIENT_EVIDENCE:
        return Decision(label, VerdictCategory.UNVERIFIED, ["insufficient_evidence"],
                        "The selected official evidence does not settle this claim.",
                        "No verified quote supports or contradicts the claim.")
    return Decision(label, _LABEL_CATEGORY[label], [], judgement.explanation[:1_500], None,
                    judgement.confidence)


# --- part-by-part assessment ---------------------------------------------------------------


@dataclass(frozen=True)
class _BoundDecision:
    evidence_id: str
    fact_bindings: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True)
class _BoundSelection:
    selected: tuple[QAEvidence, ...]
    decisions: tuple[_BoundDecision, ...]


@dataclass
class PartResult:
    index: int
    text: str
    negated: bool
    status: str = "unknown"  # supported | contradicted | unverified | conflicting | unknown
    evidence_id: uuid.UUID | None = None
    quote: str | None = None
    basis: str = "none"  # grounding | judge | none
    reasons: list[str] = field(default_factory=list)
    grounding: Grounding = field(default_factory=Grounding)

    def to_dict(self) -> dict:
        return {"index": self.index, "text": self.text, "negated": self.negated, "status": self.status,
                "evidence_id": str(self.evidence_id) if self.evidence_id else None, "quote": self.quote,
                "basis": self.basis, "reasons": list(self.reasons), "grounding": self.grounding.to_dict()}


def ground_part(part: ClaimPart, selected: list[QAEvidence], now: datetime) -> tuple[Grounding, dict[str, str]]:
    """Deterministic grounding of one part against the already selected evidence.

    Returns the grounding and, per evidence id, the sentence that bound the value.
    """
    analysis = _analysis(part.text, part.text, now)
    if not analysis.fact_requests:
        return Grounding(), {}
    unbound = replace(analysis, fact_requests=tuple(replace(r, supplied="") for r in analysis.fact_requests))
    decisions, sentences = [], {}
    for evidence in selected:
        try:
            bindings, _ = assess_facts(unbound, evidence)
        except Exception:  # noqa: BLE001 - grounding is optional; absence is never a contradiction
            bindings = []
        decisions.append(_BoundDecision(str(evidence.evidence_id),
                                        tuple((b.predicate, b.subject, b.value) for b in bindings)))
        for binding in bindings:
            if quote_is_verbatim(binding.passage, evidence.excerpt):
                sentences.setdefault(str(evidence.evidence_id), _focus(binding.passage, binding.value))
    grounding = ground(analysis.fact_requests, _BoundSelection(tuple(selected), tuple(decisions)),
                       negated=part.negated, proposition=part.text)
    return grounding, sentences


_FOCUS_CHARS = 240


def _focus(sentence: str, value: str) -> str:
    """A verbatim window of a long bound sentence around the bound value (unpunctuated
    tables and lists otherwise yield whole-page "sentences")."""
    sentence = normalise_quote(sentence)
    if len(sentence) <= _FOCUS_CHARS:
        return sentence
    canonical = date_value(value) or value
    spans = [m.span() for m in CALENDAR_DATE.finditer(sentence) if date_value(m.group(0)) == canonical]
    if not spans and value:
        spans = [m.span() for m in re.finditer(re.escape(value), sentence, re.IGNORECASE)]
    if not spans:
        return sentence
    start, end = spans[0]
    left = sentence.rfind(" ", 0, max(0, start - 140)) + 1
    right = sentence.find(" ", min(len(sentence), end + 40))
    return sentence[left:right if right != -1 else len(sentence)].strip()


def assess_parts(
    parts: list[ClaimPart],
    judgement: ProviderJudgement | None,
    selected: list[QAEvidence],
    *,
    now: datetime,
    scope_texts: tuple[str | None, ...] = (),
    comparable: bool = True,
    documents: dict[uuid.UUID, DocumentVersion] | None = None,
) -> list[PartResult]:
    """Resolve every part from deterministic grounding and the judge's per-part stances.

    A part stance from the judge counts only with a validated citation; grounding counts
    only with a verbatim sentence from the bound passage. Grounding and judge disagreeing
    on a part is a conflict. A part with neither is ``unknown`` (no per-part judgement)
    or ``unverified`` (the judge addressed the part and no valid evidence remains).
    """
    by_id = {item.evidence_id: item for item in selected}
    judged: dict[int, Any] = {}
    for item in (judgement.parts if judgement else []):
        judged.setdefault(item.index, item)
    results = []
    for part in parts:
        result = PartResult(part.index, part.text, part.negated)
        scope = ClaimScope.of(part.text, *scope_texts, comparable=comparable)
        grounding, sentences = ground_part(part, selected, now)
        result.grounding = grounding
        grounded_status = {"support": "supported", "contradiction": "contradicted"}.get(grounding.signal)
        grounded_cite = None
        for evidence_id in grounding.evidence_ids:
            evidence = by_id.get(uuid.UUID(evidence_id))
            sentence = sentences.get(evidence_id)
            if evidence is None or sentence is None:
                continue
            stance = EvidenceStance.SUPPORTS if grounded_status == "supported" else EvidenceStance.CONTRADICTS
            document = (documents or {}).get(evidence.evidence_id) if documents is not None else None
            problem = citation_problem(sentence, evidence, stance, scope, document)
            if documents is not None and document is None:
                problem = problem or "document_not_citable"
            if problem is None:
                grounded_cite = (evidence.evidence_id, normalise_quote(sentence))
                break
            result.reasons.append(problem)
        if grounded_status and grounded_cite is None:
            grounded_status = None  # a grounded value without a valid citation decides nothing
        judge_status, judge_cite = None, None
        item = judged.get(part.index)
        if item is not None:
            # Only a part the judge actually addressed can be "unverified"; a part it
            # skipped (or that was dropped as malformed) stays unknown.
            judge_status = "unverified"
        if item is not None and item.stance != "unverified":
            evidence = by_id.get(item.evidence_id) if item.evidence_id else None
            problem = "invalid_citation" if evidence is None else "quote_not_verbatim"
            if evidence is not None and item.quote and quote_is_verbatim(item.quote, evidence.excerpt):
                document = (documents or {}).get(evidence.evidence_id) if documents is not None else None
                problem = citation_problem(item.quote, evidence, item.stance, scope, document)
                if documents is not None and document is None:
                    problem = problem or "document_not_citable"
            quote = normalise_quote(item.quote).strip(" \"'") if problem is None else None
            if problem is None and item.stance == "supports" and grounded_status != "supported":
                problem = _support_problem(part, quote)
            if problem is None:
                judge_status = "supported" if item.stance == "supports" else "contradicted"
                judge_cite = (evidence.evidence_id, quote)
            else:
                result.reasons.append(problem)
        if grounded_status and judge_status in {"supported", "contradicted"} and judge_status != grounded_status:
            result.status, result.basis = "conflicting", "grounding"
            result.reasons.append("part_conflict")
        elif grounded_status:
            result.status, result.basis = grounded_status, "grounding"
            result.evidence_id, result.quote = judge_cite if judge_status == grounded_status else grounded_cite
        elif judge_status:
            result.status, result.basis = judge_status, "judge" if judge_cite else "none"
            if judge_cite:
                result.evidence_id, result.quote = judge_cite
        results.append(result)
    return results


def _support_problem(part: ClaimPart, quote: str | None) -> str | None:
    """Dates, numbers and negation of a part must be borne out by its supporting quote."""
    quote = quote or ""
    asserted = dates_in(part.text)
    if asserted - dates_in(quote):
        return "date_mismatch" if dates_in(quote) else "date_not_in_evidence"
    if numbers_in(part.text) - numbers_in(quote):
        return "number_mismatch"
    if part.negated and not _quote_negates(quote):
        return "negation_unverified"
    return None


_PART_SUMMARY = {
    VerificationLabel.SUPPORTED: "Every part of this claim is supported by the selected official evidence.",
    VerificationLabel.CONTRADICTED: "Every part of this claim is contradicted by the selected official evidence.",
    VerificationLabel.PARTIALLY_SUPPORTED: (
        "Part of this claim is supported and part is contradicted by the selected official evidence."),
}


def combine_parts(parts: list[PartResult], judgement: ProviderJudgement | None) -> Decision | None:
    """Parts-only aggregate; ``None`` when parts alone cannot decide.

    This is never the final verdict on its own: :func:`merge_with_parts` combines it with
    the whole-claim decision and may only downgrade that decision.

    all supported → supported; all contradicted → false; supported and contradicted →
    partially true (never misleading); supported with unverified parts → unverified;
    contradicted with unverified parts → review. A conflict on any part → review.
    """
    statuses = [p.status for p in parts]
    if "conflicting" in statuses:
        return _review(["part_conflict"], VerdictCategory.CONFLICTING)
    supported, contradicted = statuses.count("supported"), statuses.count("contradicted")
    if supported and contradicted:
        label = VerificationLabel.PARTIALLY_SUPPORTED
    elif "unknown" in statuses:
        return None
    elif supported == len(parts):
        label = VerificationLabel.SUPPORTED
    elif contradicted == len(parts):
        label = VerificationLabel.CONTRADICTED
    elif supported:
        return Decision(VerificationLabel.INSUFFICIENT_EVIDENCE, VerdictCategory.UNVERIFIED, ["part_unverified"],
                        "Part of this claim is supported, but the rest could not be verified.",
                        _MESSAGES["part_unverified"])
    elif contradicted:
        return _review(["part_unverified"])
    else:
        return Decision(VerificationLabel.INSUFFICIENT_EVIDENCE, VerdictCategory.UNVERIFIED,
                        ["insufficient_evidence"], "The selected official evidence does not settle this claim.",
                        "No part of the claim has a verified supporting or contradicting quote.")
    decided = [p for p in parts if p.status in {"supported", "contradicted"}]
    if any(p.basis != "grounding" for p in decided) and (
        judgement is None or judgement.confidence is None or judgement.confidence < MIN_CONFIDENCE
    ):
        return _review(["low_confidence"], _LABEL_CATEGORY[label])
    confidence = judgement.confidence if judgement is not None else None
    return Decision(label, _LABEL_CATEGORY[label], ["parts_assessed"], _PART_SUMMARY[label], None, confidence)


_DEFINITIVE_LABELS = frozenset(_DEFINITIVE)


def merge_with_parts(whole: Decision, parts: list[PartResult], judgement: ProviderJudgement | None) -> Decision:
    """Combine the whole-claim decision with part results. Parts may only DOWNGRADE.

    The whole-claim decision (validated model judgement) stays authoritative. Part
    results can turn it into "partially true" (mixed parts) or into review/unverified
    (disagreement, unverifiable or conflicting parts). They never upgrade a
    non-definitive result, and never turn a false, misleading or outdated verdict
    into "supported".
    """
    part = combine_parts(parts, judgement)
    if part is None:
        return reconcile_parts(whole, parts)
    reasons = list(dict.fromkeys([*whole.reasons, *part.reasons]))
    if whole.label not in _DEFINITIVE_LABELS:
        return whole  # never upgrade review / unverified / insufficient evidence
    if part.label == VerificationLabel.PARTIALLY_SUPPORTED:
        if whole.label in {VerificationLabel.SUPPORTED, VerificationLabel.CONTRADICTED,
                           VerificationLabel.MISLEADING_CONTEXT, VerificationLabel.PARTIALLY_SUPPORTED}:
            return replace(part, reasons=reasons, confidence=whole.confidence)
        return _review([*reasons, "part_disagreement"], _LABEL_CATEGORY.get(whole.label, VerdictCategory.UNVERIFIED))
    if part.label == whole.label:
        return replace(whole, reasons=reasons)
    if part.label in _DEFINITIVE_LABELS:
        return _review([*reasons, "part_disagreement"], _LABEL_CATEGORY.get(whole.label, VerdictCategory.UNVERIFIED))
    if part.label == VerificationLabel.INSUFFICIENT_EVIDENCE and whole.label == VerificationLabel.SUPPORTED:
        return replace(part, reasons=reasons)
    return _review(reasons, part.category if part.label == VerificationLabel.REVIEW_REQUIRED
                   else _LABEL_CATEGORY.get(whole.label, VerdictCategory.UNVERIFIED))


def reconcile_parts(decision: Decision, parts: list[PartResult]) -> Decision:
    """A whole-claim decision must not contradict what is already known part by part."""
    statuses = {p.status for p in parts}
    if decision.label == VerificationLabel.SUPPORTED and "contradicted" in statuses:
        return _review(["part_disagreement"])
    if decision.label == VerificationLabel.CONTRADICTED and "supported" in statuses and "contradicted" not in statuses:
        return _review(["part_disagreement"])
    return decision


# --- attribution -----------------------------------------------------------------------


def _speaker_names(speaker: str) -> list[str]:
    key = speaker.casefold().strip()
    names = {key}
    for alias, values in ORG_ALIASES.items():
        if key == alias or key in values:
            names.update(values)
    return [name for name in names if len(name) >= 3]


def _speaker_identity(speaker: str) -> tuple[list[str], list[str]]:
    """Publisher names to look for, and role words the document must mention.

    "INEC Chairman" → documents published by INEC that mention "chairman"; a bare
    organisation ("INEC") has no role words.
    """
    names = _speaker_names(speaker)
    key = speaker.casefold().strip()
    for alias, values in ORG_ALIASES.items():
        for value in values:
            if len(value) >= 3 and value != key and contains_term(key, value):
                roles = [w for w in content_terms(key.replace(value, " ")) if w not in STOPWORDS]
                return sorted(set(values) | {n for n in names if n != key}), roles
    return names, []


def plausible_speaker(speaker: str) -> bool:
    """A speaker is a short name or role, not a clause ("the body is planning ...")."""
    words = _words(speaker)
    return 0 < len(words) <= 8 and not any(w in _CLAUSE_VERBS for w in words)


def _same_polarity(left: str, right: str) -> bool:
    return len(_POLARITY.findall(left)) % 2 == len(_POLARITY.findall(right)) % 2


def _sentences_of(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+", normalise_quote(text).casefold())


_TOKEN = re.compile(r"[\w'’]+", re.UNICODE)
_SCOPE_TOKENS = 4


def scoped_negations(text: str, terms: set[str]) -> int | None:
    """Count negation cues that bear on the matched terms; ``None`` when uncertain.

    A cue ("no", "not", "never", "without", "n't" ...) counts when one of the next few
    tokens is a matched term ("no ballot", "has not been postponed"). A cue that bears on
    nothing matched ("uploaded, not printed"; "nothing will change that") makes the
    polarity of the matched clause uncertain.
    """
    words = [w.casefold() for w in _TOKEN.findall(text or "")]
    count = 0
    for index, word in enumerate(words):
        if not _POLARITY.fullmatch(word) and not re.search(r"n['’]t$", word):
            continue
        following = {_stem(w) for w in words[index + 1:index + 1 + _SCOPE_TOKENS]}
        if not following & terms:
            return None
        count += 1
    return count


def _polarity_matches(claim: str, sentence: str, terms: set[str], extra_claim_negations: int = 0) -> bool:
    claim_count = scoped_negations(claim, terms)
    source_count = scoped_negations(sentence, terms)
    if claim_count is None or source_count is None:
        return False
    return (claim_count + extra_claim_negations) % 2 == source_count % 2


# A source sentence that relays, denies or debunks content ("claims of", "denied that",
# "reports that ... are baseless", "dismissed as a hoax the story that", "described the
# viral message ... as fabricated") does not show the publisher asserting that content.
# Fail closed: any such cue ANYWHERE in the matched sentence makes the match uncertain.
_HEARSAY = re.compile(
    r"\b(?:alleg\w*|claims?|claimed|complaints?|rumou?rs?|reports?|reported|reportedly|stor(?:y|ies)|"
    r"purported\w*|supposed(?:ly)?|speculat\w*|misinformation|disinformation|viral|hoax\w*|baseless|"
    r"unfounded|fabricat\w*|fake|false|falsely|untrue|misleading|debunk\w*|dismiss\w*|den(?:y|ies|ied|ial)|"
    r"refut\w*|reject\w*|disown\w*|doctored|forged|according)\b",
    re.IGNORECASE,
)


def _asserted(sentence: str, terms: set[str] | None = None) -> bool:
    """True only when no hearsay, denial or debunking cue occurs anywhere in the sentence.

    ``terms`` is accepted for call-site compatibility; the check is deliberately
    sentence-wide (fail closed), because a cue can frame matched content from before
    ("denied that ...") or after ("... are baseless", "... as fabricated").
    """
    return not _HEARSAY.search(sentence or "")


def statement_in_text(statement: str, text: str) -> bool:
    """Same wording: normalised substring, or ≥80% of the statement's content terms within
    one sentence whose negation of those terms matches the statement's."""
    if not statement or not text:
        return False
    needle = normalise_quote(statement).casefold().rstrip(".!? ")
    haystack = normalise_quote(text).casefold()
    if len(needle) >= 12 and needle in haystack and (
        any(needle in sentence and _asserted(sentence, stems(needle)) for sentence in _sentences_of(text))
        or not any(needle in sentence for sentence in _sentences_of(text))  # spans sentences
    ):
        return True
    terms = set(content_terms(statement))
    if len(terms) < 3:
        return False
    matched = stems(statement)
    for sentence in _sentences_of(text):
        if not _asserted(sentence, matched & stems(sentence)):
            continue
        if len(terms & set(content_terms(sentence))) / len(terms) >= 0.8 and numbers_in(statement) <= \
                numbers_in(sentence) and _polarity_matches(
            statement, sentence, matched | stems(sentence),
        ):
            return True
    return False


_DENIAL = re.compile(r"\b(?:denied|denies|deny|disowned?|refuted|refutes)\b", re.IGNORECASE)
_POLARITY_ADJACENT = frozenset({"ever", "any", "anyone", "anything", "still", "yet"})


def _reported_body(statement: str) -> tuple[str, int]:
    """Drop a leading attribution frame ("INEC says (that) ..."); return the body and
    the number of negations carried by the frame ("X denied ..." negates the body)."""
    text = " ".join((statement or "").split())
    match = _ATTRIBUTION_FRAME.match(text)
    if not match:
        return text, 0
    return text[len(match.group("frame")):], len(_DENIAL.findall(match.group("frame")))


def paraphrase_in_text(statement: str, text: str, *, ignore: tuple[str, ...] = ()) -> bool:
    """Bounded semantic equivalence for reported speech (never for direct quotations).

    Deterministic: case and punctuation are ignored, content terms are compared after a
    tiny suffix strip, every content term (at least two) must occur in ONE sentence, every
    date and number must match, and the polarity of the matched clause must match: only
    negation cues bearing on matched terms count, and any other cue in the claim or the
    sentence makes the result uncertain, i.e. not supported. So a paraphrase result is
    only returned with verified polarity.
    """
    body, frame_negations = _reported_body(statement)
    ignored = {_stem(t) for name in ignore for t in content_terms(name)}
    ignored |= {_stem(t) for t in ("say", "said", "says", "state", "announce", *_POLARITY_ADJACENT)}
    terms = stems(body) - ignored
    if len(terms) < 2 or not text:
        return False
    for sentence in _sentences_of(text):
        if terms <= stems(sentence) and _asserted(sentence, terms) and _polarity_matches(body, sentence, terms, frame_negations) \
                and dates_in(body) <= dates_in(sentence) and numbers_in(body) <= numbers_in(sentence):
            return True
    return False


_QUOTED = re.compile(r"[\"“”](.+?)[\"“”]")


def _direct_quotation(claim_text: str, structure: dict | None) -> str | None:
    """The quoted words of a direct quotation, if the claim presents one."""
    match = _QUOTED.search(claim_text or "")
    if match and len(match.group(1).split()) >= 3:
        return match.group(1)
    if (structure or {}).get("attribution") == "direct_quote":
        value = (structure or {}).get("proposition")
        return value if isinstance(value, str) and value.strip() else claim_text
    return None


def attribution_check(
    db: Session, claim: Claim, structure: dict | None, *, now: datetime | None = None,
) -> str | None:
    """Did the named speaker say it? Separate from whether the proposition is true.

    ``statement_found_in_source``: the source has the statement in the same words (for a
    direct quotation: the exact quoted words). ``paraphrase_supported``: reported speech
    whose meaning, not wording, is in the source; never reported as a quotation.
    ``not_found`` otherwise.
    """
    speaker = (structure or {}).get("speaker")
    if not isinstance(speaker, str) or not speaker.strip() or not plausible_speaker(speaker):
        return None
    names, roles = _speaker_identity(speaker)
    if not names:
        return "not_checked"
    now = now or datetime.now(timezone.utc)
    columns = (Source.name, Source.publisher, Document.publisher)
    rows = db.execute(
        select(Document, Source)
        .join(Source, Document.source_id == Source.id)
        .where(
            Document.is_public.is_(True), Document.canonical_url.is_not(None),
            Document.text_content.is_not(None), Source.is_enabled.is_(True),
            Source.approved_at.is_not(None), current_document(now),
            or_(*[column.ilike(f"%{name}%") for name in names for column in columns]),
        )
        .order_by(Document.retrieved_at.desc(), Document.id)
        .limit(50)
    ).all()
    quotation = _direct_quotation(claim.claim_text, structure)
    statements = [s for s in {(structure or {}).get("proposition"), claim.claim_text} if isinstance(s, str)]
    statements += [body for s in statements if (body := _reported_body(s)[0]) != s]
    found = "not_found"
    for document, source in rows:
        provenance = " ".join(v for v in (source.name, source.publisher, document.publisher) if v)
        if not any(contains_term(provenance, name) for name in names):
            continue
        text = document.text_content or ""
        if roles and not all(contains_term(text, role) for role in roles):
            continue
        if quotation is not None:
            needle = normalise_quote(quotation).casefold().strip(" .!?,")
            if len(needle) >= 12 and needle in normalise_quote(text).casefold():
                return "statement_found_in_source"
            continue  # a direct quotation is checked strictly: exact words only
        if any(statement_in_text(statement, text) for statement in statements):
            return "statement_found_in_source"
        if any(paraphrase_in_text(statement, text, ignore=(speaker, *names)) for statement in statements):
            found = "paraphrase_supported"
    return found


# --- orchestration ------------------------------------------------------------------------


@dataclass
class VerificationResult:
    label: VerificationLabel
    category: VerdictCategory
    summary: str
    uncertainty: str | None
    reasons: list[str]
    requires_human_review: bool
    confidence: float | None
    provider: str
    model_name: str
    model_version: str | None
    prompt_version: str
    provider_status: ProviderStatus
    jev_version: str | None = None
    passages: list[JudgedPassage] = field(default_factory=list)
    quotes_verified: int = 0
    quotes_rejected: int = 0
    grounding: Grounding = field(default_factory=Grounding)
    attribution: str | None = None
    structure: dict | None = None
    coverage: str = "none"
    selected_count: int = 0
    model_called: bool = False
    parts: list[PartResult] = field(default_factory=list)
    citation_rejections: dict[str, int] = field(default_factory=dict)
    judge_notes: list[str] = field(default_factory=list)

    def validation(self) -> dict[str, Any]:
        expected = {"support": {VerdictCategory.SUPPORTED},
                    "contradiction": {VerdictCategory.FALSE, VerdictCategory.OUTDATED}}.get(self.grounding.signal)
        if expected is None:
            status = "not_applicable"
        elif "grounding_disagreement" in self.reasons:
            status = "disagrees"
        else:
            status = "agrees" if self.category in expected else "not_applicable"
        return {"quotes_verified": self.quotes_verified, "quotes_rejected": self.quotes_rejected,
                "grounding": status}


def _result(label, category, summary, uncertainty, reasons, *, provider="system", model_name="deterministic",
            model_version=None, prompt_version=PROMPT_VERSION, status=ProviderStatus.SUCCESS, **extra):
    return VerificationResult(
        label=label, category=category, summary=summary, uncertainty=uncertainty, reasons=reasons,
        requires_human_review=label in {VerificationLabel.REVIEW_REQUIRED, VerificationLabel.UNVERIFIED},
        confidence=extra.pop("confidence", None), provider=provider, model_name=model_name,
        model_version=model_version, prompt_version=prompt_version, provider_status=status, **extra,
    )


def _stance_direction(stance: EvidenceStance) -> str:
    return "context" if stance == EvidenceStance.IRRELEVANT else stance.value


def _contexts(passages: list[JudgedPassage]) -> list[EvidenceContext]:
    return [
        EvidenceContext(
            id=p.evidence.evidence_id, excerpt=p.evidence.excerpt[:8_000],
            publisher=p.evidence.publisher[:255], url=p.evidence.url,
            direction=_stance_direction(p.stance), source_type=p.evidence.source_type,
            published_at=p.evidence.published_at, retrieved_at=p.evidence.retrieved_at,
            content_hash=p.evidence.content_hash if p.evidence.content_hash and len(p.evidence.content_hash) == 64 else None,
        )
        for p in passages
    ]


def _judgement_output(raw: Any, request: ClaimJudgementInput) -> ClaimJudgementOutput:
    """Validate any adapter's output; optional judge fields are repaired, never fatal."""
    data = raw.model_dump(mode="json") if isinstance(raw, ClaimJudgementOutput) else raw
    if isinstance(data, dict) and isinstance(data.get("judgement"), dict):
        judgement, notes = coerce_judgement(
            data["judgement"], part_count=len(request.parts),
            allowed_ids={p.evidence_id for p in request.passages},
        )
        data = {**data, "judgement": judgement, "notes": list(dict.fromkeys([*(data.get("notes") or []), *notes]))}
    return ClaimJudgementOutput.model_validate(data)


def _comparable(claim: Claim, structure: dict | None, proposition: str, english: str | None) -> bool:
    """Can claim terms be compared with English evidence text?"""
    language = (claim.claim_language or "").casefold()
    return bool(english) or language in {"", "en", "und"} or proposition.strip() != claim.claim_text.strip()


def document_versions(
    db: Session, selected: list[QAEvidence], *, now: datetime,
) -> dict[uuid.UUID, DocumentVersion]:
    """Stored text and hash of each selected document that is still citable."""
    versions: dict[uuid.UUID, DocumentVersion] = {}
    ids = [item.evidence_id for item in selected]
    if not ids:
        return versions
    rows = db.execute(
        select(Document, Source).join(Source, Document.source_id == Source.id).where(Document.id.in_(ids))
    ).all()
    for document, source in rows:
        # Temporal eligibility was decided by retrieval and the gate (superseded records
        # may legitimately be cited for "outdated"); here only approval and text matter.
        citable = bool(
            document.is_public and document.text_content and source.is_enabled and source.approved_at is not None
        )
        versions[document.id] = DocumentVersion(document.text_content or "", document.content_hash,
                                                document.title, citable)
    return versions


_ATTRIBUTION_LIMITED = {
    VerificationLabel.SUPPORTED, VerificationLabel.PARTIALLY_SUPPORTED, VerificationLabel.MISLEADING_CONTEXT,
}


def limit_by_attribution(decision: Decision, attribution: str | None) -> Decision:
    """A claim that someone said something cannot be shown as true without evidence they said it."""
    if attribution in {"not_found", "not_checked"} and decision.label in _ATTRIBUTION_LIMITED:
        return _review([*decision.reasons, "attribution_unverified"], decision.category)
    return decision


def verify_claim(
    db: Session,
    claim: Claim,
    adapter: Any,
    jev_adapter: Any | None = None,
    *,
    now: datetime | None = None,
) -> VerificationResult:
    now = now or datetime.now(timezone.utc)
    structure = load_structure(db, claim.id)
    proposition = proposition_of(claim, structure)
    impact = assessment_impact(claim.claim_text, claim.topic, claim.impact_level)
    attribution = attribution_check(db, claim, structure, now=now)
    common = {"structure": structure, "attribution": attribution}

    reason = not_fact_checkable(structure, proposition)
    if reason:
        result = _result(
            VerificationLabel.UNVERIFIED, VerdictCategory.NOT_FACT_CHECKABLE,
            "This statement is not a checkable factual claim (opinion, prediction, question or conditional).",
            f"Not fact-checkable: {reason}.", ["not_fact_checkable", reason], **common,
        )
        return _high_impact(result, impact)

    try:
        retrieval = retrieve_for_claim(db, claim, proposition, english=translated_text(db, claim), now=now)
    except RetrievalError as error:
        return _result(
            VerificationLabel.REVIEW_REQUIRED, VerdictCategory.UNVERIFIED,
            "Evidence retrieval was unavailable; human review is required.",
            f"Retrieval failed ({error.code}).", ["retrieval_unavailable"], **common,
        )
    selection = retrieval.selection
    # Every selected passage already passed the gate (eligible); partial history
    # coverage is still evidence, and the validators decide what it establishes.
    selected = list(selection.selected[:MAX_PASSAGES])
    common.update(coverage=selection.coverage, selected_count=len(selected))
    if not selected:
        # No eligible evidence: deterministic, zero model cost, never "false".
        label = VerificationLabel.INSUFFICIENT_EVIDENCE
        reasons = ["insufficient_evidence", *(["conflicting_evidence"] if {
            "contradictory_evidence", "conflicting_fact_values"} & set(selection.reasons) else [])]
        if "conflicting_evidence" in reasons:
            label = VerificationLabel.REVIEW_REQUIRED
        result = _result(
            label, VerdictCategory.CONFLICTING if "conflicting_evidence" in reasons else VerdictCategory.UNVERIFIED,
            "No eligible approved evidence was found for this claim." if label == VerificationLabel.INSUFFICIENT_EVIDENCE
            else "Approved sources conflict on this claim; human review is required.",
            "The evidence gate selected no passage that addresses the claim.", reasons, **common,
        )
        return _high_impact(result, impact)

    negated = is_negated(structure, proposition)
    grounding = ground(retrieval.claim_requests, selection, negated=negated, proposition=proposition)
    common["grounding"] = grounding
    judge = getattr(adapter, "judge", None)
    if judge is None:
        return _by_decision(claim, proposition, adapter, jev_adapter, selected, negated, impact, now, common)

    english = translated_text(db, claim)
    scope_texts = (proposition, english)
    comparable = _comparable(claim, structure, proposition, english)
    scope = ClaimScope.of(*scope_texts, comparable=comparable)
    documents = document_versions(db, selected, now=now)
    parts = split_claim(proposition) if not negated or _NEGATION.search(proposition) else []
    parts = parts if len(parts) >= 2 else []
    request = ClaimJudgementInput(
        claim_id=claim.id, proposition=proposition, original_claim=claim.claim_text[:20_000],
        speaker=(structure or {}).get("speaker") if isinstance((structure or {}).get("speaker"), str) else None,
        negated=negated,
        passages=[JudgementPassage(evidence_id=item.evidence_id, title=(item.title or "")[:1_000] or None,
                                   publisher=item.publisher, published_at=item.published_at,
                                   text=item.excerpt[:8_000]) for item in selected],
        parts=[part.text[:4_000] for part in parts],
    )
    try:
        output = _judgement_output(judge(request), request)
    except Exception as error:  # noqa: BLE001 - provider boundary
        logger.warning("claim judgement provider failed: %s", type(error).__name__)
        output = ClaimJudgementOutput(provider=getattr(adapter, "provider", "unknown"), model_name="unavailable",
                                      prompt_version=PROMPT_VERSION, provider_status=ProviderStatus.FALLBACK)
    meta = {"provider": output.provider, "model_name": output.model_name, "model_version": output.model_version,
            "prompt_version": output.prompt_version, "status": output.provider_status, "model_called": True,
            "judge_notes": list(output.notes)}
    passages_default = [JudgedPassage(item, EvidenceStance.CONTEXT, None, EvidenceStance.CONTEXT) for item in selected]
    part_kwargs = {"now": now, "scope_texts": (english,), "comparable": comparable, "documents": documents}
    if output.provider_status == ProviderStatus.FALLBACK or output.judgement is None:
        # Part grounding is still shown to reviewers; it never becomes a verdict here.
        return _high_impact(_result(
            VerificationLabel.REVIEW_REQUIRED, VerdictCategory.UNVERIFIED,
            "Automated assessment unavailable; human review is required.",
            output.error or "Provider unavailable or returned an invalid judgement.",
            ["provider_unavailable"], passages=passages_default,
            parts=assess_parts(parts, None, selected, **part_kwargs) if parts else [], **meta, **common,
        ), impact)
    validated = validate_judgement(output.judgement, selected, scope=scope, documents=documents)
    part_results = assess_parts(parts, output.judgement, selected, **part_kwargs) if parts else []
    decision = decide(
        judgement=output.judgement, validated=validated, grounding=grounding, negated=negated,
        asserted_dates=claim_dates(proposition, structure), asserted_numbers=numbers_in(proposition),
    )
    if part_results and not validated.out_of_set:
        decision = merge_with_parts(decision, part_results, output.judgement)
    decision = limit_by_attribution(decision, attribution)
    if output.provider_status == ProviderStatus.MOCK:
        decision = Decision(VerificationLabel.REVIEW_REQUIRED, decision.category, decision.reasons + ["mock_provider"],
                            "Mock assessment requires human review.", "No live evidence assessment was performed.")
    result = _result(
        decision.label, decision.category, decision.summary, decision.uncertainty, decision.reasons,
        confidence=decision.confidence, passages=validated.passages, quotes_verified=validated.quotes_verified,
        quotes_rejected=validated.quotes_rejected, parts=part_results,
        citation_rejections=validated.rejections, **meta, **common,
    )
    primary_label = result.label
    result = _high_impact(result, impact)
    if jev_adapter is not None and output.provider_status == ProviderStatus.SUCCESS:
        result = _jev(result, primary_label, claim, jev_adapter, validated.passages, impact)
    return result


def _high_impact(result: VerificationResult, impact: str) -> VerificationResult:
    """High-impact electoral claims always go to a human (category is kept for reviewers)."""
    if impact not in {"high", "critical"}:
        return result
    result.reasons.append("high_impact")
    if result.label in {VerificationLabel.REVIEW_REQUIRED, VerificationLabel.UNVERIFIED}:
        result.requires_human_review = True
        return result
    result.label = VerificationLabel.REVIEW_REQUIRED
    result.requires_human_review = True
    result.summary = "High-impact electoral claims require human review."
    result.uncertainty = "Automated output is advisory only for high-impact claims."
    result.confidence = None
    return result


def _assessment_output(result: VerificationResult) -> ClaimAssessmentOutput:
    return ClaimAssessmentOutput(
        decision=result.label, summary=result.summary[:4_000] or "-", uncertainty=(result.uncertainty or None),
        evidence_ids=list(dict.fromkeys(
            [p.evidence.evidence_id for p in result.passages if p.quote]
            + [part.evidence_id for part in result.parts if part.evidence_id and part.quote])),
        requires_human_review=result.requires_human_review, confidence=result.confidence,
        provider=result.provider[:64], model_name=result.model_name[:128], model_version=result.model_version,
        prompt_version=result.prompt_version, provider_status=result.provider_status,
    )


def _jev(result, primary_label, claim, jev_adapter, passages, impact):
    request = ClaimAssessmentInput(
        claim_id=claim.id, claim_text=claim.claim_text, language=claim.claim_language,
        context_documents=_contexts(passages), impact_level=impact, evidence_sufficient=True,
    )
    advised = apply_jev_advisory(request, _assessment_output(result), primary_label, jev_adapter)
    result.jev_version = advised.jev_version
    if advised.decision != result.label:
        result.label = advised.decision
        result.requires_human_review = True
        result.summary = advised.summary
        result.uncertainty = advised.uncertainty
        result.confidence = None
        result.reasons.append("provider_disagreement")
    return result


def check_decision(label, cited: list[QAEvidence], grounding: Grounding, proposition: str, structure,
                   *, negated: bool, parts: int, attribution: str | None) -> list[str]:
    """Why a verdict from a judge that returns no quotes (JEV) needs a person.

    These are the checks in ``decide`` that work without a quote. They can only
    send a verdict to review; they never change one verdict into another.
    """
    if label not in _DEFINITIVE:
        return []
    agrees = {"support": {VerificationLabel.SUPPORTED},
              "contradiction": {VerificationLabel.CONTRADICTED, VerificationLabel.OUTDATED}}
    reasons = []
    if grounding.signal in agrees and label not in agrees[grounding.signal]:
        reasons.append("grounding_disagreement")
    if parts >= 2:
        reasons.append("compound_claim")
    if label == VerificationLabel.SUPPORTED and grounding.signal != "support":
        text = " ".join(f"{item.title or ''} {item.excerpt}" for item in cited)
        if claim_dates(proposition, structure) - dates_in(text):
            reasons.append("date_not_in_evidence")
        if numbers_in(proposition) - numbers_in(text):
            reasons.append("number_mismatch")
        if negated:
            reasons.append("negation_unverified")
    if attribution in {"not_found", "not_checked"} and label in _ATTRIBUTION_LIMITED:
        reasons.append("attribution_unverified")
    return reasons


def _by_decision(claim, proposition, adapter, jev_adapter, selected, negated, impact, now, common) -> VerificationResult:
    """Adapters that return a decision without quotes. JEV, the production judge, is one."""
    passages = [JudgedPassage(item, EvidenceStance.CONTEXT, None, EvidenceStance.CONTEXT) for item in selected]
    request = ClaimAssessmentInput(
        claim_id=claim.id, claim_text=proposition, language=claim.claim_language,
        context_documents=_contexts(passages), impact_level=impact, evidence_sufficient=True,
    )
    output = assess_claim(request, adapter, jev_adapter)
    parts = split_claim(proposition)
    part_results = assess_parts(parts, None, selected, now=now) if len(parts) >= 2 else []
    reasons = check_decision(
        output.decision, [item for item in selected if item.evidence_id in set(output.evidence_ids)],
        common["grounding"], proposition, common["structure"], negated=negated, parts=len(parts),
        attribution=common["attribution"],
    )
    if reasons:
        held = _review(reasons, _LABEL_CATEGORY[output.decision])
        return _result(
            held.label, held.category, held.summary, held.uncertainty, held.reasons,
            provider=output.provider, model_name=output.model_name, model_version=output.model_version,
            prompt_version=output.prompt_version, status=output.provider_status,
            jev_version=output.jev_version, passages=passages, parts=part_results, model_called=True, **common,
        )
    category = _LABEL_CATEGORY.get(output.decision, VerdictCategory.UNVERIFIED)
    return _result(
        output.decision, category, output.summary, output.uncertainty,
        [] if output.decision in _DEFINITIVE else ["review_required"] if output.requires_human_review else [],
        provider=output.provider, model_name=output.model_name, model_version=output.model_version,
        prompt_version=output.prompt_version, status=output.provider_status, confidence=output.confidence,
        jev_version=output.jev_version, passages=passages, parts=part_results, model_called=True, **common,
    )


# --- persistence --------------------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def persist_verification(db: Session, claim: Claim, result: VerificationResult) -> Assessment:
    """Record evidence stances/quotes, the assessment and a private verification event."""
    evidence_payload = []
    for rank, passage in enumerate(result.passages):
        item = passage.evidence
        document = db.get(Document, item.evidence_id)
        if document is None or not document.content_hash or not document.canonical_url:
            continue
        source = db.get(Source, document.source_id)
        direction = _stance_direction(passage.stance)
        excerpt = passage.quote or item.excerpt[:1_600]
        record = db.scalar(select(EvidenceItem).where(
            EvidenceItem.claim_id == claim.id, EvidenceItem.document_id == document.id,
            EvidenceItem.content_hash == document.content_hash,
        ))
        if record is None:
            record = EvidenceItem(
                claim_id=claim.id, document_id=document.id, url=document.canonical_url,
                publisher=(document.publisher or (source.publisher if source else None) or item.publisher)[:255],
                source_type=(source.source_type if source else item.source_type or "official")[:32],
                published_at=document.published_at, retrieved_at=document.retrieved_at,
                relevant_excerpt=excerpt, evidence_direction=direction,
                relevance_score=round(1.0 / (1 + rank), 6), content_hash=document.content_hash,
            )
            db.add(record)
        else:
            record.evidence_direction = direction
            record.relevant_excerpt = excerpt
            record.relevance_score = round(1.0 / (1 + rank), 6)
        db.flush()
        evidence_payload.append({
            "evidence_item_id": str(record.id), "document_id": str(document.id),
            "title": document.title or item.title, "source_url": document.canonical_url,
            "publisher": record.publisher, "stance": direction, "proposed_stance": passage.proposed_stance.value,
            "quote": passage.quote, "quote_rejected": passage.quote_rejected,
            "citation_check": passage.rejection,
            "excerpt": item.excerpt[:1_600],
            "retrieved_at": _iso(document.retrieved_at), "published_at": _iso(document.published_at),
        })
    item_ids = {entry["document_id"]: entry["evidence_item_id"] for entry in evidence_payload}
    parts_payload = [
        {**part.to_dict(), "evidence_item_id": item_ids.get(str(part.evidence_id)) if part.evidence_id else None}
        for part in result.parts
    ]
    version = (db.scalar(select(func.max(Assessment.version)).where(Assessment.claim_id == claim.id)) or 0) + 1
    quoted = sum(1 for p in result.passages if p.quote)
    record = Assessment(
        claim_id=claim.id, version=version, label=result.label.value, confidence=result.confidence,
        summary=result.summary, reasoning_summary=None, uncertainty=result.uncertainty,
        evidence_coverage=(f"{quoted}/{result.selected_count} selected evidence passages with verified quotes; "
                           f"selection coverage {result.coverage}"),
        model_provider=result.provider[:64], model_name=result.model_name[:128],
        model_version=result.model_version, prompt_version=result.prompt_version[:64],
        jev_version=result.jev_version,
        status="awaiting_review" if result.requires_human_review else "assessed",
    )
    db.add(record)
    db.flush()
    db.add(AuditEvent(
        actor_type="system", event_type=VERIFICATION_EVENT, entity_type="claim", entity_id=claim.id,
        correlation_id=str(record.id),
        event_payload_json={
            "version": 1, "assessment_id": str(record.id), "prompt_version": result.prompt_version,
            "label": result.label.value, "verdict_category": result.category.value,
            "reasons": list(dict.fromkeys(result.reasons)), "validation": result.validation(),
            "grounding": result.grounding.to_dict(), "attribution_check": result.attribution,
            "coverage": result.coverage, "selected_count": result.selected_count,
            "model_called": result.model_called, "evidence": evidence_payload, "parts": parts_payload,
            "citations_rejected": dict(result.citation_rejections), "judge_notes": list(result.judge_notes),
        },
    ))
    db.commit()
    return record
