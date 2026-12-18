"""Retrieval service producing QAEvidence from approved sources and published reports."""

from __future__ import annotations

import logging
import re
from bisect import bisect_left, bisect_right
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import and_, cast, func, literal, literal_column, or_, select, text, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased
from pgvector.sqlalchemy import Vector

from app.core.config import get_settings
from app.db.models import (
    Assessment, Claim, Document, DocumentPassage, DocumentSupersession, EvidenceItem, Report, ReportVersion, Source,
)
from app.services.bm25 import rank_documents
from app.services.passages import passage_context
from app.services.retrieval_fusion import rrf_fuse
from app.modules.ai.qa_schemas import QAEvidence, RetrievalQuery, RetrievalRequest
from app.modules.ai.source_steps import numbered_steps
from app.services.temporal_eligibility import correction_flags, current_document, known_version
from app.services.fact_grounding import (
    document_change_notice,
    document_change_notices,
    document_notices_by_kind,
)
from app.services.query_analysis import QueryAnalysis, analyze_question
from app.services.source_authority import authority_weight, classify_source
from app.services.text_terms import (
    without_countdown,
    STOPWORDS as _STOPWORDS,
    content_terms as _content_terms,
    tokens as _tokens,
)

logger = logging.getLogger(__name__)

FTS_VECTOR_SQL = ("setweight(to_tsvector('simple'::regconfig, coalesce(documents.title, '')), 'A') || "
                  "setweight(to_tsvector('simple'::regconfig, coalesce(documents.text_content, '')), 'B')")

_VALID_LANGS = {"en", "pcm", "ha", "yo", "ig"}

# Every retrieval error the backend deliberately exposes to the API layer.
RETRIEVAL_ERROR_CODES: tuple[str, ...] = ("RETRIEVAL_TIMEOUT", "RETRIEVAL_UNAVAILABLE")


class RetrievalError(RuntimeError):
    """Base class for sanitized retrieval failures.

    Only safe classification metadata (exception class names, SQLSTATE, stage,
    retryability) may be attached; the original exception is preserved as
    ``__cause__`` and its message/SQL text is never logged.
    """

    code = "RETRIEVAL_UNAVAILABLE"

    def __init__(self, message: str, *, error_type: str | None = None,
                 cause_type: str | None = None, orig_type: str | None = None,
                 sqlstate: str | None = None, stage: str | None = None,
                 retryable: bool | None = None):
        super().__init__(message)
        self.error_type = error_type
        self.cause_type = cause_type
        self.orig_type = orig_type
        self.sqlstate = sqlstate
        self.stage = stage
        self.retryable = retryable

    def safe_metadata(self) -> dict:
        return {key: value for key, value in {
            "error_type": self.error_type,
            "cause_type": self.cause_type,
            "orig_type": self.orig_type,
            "sqlstate": self.sqlstate,
            "stage": self.stage,
            "retryable": self.retryable,
        }.items() if value is not None}


class RetrievalTimeout(RetrievalError):
    code = "RETRIEVAL_TIMEOUT"


class RetrievalUnavailable(RetrievalError):
    code = "RETRIEVAL_UNAVAILABLE"


def _query_terms(
    queries: list[RetrievalQuery],
    *,
    analysis: QueryAnalysis | None = None,
    limit: int = 16,
) -> list[str]:
    """English/model-rewrite terms first, then original-language terms.

    Query-analysis terms are included first so explicit years, election types,
    states and requirement terms are not lost to generic model rewrites.
    """
    english: list[str] = list(analysis.content_terms) if analysis else []
    other: list[str] = []
    ordered = sorted(queries, key=lambda q: 0 if q.language == "en" else 1)
    for query in ordered:
        bucket = english if query.language == "en" else other
        for token in _tokens(query.text):
            if token in _STOPWORDS:
                continue
            bucket.append(token)
    return list(dict.fromkeys(english + other))[:limit]


def _safe_terms(queries: list[str], limit: int = 16) -> list[str]:
    """Compatibility wrapper for callers that only have question text."""
    wrapped = [
        RetrievalQuery(text=value, language="en", origin="original_question")
        for value in queries
    ]
    return _query_terms(wrapped, limit=limit)


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _timestamp(value: datetime | None) -> float:
    aware = _ensure_aware(value)
    return aware.timestamp() if aware else 0.0


def _safe_http_url(url: str | None, default_path: str) -> str:
    if url:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc:
            return url
    # Cite our own public API, not an unrelated domain. The report route returns
    # the published, hash-verifiable version so a reader can inspect the source.
    from app.core.config import get_settings

    base = get_settings().public_api_base_url.rstrip("/")
    return f"{base}/api/v1{default_path}"


