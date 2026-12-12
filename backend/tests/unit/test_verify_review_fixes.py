"""VERIFY review fixes: parts only downgrade (B1), scoped attribution polarity (M4),
tolerant judge parsing (M5)."""

import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.integrations.gemini.adapter import JUDGEMENT_PROMPT_VERSION, GeminiAdapter, GeminiConfig
from app.db.base import Base
from app.db.models import (
    Assessment, AuditEvent, Claim, ClaimCluster, Document, DocumentSupersession, EvidenceItem, Report,
    ReportVersion, Source, Submission, User,
)
from app.schemas.assessment import (
    ClaimJudgementInput,
    ClaimJudgementOutput,
    JudgementPassage,
    ProviderJudgement,
    ProviderStatus,
    VerdictCategory,
    coerce_judgement,
)
from app.schemas.common import VerificationLabel
from app.services.claim_verification import (
    PROMPT_VERSION,
    Decision,
    PartResult,
    is_negated,
    merge_with_parts,
    paraphrase_in_text,
    split_claim,
    statement_in_text,
    verify_claim,
)

TABLES = [
    User.__table__, Source.__table__, Submission.__table__, Document.__table__, DocumentSupersession.__table__,
    Claim.__table__, ClaimCluster.__table__, EvidenceItem.__table__, Assessment.__table__, Report.__table__,
    ReportVersion.__table__, AuditEvent.__table__,
]
TIMETABLE = ("The Commission has fixed Saturday, 4 March 2028 for the senatorial elections. "
             "Governorship elections will hold on Saturday, 18 March 2028.")
CONTRA = "The Commission has fixed Saturday, 4 March 2028 for the senatorial elections."


class FalseJudge:
    provider = "gemini"

    def __init__(self, extra=None):
        self.extra = extra or {}
        self.requests = []

    def judge(self, request):
        self.requests.append(request)
        payload = {"passages": [{"evidence_id": str(request.passages[0].evidence_id), "stance": "contradicts",
                                 "quote": CONTRA}],
                   "verdict": "false", "explanation": "The timetable says otherwise.", "confidence": 0.9,
                   **self.extra}
        return {"judgement": payload, "provider": "gemini", "model_name": "fake",
                "prompt_version": PROMPT_VERSION, "provider_status": "success"}


def _verify(text, judge):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=TABLES)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(timezone.utc) - timedelta(days=1)
    try:
        with sessions() as db:
            owner, reviewer = User(external_subject="o-r", role="public_user"), User(external_subject="r-r", role="reviewer")
            db.add_all([owner, reviewer])
            db.flush()
            source = Source(name="Independent National Electoral Commission", base_url="https://inecnigeria.org",
                            publisher="INEC", source_type="official", crawl_method="http", is_enabled=True,
                            approved_at=now)
            db.add(source)
            db.flush()
            db.add(Document(source_id=source.id, canonical_url="https://inecnigeria.org/tt-2028",
                            title="Timetable for the 2028 elections", publisher="INEC", retrieved_at=now,
                            language="en", text_content=TIMETABLE, content_hash="d" * 64,
                            normalisation_version="v1", created_at=now, reviewed_by=reviewer.id, reviewed_at=now,
                            is_public=True))
            submission = Submission(user_id=owner.id, submission_type="text", text_input=text,
                                    status="awaiting_review", idempotency_key="rf", consent_version="v1")
            db.add(submission)
            db.flush()
            private = Document(source_id=source.id, submission_id=submission.id, retrieved_at=now, text_content=text,
                               content_hash="e" * 64, normalisation_version="v1", is_public=False)
            db.add(private)
            db.flush()
            claim = Claim(document_id=private.id, submission_id=submission.id, claim_text=text,
                          normalised_claim=text.lower(), claim_hash=uuid.uuid4().hex, claim_language="en",
                          impact_level="medium", extraction_method="test")
            db.add(claim)
            db.commit()
            return verify_claim(db, claim, judge)
    finally:
        engine.dispose()


# --- B1: negated or reframed compounds never become SUPPORTED -----------------------------

