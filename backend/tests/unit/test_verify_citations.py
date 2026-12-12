"""VERIFY: a citation backs a verdict only if it is the right document's own, in-scope statement."""

import json
import uuid
from datetime import datetime, timezone

import httpx

from app.integrations.gemini.adapter import JUDGEMENT_INSTRUCTIONS, GeminiAdapter, GeminiConfig
from app.modules.ai.qa_schemas import QAEvidence
from app.schemas.assessment import (
    ClaimJudgementInput,
    EvidenceStance,
    JudgementPassage,
    ProviderJudgement,
    ProviderStatus,
)
from app.schemas.common import VerificationLabel
from app.services.claim_verification import (
    ClaimScope,
    DocumentVersion,
    Grounding,
    citation_problem,
    decide,
    validate_judgement,
)

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
NOTICE = ("The Commission has fixed Saturday, 4 March 2028 for the senatorial elections in all states. "
          "Ward collation officers will receive training in February 2028.")
QUOTE = "The Commission has fixed Saturday, 4 March 2028 for the senatorial elections in all states."
LISTING = ("Press releases. March 01, 2028 TRAINING SCHEDULE FOR WARD COLLATION OFFICERS ACROSS ALL STATES Read more "
           "February 20, 2028 LIST OF COLLATION CENTRES FOR THE SENATORIAL ELECTIONS ON 4 MARCH 2028 Read more "
           "February 11, 2028 COMMISSION RELEASES FINAL REGISTER OF VOTERS FOR THE 2028 POLLS Read more")
HEADLINE = "LIST OF COLLATION CENTRES FOR THE SENATORIAL ELECTIONS ON 4 MARCH 2028"


def evidence(text=NOTICE, title="Senatorial election notice", **extra):
    return QAEvidence(
        evidence_id=uuid.uuid4(), kind="official_source", review_status="approved_source",
        publisher="INEC", url="https://inecnigeria.org/n", excerpt=text, retrieved_at=NOW,
        source_type="official", source_authority="primary_official", title=title, **extra,
    )


SCOPE = ClaimScope.of("The senatorial elections hold on 4 March 2028.")


def test_quote_must_be_in_the_stored_text_of_the_same_document_version():
    item = evidence(content_hash="a" * 64)
    same = DocumentVersion(NOTICE, "a" * 64, "Senatorial election notice")
    assert citation_problem(QUOTE, item, "supports", SCOPE, same) is None
    newer = DocumentVersion(NOTICE, "b" * 64, "Senatorial election notice")
    assert citation_problem(QUOTE, item, "supports", SCOPE, newer) == "document_version_mismatch"
    other_text = DocumentVersion("An unrelated page about polling unit staffing.", "a" * 64, "Other")
    assert citation_problem(QUOTE, item, "supports", SCOPE, other_text) == "quote_not_in_document_version"
    withdrawn = DocumentVersion(NOTICE, "a" * 64, "Senatorial election notice", citable=False)
    assert citation_problem(QUOTE, item, "supports", SCOPE, withdrawn) == "document_not_citable"


def test_headline_of_another_item_on_a_listing_page_is_not_a_citation():
    listing = evidence(LISTING, title="Press releases")
    assert citation_problem(HEADLINE, listing, "supports", SCOPE) == "headline_of_other_item"
    # The same headline is a valid citation on the document that it is the title of.
    own = evidence(f"{HEADLINE}. Centres are listed below by state.", title=HEADLINE + " - Press")
    assert citation_problem(HEADLINE, own, "supports", SCOPE) is None


def test_ordinary_capitalised_notice_is_not_mistaken_for_a_foreign_headline():
    page = evidence("Important: NO CARD, NO BALLOT. Bring your card to the polling unit.", title="Voter guide")
    assert citation_problem("NO CARD, NO BALLOT", page, "supports",
                            ClaimScope.of("You need a card to get a ballot.")) is None


def test_quote_must_relate_to_the_claim():
    assert citation_problem(QUOTE, evidence(), "supports", ClaimScope.of("Party primaries close in June.")) \
        == "quote_unrelated_to_claim"
    assert citation_problem(QUOTE, evidence(), "supports", SCOPE) is None
    # No English text to compare with: relevance is not judged on vocabulary.
    assert citation_problem(QUOTE, evidence(), "supports",
                            ClaimScope.of("Ìdìbò sẹ́nétọ̀ jẹ́ ọjọ́ kẹrin", comparable=False)) is None


def test_supporting_quote_must_match_the_claimed_year():
    other_year = ClaimScope.of("The senatorial elections hold in 2032.")
    assert citation_problem(QUOTE, evidence(), "supports", other_year) == "temporal_scope_mismatch"
    # A different year can be exactly what contradicts the claim.
    assert citation_problem(QUOTE, evidence(), "contradicts", other_year) is None