def _excerpt(text: str | None, terms: list[str], max_chars: int = 1600,
             entities: tuple[str, ...] = (), title: str | None = None) -> str:
    if not text:
        return "Official verified electoral reference document."
    cleaned = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", without_countdown(text)).strip()
    if not cleaned:
        return "Official verified electoral reference document."
    lowered = cleaned.casefold()
    found = [lowered.find(term) for term in terms if lowered.find(term) >= 0]
    start = max(0, min(found) - 100) if found else 0
    excerpt = cleaned[start:start + max_chars].strip()
    if not found or len(cleaned) <= start + max_chars:
        return excerpt or cleaned[:max_chars]
    # Long text: the first match can sit far from the passage that answers the
    # question. Keep a shortened leading window and add the later sentences that
    # match the most distinct query terms, within the same character budget.
    windowed = _windowed_excerpt(cleaned, terms, start, max_chars, entities) or excerpt
    # A change or scope notice anywhere in the text must reach the gate even when it
    # shares no query terms; it takes priority over relevance. It is skipped only when
    # the gate, which reads title + excerpt, already sees a notice that rejects alone:
    # a withdrawal, postponement, draft/mock or scope notice in the title ("... MOCK
    # ACCREDITATION EXERCISE") or in the body shown. An edition label ("UPDATED",
    # "FINAL", "revised") covers only another edition label: the list check reads an
    # "UPDATED LIST" title as the current version, so it never hides "postponed
    # indefinitely". A "not", "if" or "?" in the body hides no real notice.
    shown = {*document_notices_by_kind(windowed), *document_notices_by_kind(title or "")}
    if shown - {"edition"}:
        return windowed
    notice = _change_notice(cleaned, shown)
    # A bare uncertainty cue elsewhere is attached only when nothing is shown at all.
    if not notice and not shown and not document_change_notice(windowed, uncertain=True):
        notice = _uncertain_notice(cleaned)
    if not notice:
        return windowed
    budget = max_chars - len(notice) - len(_PASSAGE_BREAK)
    body = (_windowed_excerpt(cleaned, terms, start, budget, entities)
            or _to_sentence(cleaned[start:start + budget]))
    return (body + _PASSAGE_BREAK + notice) if body else notice


_ENGLISH = frozenset("the and of to your for will with from this that have been shall their which".split())


def _detected_english(text: str | None) -> str | None:
    """"en" for a page whose language was never recorded but is plainly English.

    Without a language, the check for an added or dropped "not" is skipped.
    """
    words = re.findall(r"[a-z]+", (text or "")[:20_000].casefold())
    common = [word for word in words if word in _ENGLISH]
    # Tables and lists hold few such words. "the" and "of" do not occur in Hausa,
    # Yoruba or Igbo text.
    plain = len(set(common)) >= 3 and {"the", "of"}.intersection(common)
    return "en" if plain and len(common) >= len(words) * 0.04 else None


_PASSAGE_BREAK = "\n…\n"  # a sentence of its own: no reference crosses passages
_MAX_PASSAGE = 400
_MAX_PASSAGES = 2


_MAX_NOTICE = 300


def _to_sentence(text: str) -> str:
    cut = max(text.rfind(". "), text.rfind("? "), text.rfind("! "))
    return (text[:cut + 1] if cut > 0 else text).strip()