REFRAMED = [
    # the reviewer's five inputs
    "Reports that the senatorial election holds on 4 March 2028 and governorship elections hold on 18 March 2028 are wrong.",
    "It is wrong to say the senatorial election holds on 4 March 2028 and governorship elections hold on 18 March 2028.",
    "The senatorial election was moved from 4 March 2028 and governorship elections were moved from 18 March 2028.",
    "There will be no senatorial election on 4 March 2028 and governorship elections will hold on 18 March 2028.",
    "INEC claims, falsely, that the senatorial election holds on 4 March 2028 and governorship elections hold on 18 March 2028.",
    # my own variants
    "Rumours that senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028 are untrue.",
    "It is not true that senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.",
    "Senatorial polls were shifted from 4 March 2028 and governorship polls were rescheduled from 18 March 2028.",
    "INEC wrongly stated that senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.",
    "Contrary to the timetable, senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.",
    "Senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028, according to a fake flyer.",
    "No senatorial poll holds on 4 March 2028 and no governorship poll holds on 18 March 2028.",
    "The 'senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028' notice is fake.",
]


@pytest.mark.parametrize("claim", REFRAMED)
def test_negated_or_reframed_compound_with_false_judge_is_never_supported(claim):
    result = _verify(claim, FalseJudge())
    assert result.label != VerificationLabel.SUPPORTED
    assert result.category != VerdictCategory.SUPPORTED


@pytest.mark.parametrize("claim", REFRAMED)
def test_reframing_frames_are_never_split(claim):
    assert len(split_claim(claim)) == 1


def test_plain_compound_still_splits_minimal_pair():
    assert len(split_claim(
        "Senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.")) == 2


@pytest.mark.parametrize("text", ["There will be no poll on 4 March.", "It is wrong that polls close at 6 PM.",
                                  "INEC falsely said polls close at 6 PM."])
def test_negation_cues_include_no_wrong_falsely(text):
    assert is_negated(None, text)


def _decision(label, category=None):
    category = category or {VerificationLabel.SUPPORTED: VerdictCategory.SUPPORTED,
                             VerificationLabel.CONTRADICTED: VerdictCategory.FALSE,
                             VerificationLabel.MISLEADING_CONTEXT: VerdictCategory.MISLEADING,
                             VerificationLabel.REVIEW_REQUIRED: VerdictCategory.UNVERIFIED,
                             VerificationLabel.INSUFFICIENT_EVIDENCE: VerdictCategory.UNVERIFIED}[label]
    return Decision(label, category, [], "s", None, 0.9)


def _parts(*statuses):
    return [PartResult(i, f"part {i}", False, status, uuid.uuid4(), "quoted words here", "grounding")
            for i, status in enumerate(statuses)]


def test_parts_never_upgrade_false_to_supported():
    merged = merge_with_parts(_decision(VerificationLabel.CONTRADICTED), _parts("supported", "supported"), None)
    assert merged.label == VerificationLabel.REVIEW_REQUIRED and "part_disagreement" in merged.reasons


def test_parts_never_upgrade_review_or_unverified():
    for whole in (VerificationLabel.REVIEW_REQUIRED, VerificationLabel.INSUFFICIENT_EVIDENCE):
        merged = merge_with_parts(_decision(whole), _parts("supported", "supported"), None)
        assert merged.label == whole
        merged = merge_with_parts(_decision(whole), _parts("supported", "contradicted"), None)
        assert merged.label == whole


def test_mixed_parts_downgrade_false_or_misleading_to_partially_true():
    for whole in (VerificationLabel.CONTRADICTED, VerificationLabel.MISLEADING_CONTEXT, VerificationLabel.SUPPORTED):
        merged = merge_with_parts(_decision(whole), _parts("supported", "contradicted"), None)
        assert merged.label == VerificationLabel.PARTIALLY_SUPPORTED


def test_agreeing_parts_keep_the_whole_verdict_and_unverified_part_downgrades_support():
    assert merge_with_parts(_decision(VerificationLabel.SUPPORTED), _parts("supported", "supported"),
                            None).label == VerificationLabel.SUPPORTED
    assert merge_with_parts(_decision(VerificationLabel.SUPPORTED), _parts("supported", "unverified"),
                            None).label == VerificationLabel.INSUFFICIENT_EVIDENCE
    assert merge_with_parts(_decision(VerificationLabel.MISLEADING_CONTEXT), _parts("supported", "supported"),
                            None).label == VerificationLabel.REVIEW_REQUIRED


