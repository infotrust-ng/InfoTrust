"""Limited deterministic grounding checks, not semantic or truth verification."""

import re
import unicodedata
from collections import Counter

from .negation import negation_markers
from .providers.base import ProviderError
from .schemas import ModelTriage, TextInput

_FALLBACK_TOPICS = {"political_commentary", "unrelated"}
_URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_VERDICT = re.compile(r"\b(?:SUPPORTED|CONTRADICTED)\b")
_SENTENCE_BREAK = re.compile(r"[.!?;\n]")
_REPORTING = re.compile(
    r"\b(?:said|says|say|reported|reports|alleged|alleges|claimed|claims|"
    r"announced|announces|according to|talk say|denied|denies)\b",
    re.IGNORECASE,
)
_CONDITIONAL = re.compile(r"\b(?:if|unless|provided that|assuming)\b", re.IGNORECASE)
_MODALITY = re.compile(
    r"\b(?:maybe|perhaps|possibly|might|could|allegedly|reportedly)\b", re.IGNORECASE
)
_NONFACTUAL = re.compile(
    r"\b(?:satire|satirical|in my opinion|I think|I believe|predict|predicts|"
    r"predicted|prediction|forecast)\b",
    re.IGNORECASE,
)


def _urls(text: str) -> set[str]:
    return {value.rstrip(".,;!?)") for value in _URL.findall(text)}


def _contains_expression(text: str, expression: str) -> bool:
    for match in re.finditer(r"(?<!\w)" + re.escape(expression) + r"(?!\w)", text):
        if match.end() < len(text) and unicodedata.category(
            text[match.end()]
        ).startswith("M"):
            continue
        if unicodedata.category(expression[0]).startswith("M"):
            continue
        return True
    return False


def _has_reporting_link(quote: str, attribution: str) -> bool:
    """Recognize simple English/Pidgin reporting links; abstain on other structures."""
    for match in re.finditer(r"(?<!\w)" + re.escape(attribution) + r"(?!\w)", quote):
        before, after = quote[: match.start()], quote[match.end() :]
        if re.search(r"\baccording to\s+$", before, re.IGNORECASE) or re.match(
            r"\s+(?:(?:has|had|also|reportedly)\s+)?" + _REPORTING.pattern,
            after,
            re.IGNORECASE,
        ):
            return True
    return False