def _notice_sentence(cleaned: str, marker: re.Match) -> str:
    """The sentence holding ``marker``, capped around it."""
    units = _units(cleaned)
    i = bisect_right([a for a, _ in units], marker.start()) - 1
    a, b = units[max(i, 0)]
    sentence, at = cleaned[a:b], marker.start() - a
    begin = 0 if len(sentence) <= _MAX_NOTICE else max(0, at - _MAX_NOTICE // 2)
    return sentence[begin:begin + _MAX_NOTICE].strip().lstrip("\"'”’ ")


def _change_notice(cleaned: str, shown: set[str] | frozenset[str] = frozenset()) -> str:
    """The first sentence announcing a change to, or a limit on, the document whose
    kind is not in ``shown``. A context noun that only closes an organisation's name
    ("... Congress") is no notice."""
    found = [m for kind, m in document_notices_by_kind(cleaned).items() if kind not in shown]
    return _notice_sentence(cleaned, min(found, key=lambda m: m.start())) if found else ""


def _uncertain_notice(cleaned: str) -> str:
    """The first sentence with an uncertainty cue ("could", "unconfirmed" ...)."""
    _, cue = document_change_notices(cleaned)
    return _notice_sentence(cleaned, cue) if cue else ""


# Title and address abbreviations whose full stop does not end a sentence. Splitting
# there cut directory records ("National Chairman Hon." | "<name> ...") apart.
_ABBREVIATIONS = frozenset({
    "mr", "mrs", "ms", "dr", "prof", "hon", "sen", "barr", "bar", "engr", "arc", "amb", "alh",
    "com", "comr", "rev", "gen", "col", "capt", "lt", "maj", "brig", "gov", "rtd", "chf", "jr",
    "sr", "st", "no", "nos", "pharm", "arch", "surv", "pst", "mal", "jan", "feb", "mar", "apr",
    "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "vs", "approx",
})
_BOUNDARY = re.compile(r"[.!?]+[\"'”’)\]]*(?=\s|$)")
_MAX_ANCHORS = 256


def _units(cleaned: str) -> list[tuple[int, int]]:
    """Sentence spans that end only at real sentence ends.

    A full stop ends a sentence only when whitespace (or the end) follows it and it
    does not close an initial or a title/address abbreviation (closing quotes and
    brackets stay with their sentence). Decimals ("9.00am"), initials ("E. Usman")
    and titles ("Hon. <name>") therefore stay inside the record they belong to.
    """
    spans: list[tuple[int, int]] = []
    begin = 0
    for m in _BOUNDARY.finditer(cleaned):
        if m[0].rstrip("\"'”’)]") == ".":
            word = re.search(r"(\w+)$", cleaned[max(begin, m.start() - 12):m.start()])
            token = word[1] if word else ""
            if (len(token) == 1 and token.isupper()) or token.casefold() in _ABBREVIATIONS:
                continue
        spans.append((begin, m.end()))
        begin = m.end()
    if cleaned[begin:].strip():
        spans.append((begin, len(cleaned)))
    return spans


def _term_patterns(terms: list[str]) -> dict[str, re.Pattern]:
    """A term matches at the start of a word: ``pvc`` finds "PVCs", but ``stand``
    does not find "outstanding" and ``lp`` does not find "help"."""
    return {term: re.compile(rf"\b{re.escape(term)}") for term in dict.fromkeys(terms) if term}


def _term_weights(lowered: str, terms: list[str]) -> dict[re.Pattern, float]:
    """Within-document specificity: a term repeated in every record (``national``,
    ``chairman``) weighs little; a name or acronym that occurs once weighs 1."""
    counts = {rx: len(rx.findall(lowered)) for rx in _term_patterns(terms).values()}
    return {rx: 1.0 / count for rx, count in counts.items() if count}


def _scored_passages(cleaned: str, weights: dict[re.Pattern, float], units: list[tuple[int, int]]) -> list[tuple]:
    """``(weighted score, distinct terms, start, end, off-centre)`` for every passage.

    A sentence up to ``_MAX_PASSAGE`` characters is a passage of its own. A longer
    span (a flattened table, card list or directory with no sentence ends) is read
    as windows of ``_MAX_PASSAGE`` characters centred on each query-term hit, so a
    row or record anywhere in a long document stays discoverable together with the
    words on both sides of the hit (its label, entity and value).
    """
    lowered = cleaned.casefold()
    hits = {rx: [m.start() for m in rx.finditer(lowered)] for rx in weights}
    out: list[tuple] = []

    def first(rx: re.Pattern, a: int, b: int) -> int | None:
        at = hits[rx][i] if (i := bisect_left(hits[rx], a)) < len(hits[rx]) else None
        return at if at is not None and at < b else None

    def score(a: int, b: int) -> None:
        found = [(w, at) for rx, w in weights.items() if (at := first(rx, a, b)) is not None]
        # Among equal windows, prefer the one whose matches sit in its middle, so a
        # record is not shown cut off at the window's edge.
        spread = (min(i for _, i in found) + max(i for _, i in found)) / 2 if found else (a + b) / 2
        out.append((sum(w for w, _ in found), len(found), a, b, abs((a + b) / 2 - spread)))

    half = _MAX_PASSAGE // 2
    for a, b in units:
        if b - a <= _MAX_PASSAGE:
            score(a, b)
            continue
        anchors = sorted({at - a for positions in hits.values()
                          for at in positions[bisect_left(positions, a):bisect_left(positions, b)]})[:_MAX_ANCHORS]
        for offset in anchors:
            ws = max(a, min(a + offset - half, b - _MAX_PASSAGE))
            we = min(b, ws + _MAX_PASSAGE)
            if ws > a and (space := cleaned.find(" ", ws, a + offset)) >= 0:
                ws = space + 1  # start and end on word boundaries
            if we < b and (space := cleaned.rfind(" ", a + offset, we)) > ws:
                we = space
            score(ws, we)
    return list(dict.fromkeys(out))


def _windowed_excerpt(cleaned: str, terms: list[str], start: int, max_chars: int,
                      entities: tuple[str, ...] = ()) -> str:
    lead_end = start + max_chars
    lowered = cleaned.casefold()
    units = _units(cleaned)
    scored = _scored_passages(cleaned, _term_weights(lowered, terms), units)
    # Passages wholly inside the lead window are shown already; one that crosses its
    # end would be cut off, so it competes with the later passages.
    shown = [p for p in scored if start < p[3] <= lead_end]
    best_n = max((p[1] for p in shown), default=0)
    later = [p for p in scored if p[3] > lead_end and p[2] >= start]
    picks: list[tuple[tuple, str]] = []
    # 1. An entity the question names (party, state, person) that the lead window
    #    does not show is shown through its best passage, so the gate judges the
    #    record that names it rather than an excerpt that never mentions it.
    for entity in dict.fromkeys(e.casefold() for e in entities if e):
        named = re.compile(rf"\b{re.escape(entity)}\b")
        # Shown only if it is far enough from the window's end to keep its record
        # when later passages shorten the lead.
        if named.search(lowered, start, lead_end - _MAX_PASSAGE):
            continue
        holding = [(p, m.start()) for p in scored if p[1] and p[2] >= start and p[3] > lead_end - _MAX_PASSAGE
                   and (m := named.search(lowered, p[2], p[3]))]
        if holding:
            hit = min(holding, key=lambda h: (-h[0][0], -h[0][1], abs((h[0][2] + h[0][3]) / 2 - h[1])))[0]
            picks.append((hit, "entity"))
    # 2. The later passages matching the most distinct terms (two at least, and no
    #    fewer than anything shown); among equals the most specific come first.
    broad = [p for p in later if p[1] >= max(2, best_n)]
    top_n = max((p[1] for p in broad), default=0)
    picks.extend((p, "broad") for p in sorted(broad, key=lambda p: (-p[0], p[4], p[2])) if p[1] == top_n)
    for _ in range(3):
        built, blocked = _assemble(cleaned, scored, units, start, max_chars, picks)
        if not blocked:
            return built
        picks = [pick for pick in picks if pick not in blocked]
    return ""


def _assemble(cleaned: str, scored, units, start: int, max_chars: int, picks):
    """Lead text plus up to ``_MAX_PASSAGES`` non-overlapping picks, and the picks
    that would displace lead text at least as relevant as themselves."""
    chosen: list = []
    for pick in picks:
        p = pick[0]
        if len(chosen) < _MAX_PASSAGES and all(p[3] <= c[0][2] or p[2] >= c[0][3] for c in chosen):
            chosen.append(pick)
    if not chosen:
        return "", []
    chosen.sort(key=lambda pick: pick[0][2])
    passages = [cleaned[p[2]:p[3]].strip().lstrip("\"'”’ ") for p, _ in chosen]
    budget = max_chars - sum(len(p) + len(_PASSAGE_BREAK) for p in passages)
    lead_stop = min(start + max(budget, 0), chosen[0][0][2])  # the lead never repeats a passage
    ends = [b for a, b in units if start < b <= lead_stop]
    lead = cleaned[start:max(ends) if ends else lead_stop].strip()
    dropped = [p for p in scored if p[3] > start + len(lead) and p[2] < start + max_chars and p[1]]
    # Never drop leading text that is as relevant as what replaces it.
    blocked = [(p, kind) for p, kind in chosen if kind == "broad" and any(d[1] >= p[1] for d in dropped)]
    text = _PASSAGE_BREAK.join(([lead] if lead else []) + passages)[:max_chars]
    return text, blocked


def _text_score(value: str | None, terms: list[str]) -> int:
    if not value:
        return 0
    values = set(_content_terms(value))
    return sum(1 for term in terms if term in values)


def _document_score(
    document: Document,
    source: Source,
    terms: list[str],
    analysis: QueryAnalysis | None,
    *,
    pg_rank: float = 0.0,
) -> float:
    title_score = _text_score(document.title, terms)
    body_score = _text_score(document.text_content, terms)
    authority = classify_source(
        kind="official_source",
        source_type=source.source_type,
        source_name=source.name,
        publisher=document.publisher or source.publisher,
        title=document.title,
        url=document.canonical_url,
    )
    authority_score = authority_weight(
        authority,
        intent=analysis.intent if analysis else None,
        requested_facts=set(analysis.core_facts) if analysis else None,
    )
    return 2.0 * title_score + body_score + authority_score + 3.0 * pg_rank


def _eligible_document_base(analysis: QueryAnalysis):
    """Build the shared eligibility query for lexical and vector retrieval."""
    clock = analysis.clock
    historical_year = analysis.asks_about_past_year
    obsolete, withdrawn, future, hold = correction_flags(clock.known_at, clock.valid_at)
    # Approving a newer version of the same web page replaces the older one, which is
    # kept for questions about history.
    newer = aliased(Document)
    replaced = and_(Document.series_key.like("url-sha256:%"), select(newer.id).where(
        newer.source_id == Document.source_id, newer.series_key == Document.series_key,
        newer.version_number > Document.version_number, newer.is_public.is_(True),
        newer.reviewed_by.is_not(None), newer.reviewed_at <= clock.known_at,
        or_(newer.effective_from.is_(None), newer.effective_from <= clock.valid_at),
    ).exists())
    base = (
        select(Document, Source, or_(obsolete, replaced).label("obsolete"))
        .join(Source, Document.source_id == Source.id)
        .where(Document.is_public.is_(True), Document.canonical_url.is_not(None),
               Document.text_content.is_not(None), Source.is_enabled.is_(True),
               Source.approved_at <= clock.known_at, known_version(clock.known_at), ~hold)
    )
    if clock.mode == "withdrawn":
        base = base.where(withdrawn)
    else:
        base = base.where(~withdrawn)
    if analysis.requires_history or clock.mode == "previous":
        base = base.where(~future, or_(Document.effective_from.is_(None), Document.effective_from <= clock.valid_at))
    if clock.mode == "future":
        base = base.where(Document.effective_from > clock.valid_at, ~obsolete)
    elif not (analysis.requires_history or historical_year or clock.mode in ("known", "previous", "withdrawn")):
        base = base.where(~future, or_(Document.effective_from.is_(None), Document.effective_from <= clock.valid_at),
                          or_(Document.effective_until.is_(None), Document.effective_until > clock.valid_at))
    if clock.mode == "valid":
        base = base.where(Document.effective_from.is_not(None), ~obsolete)
    if clock.mode == "revised":
        base = base.where(Document.replacement_only.is_(True), ~obsolete)
    if clock.mode == "previous":
        base = base.where(obsolete)
    return base, clock, historical_year


def _vector_passages(
    db: Session,
    analysis: QueryAnalysis,
    query_embedding: list[float] | None,
    *,
    limit: int,
) -> list[tuple[uuid.UUID, str]]:
    """Each eligible document's closest chunk, closest document first."""
    if not query_embedding:
        return []
    settings = get_settings()
    base, _clock, _historical = _eligible_document_base(analysis)
    eligible_ids = base.with_only_columns(Document.id)
    vector = DocumentPassage.embedding
    dimensions = getattr(vector.type, "dimensions", 1024)
    query_vector = cast(
        literal(query_embedding, type_=Vector(dimensions)), Vector(dimensions)
    )
    distance = vector.cosine_distance(query_vector).label("distance")
    place = func.row_number().over(
        partition_by=DocumentPassage.document_id, order_by=(distance, DocumentPassage.ordinal),
    ).label("place")
    closest = (
        select(DocumentPassage.document_id, DocumentPassage.text, distance, place)
        .where(
            DocumentPassage.document_id.in_(eligible_ids),
            DocumentPassage.embedding.is_not(None),
            # Vectors from another model or format cannot be compared.
            DocumentPassage.embedding_model == settings.embedding_model,
            DocumentPassage.embedding_version == settings.embedding_version,
        )
        .subquery()
    )
    statement = (
        select(closest.c.document_id, closest.c.text)
        .where(closest.c.place == 1)
        .order_by(closest.c.distance, closest.c.document_id)
        .limit(max(1, limit))
    )
    return [(row[0], row[1]) for row in db.execute(statement).all()]


def _with_chunks(excerpt: str, chunks: list[str]) -> str:
    """Add the best-matching chunks that the excerpt does not already show."""
    for chunk in chunks:
        chunk = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", without_countdown(chunk)).strip()
        if chunk and chunk not in excerpt:
            excerpt += _PASSAGE_BREAK + chunk
    return excerpt


def _documents(
    db: Session,
    *,
    is_pg: bool,
    terms: list[str],
    analysis: QueryAnalysis,
    candidate_limit: int,
    query_embedding: list[float] | None = None,
    hybrid: bool = False,
    best_chunks: dict[uuid.UUID, list[str]] | None = None,
) -> list[tuple[Document, Source, bool]]:
    clock = analysis.clock
    historical_year = analysis.asks_about_past_year
    base, _clock, _historical = _eligible_document_base(analysis)
    if not terms:
        return db.execute(base.order_by(Document.retrieved_at.desc(), Document.id).limit(candidate_limit)).all()

    if is_pg:
        vector = literal_column(FTS_VECTOR_SQL)
        tsq = func.to_tsquery(literal_column("'simple'::regconfig"), " | ".join(terms))
        rank = func.ts_rank_cd(vector, tsq).label("relevance")
        statement = (
            base.add_columns(rank).where(vector.op("@@")(tsq))
            .order_by(rank.desc(), Document.retrieved_at.desc(), Document.id)
            .limit(max(candidate_limit * 4, 64))
        )
        candidates = db.execute(statement).all()
        phrase_rows = candidates
    else:
        clauses = [
            or_(
                Document.title.ilike(f"%{term}%"),
                Document.text_content.ilike(f"%{term}%"),
            )
            for term in terms
        ]
        rows = db.execute(
            base.where(or_(*clauses))
            .order_by(Document.retrieved_at.desc(), Document.id)
            .limit(max(candidate_limit * 8, 128))
        ).all()
        phrase_rows = [(document, source, obsolete, 0.0) for document, source, obsolete in rows]
    allow_historical = analysis.requires_history or historical_year or clock.mode in ("previous", "withdrawn")

    def rank_key(row, fused: dict[uuid.UUID, float] | None = None):
        base_key = (
            row[2] and not allow_historical,
            -_document_score(row[0], row[1], terms, analysis, pg_rank=row[3]),
            -_timestamp(row[0].retrieved_at),
            str(row[0].id),
        )
        if fused is None:
            return base_key
        return (row[2] and not allow_historical, -fused.get(row[0].id, 0.0), *base_key[1:])

    ranked = sorted(phrase_rows, key=rank_key)

    vector_rows: list[tuple[uuid.UUID, str]] = []
    if query_embedding and is_pg:
        try:
            # A savepoint keeps the transaction usable if the vector query fails.
            with db.begin_nested():
                vector_rows = _vector_passages(
                    db, analysis, query_embedding,
                    limit=max(candidate_limit * 2, 32),
                )
        except Exception as exc:  # noqa: BLE001 - a failed vector query falls back to word search
            logger.warning(
                "qa.retrieval.vector_failed",
                extra={"qa": {"error_type": type(exc).__name__}},
            )
            vector_rows = []

    if hybrid or vector_rows:
        # Semantic-only candidates come through the same eligibility query as word
        # search. BM25 and semantic ranks are then fused with RRF. The lexical score
        # breaks ties, and the deterministic gate still decides what reaches the model.
        by_id = {row[0].id: row for row in ranked}
        missing = [document_id for document_id, _ in vector_rows if document_id not in by_id]
        if missing:
            for document, source, obsolete in db.execute(
                base.where(Document.id.in_(missing)).order_by(Document.id)
            ).all():
                by_id[document.id] = (document, source, obsolete, 0.0)
        settings = get_settings()
        bm25_rows = rank_documents(
            [(row[0].id, row[0].content_hash, row[0].text_content, passage_context(row[0]))
             for row in by_id.values()],
            terms, max_chars=settings.passage_max_chars, overlap_chars=settings.passage_overlap_chars,
        )
        fused = dict(rrf_fuse([[row[0] for row in bm25_rows], [row[0] for row in vector_rows]]))
        ranked = sorted(by_id.values(), key=lambda row: rank_key(row, fused))
        if best_chunks is not None:
            for document_id, chunk in [*vector_rows, *((row[0], row[2]) for row in bm25_rows)]:
                best_chunks.setdefault(document_id, []).append(chunk)
    shortlisted = [(doc, source, bool(old)) for doc, source, old, _ in ranked[:candidate_limit]]
    scopes = {(doc.jurisdiction, doc.election_type, doc.fact_key) for doc, _, _ in shortlisted
              if doc.fact_key and doc.election_type and doc.jurisdiction}
    if scopes:
        scope = tuple_(Document.jurisdiction, Document.election_type, Document.fact_key)
        peers = db.execute(base.where(scope.in_(scopes)).order_by(Document.id).limit(101)).all()
        if len(peers) > 100:
            raise RetrievalUnavailable("structured evidence exceeds review limit")
        seen = {doc.id for doc, _, _ in shortlisted}
        shortlisted.extend((doc, source, bool(old)) for doc, source, old in peers if doc.id not in seen)
    return shortlisted


def _obsolete_report_proofs(db, rows, as_of):
    """Re-check frozen citation IDs before a prior report can support a new answer."""
    references = {}
    invalid = set()
    for version, _, _ in rows:
        payload = version.public_payload_json or {}
        if "evidence" not in payload:
            continue
        try:
            citations = {uuid.UUID(item["id"]): item["content_hash"] for item in payload["evidence"]}
        except (KeyError, TypeError, ValueError, AttributeError):
            invalid.add(version.id)
            continue
        if not citations:
            invalid.add(version.id)
        references[version.id] = citations
    ids = {key for citations in references.values() for key in citations}
    if ids:
        statement = (select(EvidenceItem.id, Document.content_hash)
                     .join(Document, EvidenceItem.document_id == Document.id)
                     .join(Source, Document.source_id == Source.id)
                     .where(EvidenceItem.id.in_(ids), Document.is_public.is_(True),
                            Source.is_enabled.is_(True), Source.approved_at <= as_of,
                            Document.content_hash == EvidenceItem.content_hash,
                            Document.canonical_url == EvidenceItem.url, current_document(as_of)))
        valid = dict(db.execute(statement).all())
        invalid.update(key for key, citations in references.items()
                       if any(not digest or valid.get(item) != digest for item, digest in citations.items()))
    return invalid


def _published_reports(
    db: Session,
    *,
    terms: list[str],
    as_of: datetime,
    candidate_limit: int,
) -> list[tuple[ReportVersion, Report, Claim, bool]]:
    if candidate_limit <= 0:
        return []
    statement = (
        select(ReportVersion, Report, Claim)
        .join(Report, ReportVersion.report_id == Report.id)
        .join(Claim, Report.claim_id == Claim.id)
        .where(
            Report.publication_status == "published",
            Report.visibility == "public",
            ReportVersion.published_at <= as_of,
        )
    )
    if terms:
        clauses = [
            or_(
                Claim.claim_text.ilike(f"%{term}%"),
                Claim.normalised_claim.ilike(f"%{term}%"),
            )
            for term in terms
        ]
        statement = statement.where(or_(*clauses))

    candidates = db.execute(
        statement.order_by(ReportVersion.published_at.desc())
        .limit(max(candidate_limit * 8, 64))
    ).all()
    if not candidates:
        return []

    obsolete_proofs = _obsolete_report_proofs(db, candidates, as_of)
    candidates = [row for row in candidates if row[0].id not in obsolete_proofs]
    if not candidates:
        return []
    report_ids = {version.report_id for version, _, _ in candidates}
    latest = dict(
        db.execute(
            select(ReportVersion.report_id, func.max(ReportVersion.version_number))
            .where(ReportVersion.report_id.in_(report_ids), ReportVersion.published_at <= as_of)
            .group_by(ReportVersion.report_id)
        ).all()
    )

    def score(row: tuple[ReportVersion, Report, Claim]) -> int:
        version, _, claim = row
        summary = (version.public_payload_json or {}).get("summary") or ""
        return _text_score(f"{claim.claim_text} {summary}", terms)

    ranked = sorted(
        candidates,
        key=lambda row: (
            row[0].version_number < latest.get(row[0].report_id, row[0].version_number),
            -score(row),
            -_timestamp(row[0].published_at),
            str(row[0].id),
        ),
    )
    return [
        (
            version,
            report,
            claim,
            version.version_number < latest.get(version.report_id, version.version_number),
        )
        for version, report, claim in ranked[:candidate_limit]
    ]


def _analysis_for(request: RetrievalRequest) -> QueryAnalysis:
    original = request.queries[0]
    if original.language == "en":
        chosen = original
    else:
        chosen = next(
            (query for query in request.queries if query.language == "en"),
            original,
        )
    return analyze_question(
        chosen.text,
        original_text=original.text,
        language=chosen.language,
        topics=request.topics,
        entities=[entity.model_dump() for entity in request.entities],
        asked_at=request.as_of,
    )


def retrieve_qa_evidence(
    db: Session,
    request: RetrievalRequest,
    *,
    candidate_limit: int | None = None,
    analysis: QueryAnalysis | None = None,
    query_embedding: list[float] | None = None,
    hybrid: bool = False,
) -> list[QAEvidence]:
    """Retrieve candidates from approved sources and published reports.

    Candidate retrieval is separate from the evidence gate. Superseded official
    documents are marked; the gate decides whether history makes them eligible.
    """
    analysis = analysis or _analysis_for(request)
    terms = _query_terms(request.queries, analysis=analysis)
    entities = (*analysis.parties, *analysis.states, *analysis.person_names)
    max_candidates = min(candidate_limit or request.max_results or 12, 100)
    evidence_items: list[QAEvidence] = []
    seen_ids: set[uuid.UUID] = set()
    seen_documents: set[str] = set()

    is_pg = False
    try:
        bind = db.get_bind()
        is_pg = bind is not None and bind.dialect.name == "postgresql"
    except Exception:  # noqa: BLE001 - dialect detection must not break retrieval
        is_pg = False

    if "official_source" in request.scopes:
        best_chunks: dict[uuid.UUID, list[str]] = {}
        documents = _documents(
            db,
            is_pg=is_pg,
            terms=terms,
            analysis=analysis,
            candidate_limit=max_candidates,
            query_embedding=query_embedding,
            hybrid=hybrid,
            best_chunks=best_chunks,
        )
        ids = [doc.id for doc, _, _ in documents]
        predecessors = {}
        if ids:
            edges = db.execute(select(DocumentSupersession.newer_document_id, DocumentSupersession.older_document_id)
                .where(DocumentSupersession.newer_document_id.in_(ids),
                       DocumentSupersession.created_at <= analysis.clock.known_at,
                       DocumentSupersession.approved_at <= analysis.clock.known_at,
                       DocumentSupersession.approved_by.is_not(None), DocumentSupersession.dismissed_at.is_(None),
                       or_(DocumentSupersession.withdrawn_at.is_(None),
                           DocumentSupersession.withdrawn_at > analysis.clock.known_at)))
            for newer, older in edges:
                predecessors.setdefault(newer, []).append(older)
        for doc, source, superseded in documents:
            if doc.id in seen_ids:
                continue
            dedupe_key = (doc.id if doc.series_key or doc.fact_key else doc.content_hash or doc.canonical_url or str(doc.id))
            if dedupe_key in seen_documents:
                continue
            seen_ids.add(doc.id)
            seen_documents.add(dedupe_key)
            lang = (
                doc.language.lower()
                if doc.language and doc.language.lower() in _VALID_LANGS
                else _detected_english(doc.text_content)
            )
            authority = classify_source(
                kind="official_source",
                source_type=source.source_type,
                source_name=source.name,
                publisher=doc.publisher or source.publisher,
                title=doc.title,
                url=doc.canonical_url,
            )
            evidence_items.append(
                QAEvidence(
                    evidence_id=doc.id,
                    kind="official_source",
                    review_status="approved_source",
                    publisher=(source.name or doc.publisher or "Official Electoral Registry")[:255],
                    url=_safe_http_url(doc.canonical_url, f"/sources/{doc.id}"),
                    excerpt=_with_chunks(_excerpt(doc.text_content, terms, 1600, entities, doc.title),
                                         best_chunks.get(doc.id, [])),
                    steps=numbered_steps(doc.text_content),
                    language=lang,
                    published_at=_ensure_aware(doc.published_at),
                    retrieved_at=_ensure_aware(doc.retrieved_at)
                    or datetime.now(timezone.utc),
                    superseded=superseded,
                    report_label=None,
                    claim_id=None,
                    source_type=source.source_type,
                    source_name=source.name,
                    source_authority=authority,
                    independence_group=source.independence_group or (
                        doc.original_publisher if doc.is_syndicated else None
                    ),
                    publisher_owner=source.publisher_owner,
                    is_syndicated=bool(doc.is_syndicated),
                    original_document_id=doc.original_document_id,
                    predecessors=tuple(predecessors.get(doc.id, [])),
                    temporal_status=("withdrawn" if analysis.clock.mode == "withdrawn" else
                                     "previous" if superseded else
                                     "future" if doc.effective_from and _ensure_aware(doc.effective_from) > analysis.clock.valid_at else "record"),
                    title=doc.title, series_key=doc.series_key, version_number=doc.version_number,
                    jurisdiction=doc.jurisdiction, election_type=doc.election_type,
                    fact_key=doc.fact_key, fact_value=doc.fact_value, effective_from=_ensure_aware(doc.effective_from),
                    effective_until=_ensure_aware(doc.effective_until),
                    content_hash=doc.content_hash,
                )
            )

    if "published_report" in request.scopes and analysis.clock.mode in ("current", "known"):
        for version, report, claim, superseded in _published_reports(
            db,
            terms=terms,
            as_of=analysis.clock.known_at,
            candidate_limit=min(max_candidates, 12),
        ):
            if version.id in seen_ids:
                continue
            seen_ids.add(version.id)
            payload = version.public_payload_json or {}
            label = payload.get("label")
            if not label or label == "REVIEW_REQUIRED":
                continue
            summary = payload.get("summary") or claim.claim_text
            evidence_items.append(
                QAEvidence(
                    evidence_id=version.id,
                    kind="published_report",
                    review_status="published",
                    publisher="Verified Electoral Fact-Checking Consortium",
                    url=_safe_http_url(None, f"/reports/{report.id}"),
                    excerpt=_excerpt(summary, terms, 1600),
                    language="en",
                    published_at=_ensure_aware(version.published_at),
                    retrieved_at=_ensure_aware(version.published_at)
                    or datetime.now(timezone.utc),
                    superseded=superseded,
                    report_label=label,
                    claim_id=claim.id,
                    source_type="reviewed_report",
                    source_name="Verified Electoral Fact-Checking Consortium",
                    source_authority="reviewed_fact_check",
                    title=claim.claim_text,
                    content_hash=version.canonical_hash,
                )
            )

    if request.include_review_status:
        remaining = min(max_candidates, 4)
        sub_query = (
            select(Claim, Assessment)
            .where(Claim.created_at <= analysis.clock.known_at, Assessment.created_at <= analysis.clock.known_at)
            .join(Assessment, Assessment.claim_id == Claim.id)
            .outerjoin(Report, Report.claim_id == Claim.id)
            .where(
                or_(Report.id.is_(None), Report.publication_status != "published"),
            )
        )
        if terms:
            clauses = [Claim.claim_text.ilike(f"%{term}%") for term in terms]
            sub_query = sub_query.where(or_(*clauses))

        unreviewed = db.execute(
            sub_query.order_by(Claim.created_at.desc()).limit(remaining)
        ).all()
        for claim, _assessment in unreviewed:
            if claim.id in seen_ids:
                continue
            seen_ids.add(claim.id)
            evidence_items.append(
                QAEvidence(
                    evidence_id=claim.id,
                    kind="unreviewed_assessment",
                    review_status="unreviewed",
                    publisher="Citizen Submission Under Verification",
                    url=_safe_http_url(None, f"/submissions/claims/{claim.id}"),
                    excerpt="Claim under review by human fact-checkers; content withheld until published.",
                    language="en",
                    published_at=None,
                    retrieved_at=_ensure_aware(claim.created_at)
                    or datetime.now(timezone.utc),
                    superseded=False,
                    report_label=None,
                    claim_id=claim.id,
                    source_type="unreviewed",
                    source_name="Citizen Submission Under Verification",
                    source_authority="unreviewed",
                    title=claim.claim_text,
                    content_hash=claim.claim_hash,
                )
            )

    return evidence_items


def _set_statement_timeout(db: Session, timeout_ms: int) -> None:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                   {"timeout": str(int(timeout_ms))})