def test_superseded_or_withdrawn_evidence_cannot_support_a_current_claim():
    assert citation_problem(QUOTE, evidence(superseded=True), "supports",
                            ClaimScope.of("Senatorial elections hold on 4 March.")) == "superseded_evidence"
    assert citation_problem(QUOTE, evidence(temporal_status="withdrawn"), "supports", SCOPE) == "withdrawn_evidence"
    # A superseded record can still back a claim explicitly about that time.
    assert citation_problem(QUOTE, evidence(superseded=True), "supports", SCOPE) is None


def test_jurisdiction_must_match():
    kwara = ClaimScope.of("Senatorial elections in Kwara hold on 4 March 2028.")
    osun_quote = "Senatorial elections in Osun hold on 4 March 2028."
    assert citation_problem(osun_quote, evidence(osun_quote), "supports", kwara) == "jurisdiction_mismatch"
    assert citation_problem(osun_quote, evidence(osun_quote), "contradicts", kwara) == "jurisdiction_mismatch"
    assert citation_problem(QUOTE, evidence(jurisdiction="osun"), "supports", kwara) == "jurisdiction_mismatch"
    assert citation_problem(QUOTE, evidence(), "supports", kwara) is None  # national notice, all states


def test_invalid_citation_is_dropped_and_verdict_downgraded():
    listing = evidence(LISTING, title="Press releases")
    judgement = ProviderJudgement.model_validate({
        "passages": [{"evidence_id": str(listing.evidence_id), "stance": "supports", "quote": HEADLINE}],
        "verdict": "supported", "explanation": "x", "confidence": 0.9})
    validated = validate_judgement(judgement, [listing], scope=SCOPE)
    assert validated.quotes_verified == 0 and validated.rejections == {"headline_of_other_item": 1}
    assert validated.passages[0].stance == EvidenceStance.CONTEXT and validated.passages[0].quote_rejected
    decision = decide(judgement=judgement, validated=validated, grounding=Grounding(), negated=False,
                      asserted_dates={"2028-03-04"}, asserted_numbers=set())
    assert decision.label == VerificationLabel.REVIEW_REQUIRED


def test_valid_citation_survives_next_to_a_dropped_one():
    notice, listing = evidence(), evidence(LISTING, title="Press releases")
    judgement = ProviderJudgement.model_validate({
        "passages": [{"evidence_id": str(notice.evidence_id), "stance": "supports", "quote": QUOTE},
                     {"evidence_id": str(listing.evidence_id), "stance": "supports", "quote": HEADLINE}],
        "verdict": "supported", "explanation": "x", "confidence": 0.9})
    validated = validate_judgement(judgement, [notice, listing], scope=SCOPE)
    decision = decide(judgement=judgement, validated=validated, grounding=Grounding(), negated=False,
                      asserted_dates={"2028-03-04"}, asserted_numbers=set())
    assert decision.label == VerificationLabel.SUPPORTED
    assert [p.quote for p in validated.passages] == [QUOTE, None]


def test_document_missing_from_version_map_is_not_citable():
    item = evidence()
    judgement = ProviderJudgement.model_validate({
        "passages": [{"evidence_id": str(item.evidence_id), "stance": "supports", "quote": QUOTE}],
        "verdict": "supported", "explanation": "x", "confidence": 0.9})
    validated = validate_judgement(judgement, [item], scope=SCOPE, documents={})
    assert validated.rejections == {"document_not_citable": 1}


# --- judge contract ------------------------------------------------------------------------


def _request(parts):
    return ClaimJudgementInput(
        claim_id=uuid.uuid4(), proposition="p", original_claim="p", parts=parts,
        passages=[JudgementPassage(evidence_id=uuid.uuid4(), publisher="INEC", text=NOTICE)],
    )


def _adapter(reply):
    transport = httpx.MockTransport(lambda _: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}))
    return GeminiAdapter(GeminiConfig(api_key="k", max_retries=0), httpx.Client(transport=transport))


def test_judge_accepts_per_part_stances_in_one_call():
    request = _request(["first part here", "second part here"])
    passage = str(request.passages[0].evidence_id)
    reply = {"passages": [{"evidence_id": passage, "stance": "partial", "quote": QUOTE}],
             "parts": [{"index": 0, "stance": "supports", "evidence_id": passage, "quote": QUOTE},
                       {"index": 1, "stance": "unverified"}],
             "verdict": "partially_true", "explanation": "x", "confidence": 0.8}
    output = _adapter(reply).judge(request)
    assert output.provider_status == ProviderStatus.SUCCESS and len(output.judgement.parts) == 2


def test_unknown_passage_id_in_the_core_judgement_still_falls_back():
    request = _request([])
    reply = {"passages": [{"evidence_id": str(uuid.uuid4()), "stance": "supports", "quote": QUOTE}],
             "verdict": "supported", "explanation": "x"}
    assert _adapter(reply).judge(request).provider_status == ProviderStatus.FALLBACK


def test_judge_prompt_forbids_intent_and_misleading_for_mixed_parts():
    assert "Never infer or state anyone's intent" in JUDGEMENT_INSTRUCTIONS
    assert "never 'misleading'" in JUDGEMENT_INSTRUCTIONS