# --- M4: paraphrase polarity is checked in the matched clause ------------------------------


@pytest.mark.parametrize("statement,text", [
    # the reviewer's opposite-polarity pairs
    ("INEC says results will not be uploaded", "Results will be uploaded, not printed."),
    ("INEC says the election has not been postponed", "The election has been postponed and nothing will change that."),
    # my own
    ("INEC says ballots will not be recounted", "Ballots will be recounted. No observers are needed."),
    ("INEC says voters can register without a card", "Voters can register with a card, never by phone."),
])
def test_opposite_or_uncertain_polarity_is_not_a_paraphrase(statement, text):
    assert not paraphrase_in_text(statement, text, ignore=("INEC",))
    assert not statement_in_text(statement, text)


@pytest.mark.parametrize("statement,text", [
    ("INEC says results will not be uploaded", "Results will not be uploaded before collation."),
    ("INEC says there is no ballot without a token", "No token, no ballot!"),
])
def test_same_scoped_polarity_is_a_paraphrase(statement, text):
    assert paraphrase_in_text(statement, text, ignore=("INEC",)) or statement_in_text(statement, text)


# --- M5: tolerant judge parsing ---------------------------------------------------------------


EID = uuid.uuid4()
BASE = {"passages": [{"evidence_id": str(EID), "stance": "supports", "quote": "Polls open at 9 AM on polling day."}],
        "verdict": "supported", "explanation": "ok", "confidence": 0.9}
SLIPS = {
    "part echoed for a single claim": {"parts": [{"index": 0, "stance": "supports", "evidence_id": str(EID),
                                                  "quote": "Polls open at 9 AM on polling day."}]},
    "context with empty quote": {"context": {"evidence_id": str(EID), "quote": ""}},
    "empty context object": {"context": {}},
    "part with extra key": {"parts": [{"index": 0, "text": "x", "stance": "unverified"}]},
    "one-based part numbering": {"parts": [{"index": 1, "stance": "unverified"}, {"index": 2, "stance": "unverified"}]},
    "extra top-level key": {"reasoning": "free text"},
    "unknown part evidence": {"parts": [{"index": 0, "stance": "supports", "evidence_id": str(uuid.uuid4()),
                                         "quote": "abc def ghi"}]},
    "context with unknown evidence": {"context": {"evidence_id": str(uuid.uuid4()), "quote": "abc def ghi"}},
}