def _is_timeout(error: BaseException) -> bool:
    if isinstance(error, TimeoutError):
        return True
    original = getattr(error, "orig", None)
    sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
    if sqlstate == "57014":
        return True
    message = str(original or error).casefold()
    return "timeout" in message or "canceling statement" in message


def _sqlstate(error: BaseException) -> str | None:
    original = getattr(error, "orig", None)
    value = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
    if value is None:
        cause = getattr(error, "__cause__", None)
        if cause is not None and cause is not error:
            original = getattr(cause, "orig", cause)
            value = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if 1 <= len(value) <= 8 and value.isalnum() else None


# SQLSTATE classes worth retrying: connection, transaction rollback, insufficient
# resources, operator intervention. Deterministic errors (42*, 28*, 22*, 23*,
# 0A*) are not retryable. Unknown/absent SQLSTATE is treated as non-retryable.
_TRANSIENT_SQLSTATE_CLASSES = ("08", "40", "53", "57")
_TRANSIENT_SQLSTATES = frozenset({"55P03"})
_RETRIEVAL_STAGES = frozenset({"setup", "isolation", "statement_timeout", "retrieval"})


def _is_retryable(error: BaseException) -> bool:
    state = _sqlstate(error)
    if state is None:
        return False
    return state in _TRANSIENT_SQLSTATES or state[:2] in _TRANSIENT_SQLSTATE_CLASSES