def validate_claims(
    request: TextInput, result: ModelTriage
) -> tuple[ModelTriage, list[str]]:
    """Reject fabricated details; flag observable contextual ambiguity conservatively.

    The surface checks can veto a claim or route it to review. Passing checks
    cannot establish attribution, atomicity, negation scope or authenticity.
    """
    reasons = []
    abstained = result.abstained
    if _VERDICT.search(result.relevance.rationale):
        raise ProviderError("UNEXPECTED_VERDICT")
    topics = set(result.relevance.topics)
    if (
        len(topics) != len(result.relevance.topics)
        or not result.relevance.rationale.strip()
    ):
        raise ProviderError("INCONSISTENT_RELEVANCE")
    if result.relevance.relevant is None or "unknown" in topics:
        reasons.append("unclear_relevance")
        abstained = True
        result = result.model_copy(
            update={
                "relevance": result.relevance.model_copy(
                    update={"relevant": None, "topics": ["unknown"]}
                )
            }
        )
    elif result.relevance.relevant == bool(topics & _FALLBACK_TOPICS):
        raise ProviderError("INCONSISTENT_RELEVANCE")
    if result.relevance.relevant is False and not topics <= _FALLBACK_TOPICS:
        raise ProviderError("INCONSISTENT_RELEVANCE")

    source_urls = _urls(request.text)
    generated = [result.relevance.rationale, *result.uncertainties]
    for claim in result.claims:
        generated.extend([claim.text, claim.attribution or ""])
    if any(_urls(value) - source_urls for value in generated):
        raise ProviderError("FABRICATED_SOURCE_REFERENCE")
    if source_urls:
        reasons.append("unverified_source_reference")

    claims = []
    seen = set()
    english_or_pidgin = set(result.language.languages) <= {"en", "pcm"}
    for claim in result.claims:
        if (
            claim.end > len(request.text)
            or request.text[claim.start : claim.end] != claim.original_quote
        ):
            raise ProviderError("INVALID_SOURCE_SPAN")
        if not claim.text.strip() or claim.text not in claim.original_quote:
            raise ProviderError("UNGROUNDED_CLAIM_TEXT")
        # Avoid anchoring a name/assertion inside a larger word or combining token.
        if not _contains_expression(claim.original_quote, claim.text):
            raise ProviderError("UNGROUNDED_CLAIM_TEXT")
        identity = (claim.start, claim.end, claim.text)
        if identity in seen:
            raise ProviderError("DUPLICATE_CLAIM")
        seen.add(identity)
        if claim.attribution is not None:
            if not claim.attribution.strip() or not _contains_expression(
                claim.original_quote, claim.attribution
            ):
                raise ProviderError("UNGROUNDED_ATTRIBUTION")
            reasons.append("attributed_claim")

        ambiguous = False
        languages = result.language.languages
        negation = negation_markers(claim.original_quote, languages)
        if negation - negation_markers(claim.text, languages):
            raise ProviderError("NEGATION_CONTEXT_LOSS")
        if claim.start or claim.end < len(request.text):
            prefix = _SENTENCE_BREAK.split(request.text[:claim.start])[-1]
            suffix = _SENTENCE_BREAK.split(request.text[claim.end:], maxsplit=1)[0]
            if _SENTENCE_BREAK.fullmatch(claim.original_quote.rstrip()[-1:]):
                suffix = ""
            surrounding = prefix + claim.original_quote + suffix
            if negation_markers(surrounding, languages) - negation:
                reasons.append("context_outside_quote")
                ambiguous = True
        if english_or_pidgin:
            modality = Counter(
                word.casefold() for word in _MODALITY.findall(claim.original_quote)
            )
            retained_modality = Counter(
                word.casefold() for word in _MODALITY.findall(claim.text)
            )
            if modality - retained_modality:
                raise ProviderError("MODALITY_CONTEXT_LOSS")
            if _REPORTING.search(claim.original_quote) and claim.attribution is None:
                reasons.append("attribution_uncertain")
                ambiguous = True
            elif _REPORTING.search(claim.original_quote) and (
                len(_REPORTING.findall(claim.original_quote)) > 1
                or not _has_reporting_link(claim.original_quote, claim.attribution)
            ):
                reasons.append("attribution_scope_uncertain")
                ambiguous = True
            if _CONDITIONAL.search(claim.original_quote):
                reasons.append("conditional_statement")
                ambiguous = True
            if _NONFACTUAL.search(claim.original_quote) and claim.kind == "factual":
                reasons.append("claim_kind_uncertain")
                ambiguous = True
            # Catch visibly clipped reporting/negation/conditional prefixes. This
            # cannot determine linguistic scope; affected items require review.
            prefix = request.text[max(0, claim.start - 2000) : claim.start]
            prefix = re.split(r"[.!?;\n]", prefix)[-1]
            if any(
                pattern.search(prefix)
                for pattern in (
                    _REPORTING,
                    _MODALITY,
                    _CONDITIONAL,
                    _NONFACTUAL,
                )
            ):
                reasons.append("context_outside_quote")
                ambiguous = True
        if claim.original_quote.rstrip().endswith("?") or request.text[
            claim.end :
        ].lstrip().startswith("?"):
            if claim.kind == "factual":
                reasons.append("claim_kind_uncertain")
                ambiguous = True
        if claim.kind == "unclear":
            reasons.append("unclear_claim")
            ambiguous = True
        elif claim.kind != "factual":
            reasons.append("nonfactual_content")
        if ambiguous:
            abstained = True
            # Existing backend filters this field, but not the global abstained flag.
            claim = claim.model_copy(update={"requires_verification": False})
        claims.append(claim)
    if result.uncertainties:
        abstained = True
    return result.model_copy(update={"claims": claims, "abstained": abstained}), list(
        dict.fromkeys(reasons)
    )