def _adapter(body):
    def handler(request):
        assert "key=" not in str(request.url)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(body)}]},
                                                         "finishReason": "STOP"}]})
    return GeminiAdapter(GeminiConfig(api_key="dummy", max_retries=0), httpx.Client(transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize("name", sorted(SLIPS))
@pytest.mark.parametrize("part_count", [0, 2])
def test_slips_in_optional_fields_keep_the_core_judgement(name, part_count):
    request = ClaimJudgementInput(
        claim_id=uuid.uuid4(), proposition="Polls open at 9 AM and close at 5 PM.", original_claim="x",
        passages=[JudgementPassage(evidence_id=EID, publisher="INEC", text="Polls open at 9 AM on polling day.")],
        parts=["Polls open at 9 AM", "Polls close at 5 PM"][:part_count],
    )
    output = _adapter({**BASE, **SLIPS[name]}).judge(request)
    assert output.provider_status == ProviderStatus.SUCCESS
    assert output.judgement.verdict == "supported"
    assert output.prompt_version == JUDGEMENT_PROMPT_VERSION == PROMPT_VERSION == "assessment-v3"
    assert all(p.index < part_count for p in output.judgement.parts)


def test_one_based_parts_are_shifted_and_noted():
    judgement, notes = coerce_judgement(
        {**BASE, "parts": [{"index": 1, "stance": "unverified"}, {"index": 2, "stance": "unverified"}]},
        part_count=2, allowed_ids={EID})
    assert [p.index for p in judgement.parts] == [0, 1] and "judge_parts_one_based" in notes


def test_invalid_core_still_fails():
    with pytest.raises(ValueError):
        coerce_judgement({"passages": [], "verdict": "maybe", "explanation": "x"}, part_count=0)


def test_malformed_parts_route_to_whole_claim_decision_not_review():
    # The judge's parts are garbage; the whole-claim judgement still decides.
    judge = FalseJudge(extra={"parts": [{"index": 7, "stance": "nonsense"}], "context": {}})
    result = _verify("The governorship election holds on 25 March 2028.", judge)
    assert result.label == VerificationLabel.CONTRADICTED
    assert "judge_context_dropped" in result.judge_notes
    assert result.prompt_version == "assessment-v3"


def test_output_object_from_adapter_is_also_coerced():
    class ObjectJudge(FalseJudge):
        def judge(self, request):
            data = super().judge(request)
            return ClaimJudgementOutput.model_validate({**data, "judgement": ProviderJudgement.model_validate(
                data["judgement"])})
    assert _verify("The governorship election holds on 25 March 2028.", ObjectJudge()).label == \
        VerificationLabel.CONTRADICTED


def test_plain_compound_grounded_true_but_judged_false_goes_to_review_end_to_end():
    result = _verify("The senatorial election holds on 4 March 2028 and the governorship election holds on 18 March 2028.",
                     FalseJudge())
    assert [p.status for p in result.parts] == ["supported", "supported"]
    assert result.label == VerificationLabel.REVIEW_REQUIRED and "part_disagreement" in result.reasons


@pytest.mark.parametrize("statement", [
    "INEC confirms a 60% jump in new voters in one Kwara ward.",
    "a 60% jump in new voters in one Kwara ward",
])
def test_source_relaying_a_claim_is_not_the_speaker_asserting_it(statement):
    relayed = ("On alleged anomalies, including claims of a 60 per cent jump in new voters in one Kwara ward, "
               "the Commission said it had investigated and resolved the complaint.")
    asserted = "The Commission recorded a 60 per cent jump in new voters in one Kwara ward."
    assert not statement_in_text(statement, relayed) and not paraphrase_in_text(statement, relayed)
    assert statement_in_text(statement, asserted) or paraphrase_in_text(statement, asserted)


def test_any_hearsay_cue_in_the_sentence_fails_closed():
    # R4: fail closed. Even a cue in another clause makes the attribution uncertain (cost:
    # some genuine statements go to review instead of being credited).
    text = ("Following online allegations about a private account, the officer stated that he never operated "
            "a private polling unit.")
    assert not paraphrase_in_text("The officer denied ever operating a private polling unit.", text,
                                  ignore=("officer",))
    plain = "The officer stated that he never operated a private polling unit."
    assert paraphrase_in_text("The officer denied ever operating a private polling unit.", plain, ignore=("officer",))


# --- R4: denial, debunking and hearsay cues fail closed for attribution ------------------------

DENIED_SOURCES = [
    # the reviewer's four sentences
    "INEC denied that the election was postponed.",
    "INEC said reports that the election was postponed are baseless.",
    "INEC dismissed as a hoax the story that the election was postponed.",
    "INEC described the viral message that the election was postponed as fabricated.",
    # my own variants
    "The Commission debunked a post claiming the election was postponed.",
    "A rumour that the election was postponed is false, the Commission said.",
    "The Commission rejected the fake notice saying the election was postponed.",
    "Officials denied, in a statement on Monday, that the election was postponed.",
    "The election was postponed, according to a doctored flyer the Commission disowned.",
    "Stories that the election was postponed are untrue and misleading.",
]


@pytest.mark.parametrize("source", DENIED_SOURCES)
def test_denied_or_debunked_content_is_never_attributed(source):
    for statement in ("INEC says the election was postponed", "the election was postponed",
                      "INEC said that the election was postponed."):
        assert not paraphrase_in_text(statement, source, ignore=("INEC",))
        assert not statement_in_text(statement, source)


def test_plain_assertion_is_still_attributed_minimal_pair():
    assert statement_in_text("the election was postponed", "INEC announced that the election was postponed.")
    assert paraphrase_in_text("INEC says the election was postponed",
                              "INEC announced that the election was postponed.", ignore=("INEC",))


@pytest.mark.parametrize("claim", [
    "A doctored timetable shows senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.",
    "Nobody believes senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.",
    "Old timetable: senatorial polls hold on 4 March 2028 and governorship polls hold on 18 March 2028.",
    "Archived notice: the senatorial election holds on 4 March 2028 and the governorship election holds on 18 March 2028.",
])
def test_r5_reframing_cues_refuse_split(claim):
    assert len(split_claim(claim)) == 1