def _mark_stage(error: BaseException, stage: str) -> None:
    """Attach a bounded stage label to the internal exception (never logged raw)."""
    if stage in _RETRIEVAL_STAGES:
        try:
            setattr(error, "_infotrust_stage", stage)
        except Exception:  # noqa: BLE001 - metadata must never mask the error
            pass


def _error_metadata(error: BaseException, stage: str | None = None) -> dict:
    """Return only sanitized classification fields (never messages or SQL text)."""
    orig = getattr(error, "orig", None)
    cause = getattr(error, "__cause__", None)
    return {
        "error_type": type(error).__name__[:64],
        "cause_type": type(cause).__name__[:64] if cause is not None and cause is not error else None,
        "orig_type": type(orig).__name__[:64] if orig is not None else None,
        "sqlstate": _sqlstate(error),
        "stage": getattr(error, "_infotrust_stage", stage),
        "retryable": _is_retryable(error),
    }


def _begin_retrieval(db: Session, timeout_ms: int) -> None:
    """Prepare a PostgreSQL retrieval transaction without assuming pooler support.

    Managed PostgreSQL poolers (Supabase/Supavisor transaction mode) may reject
    session-level isolation changes. Retrieval is read-only, so falling back to
    the connection's default isolation is safe and better than failing every
    question; the statement timeout still bounds the query.
    """
    if db.get_bind().dialect.name != "postgresql":
        return
    if not db.in_transaction():
        try:
            db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        except SQLAlchemyError as error:
            _mark_stage(error, "isolation")
            _safe_rollback(db)
            logger.warning(
                "qa.retrieval.isolation_fallback",
                extra={"retrieval": _error_metadata(error, "isolation")},
            )
    try:
        _set_statement_timeout(db, timeout_ms)
    except SQLAlchemyError as error:
        _mark_stage(error, "statement_timeout")
        raise


def retrieve_qa_evidence_resilient(
    db: Session,
    request: RetrievalRequest,
    *,
    timeout_ms: int = 5000,
    max_attempts: int = 2,
    candidate_limit: int | None = None,
    analysis: QueryAnalysis | None = None,
    query_embedding: list[float] | None = None,
    hybrid: bool = False,
) -> list[QAEvidence]:
    """Run retrieval with a PostgreSQL deadline and bounded transient retries.

    Only sanitized ``RetrievalTimeout`` / ``RetrievalUnavailable`` errors cross
    this boundary. Internal SQL text and exception messages are never exposed.
    """
    attempts = max(1, min(max_attempts, 3))
    for attempt in range(1, attempts + 1):
        stage = "setup"
        try:
            _begin_retrieval(db, timeout_ms)
            stage = "retrieval"
            return retrieve_qa_evidence(
                db, request, candidate_limit=candidate_limit, analysis=analysis,
                query_embedding=query_embedding, hybrid=hybrid,
            )
        except TimeoutError as error:
            _mark_stage(error, stage)
            metadata = _error_metadata(error, stage)
            _safe_rollback(db)
            raise RetrievalTimeout("evidence retrieval timed out", **metadata) from error
        except SQLAlchemyError as error:
            metadata = _error_metadata(error, stage)
            _safe_rollback(db)
            if _is_timeout(error):
                raise RetrievalTimeout("evidence retrieval timed out", **metadata) from error
            logged = {**metadata, "attempt": attempt, "max_attempts": attempts}
            if attempt >= attempts:
                logger.error("qa.retrieval.unavailable", extra={"retrieval": logged})
                raise RetrievalUnavailable("evidence retrieval unavailable", **metadata) from error
            logger.warning("qa.retrieval.retry", extra={"retrieval": logged})
            time.sleep(0.05 * attempt)
    raise RetrievalUnavailable("evidence retrieval unavailable")


def _safe_rollback(db: Session) -> None:
    try:
        db.rollback()
    except Exception:  # noqa: BLE001 - never mask the retrieval error
        logger.debug("qa.retrieval.rollback_failed")
