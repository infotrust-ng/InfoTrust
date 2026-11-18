"""Proposed voice-assistant contracts and safety gates (no providers, no audio)."""

import hashlib
import re
from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.modules.ai.voice_policy import (
    VoiceSafetyError,
    build_voice_query,
    clarification_reasons,
    grounding_issues,
    protected_spans,
    render_answer_text,
    speech_request,
)
from app.modules.ai.voice_schemas import (
    CAPABILITIES,
    AnswerBasis,
    GroundedStatement,
    GroundedVoiceResponse,
    SourceReference,
    SpeechSynthesisResult,
    SpeechTranscription,
    TranscriptWord,
    VoiceInput,
    documented,
)

RID = UUID(int=1)
INEC = UUID(int=10)
BLOG = UUID(int=11)
WHEN = datetime(2027, 1, 5, 9, 30, tzinfo=UTC)


def source(eid=INEC, *, official=True, excerpt=None, publisher="INEC"):
    return SourceReference(
        evidence_id=eid,
        publisher=publisher,
        url=f"https://example.invalid/{eid.int}",
        published_at=WHEN,
        retrieved_at=WHEN,
        official=official,
        excerpt=excerpt
        or "Polling units in Kano open at 8:30 and close at 14:30 on 20 February 2027.",
    )


def answer(*, basis=AnswerBasis.OFFICIAL_PROCEDURE, text=None, sources=None, **extra):
    sources = [source()] if sources is None else sources
    statements = (
        []
        if basis is AnswerBasis.NO_EVIDENCE
        else [
            GroundedStatement(
                text=text or "Polling units in Kano open at 8:30.",
                evidence_ids=[sources[0].evidence_id],
            )
        ]
    )
    values = {
        "request_id": RID,
        "query_language": "en",
        "answer_language": "en",
        "basis": basis,
        "statements": statements,
        "sources": sources,
        "high_impact": False,
        "machine_translated": False,
        "mock": False,
        "prompt_version": "voice-answer-v0",
    }
    values.update(extra)
    return GroundedVoiceResponse(**values)


def transcript(text="When do polls open in Kano?", **extra):
    values = {
        "request_id": RID,
        "text": text,
        "language": "en",
        "language_source": "provider_detected",
        "confidence": 0.93,
        "provider": "test",
        "model": "test",
        "mock": False,
        "elapsed_ms": 1.0,
    }
    values.update(extra)
    return SpeechTranscription(**values)


# --- input and transcription ------------------------------------------------


def test_voice_input_requires_consent_and_forbids_continuous_listening():
    base = {
        "request_id": RID,
        "audio_ref": "opaque",
        "mime_type": "audio/webm",
        "sample_rate_hz": 16000,
        "duration_ms": 4000,
    }
    with pytest.raises(ValidationError):
        VoiceInput(**base, consent_recorded=False)
    with pytest.raises(ValidationError):
        VoiceInput(**base, consent_recorded=True, continuous_listening=True)
    with pytest.raises(ValidationError):
        VoiceInput(**{**base, "duration_ms": 120_000}, consent_recorded=True)


def test_clear_english_transcript_needs_no_clarification():
    assert clarification_reasons(transcript()) == []


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"text": "   "}, "empty_transcript"),
        ({"text": "Kano"}, "too_short"),
        ({"confidence": 0.5}, "low_transcription_confidence"),
        ({"language": "und"}, "language_undetermined"),
        ({"language": "pcm"}, "language_not_supported_for_speech"),
        ({"mock": True}, "mock_transcription"),
        (
            {"words": [TranscriptWord(text="Kano", confidence=0.4)]},
            "low_confidence_key_term",
        ),
        (
            {"words": [TranscriptWord(text="14", confidence=0.3)]},
            "low_confidence_key_term",
        ),
    ],
)
def test_unreliable_transcripts_request_clarification(changes, reason):
    assert reason in clarification_reasons(transcript(**changes))


def test_low_confidence_filler_word_does_not_block():
    words = [TranscriptWord(text="um", confidence=0.2)]
    assert clarification_reasons(transcript(words=words)) == []


def test_manual_language_choice_conflict_is_flagged():
    reasons = clarification_reasons(transcript(language="ha"), selected_language="yo")
    assert "selected_language_mismatch" in reasons


def test_query_keeps_original_transcript_verbatim_and_unconfirmed():
    text = "Ṣé ìdìbò ti bẹ̀rẹ̀ ní  Ibadan?\n"
    query = build_voice_query(transcript(text=text, language="yo"), user_confirmed=False)
    assert query.original_transcript == text
    assert query.original_language == "yo"
    assert query.user_confirmed_transcript is False
    assert query.retrieval_text_en is None


def test_clarification_is_resolved_only_by_user_confirmation():
    unsure = transcript(confidence=0.4)
    assert build_voice_query(unsure, user_confirmed=False).needs_clarification
    assert not build_voice_query(unsure, user_confirmed=True).needs_clarification


# --- grounded answer contract ----------------------------------------------


def test_statement_must_cite_supplied_evidence():
    with pytest.raises(ValidationError, match="not supplied"):
        GroundedVoiceResponse(
            **{
                **answer().model_dump(),
                "statements": [{"text": "Polls open.", "evidence_ids": [UUID(int=99)]}],
            }
        )


def test_verdict_label_only_allowed_on_published_reports():
    with pytest.raises(ValidationError, match="published reports"):
        answer(basis=AnswerBasis.UNDER_REVIEW, verification_label="CONTRADICTED")
    with pytest.raises(ValidationError, match="published_report_id"):
        answer(basis=AnswerBasis.PUBLISHED_REPORT, verification_label="CONTRADICTED")


def test_official_procedure_cannot_rest_on_unofficial_source():
    blog = source(BLOG, official=False, publisher="A blog")
    with pytest.raises(ValidationError, match="official sources only"):
        answer(sources=[blog])


def test_no_evidence_answer_carries_nothing_to_cite():
    with pytest.raises(ValidationError):
        GroundedVoiceResponse(
            **{
                **answer().model_dump(),
                "basis": AnswerBasis.NO_EVIDENCE,
            }
        )
    assert answer(basis=AnswerBasis.NO_EVIDENCE, sources=[]).statements == []


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Polling units in Kano open at 7:30.", "UNGROUNDED_NUMBER"),
        ("Polling units in Kano open at 8.", "UNGROUNDED_NUMBER"),
        ("Polling units in Lagos open at 8:30.", "UNGROUNDED_NAME"),
        ("See https://evil.example/x for details.", "FABRICATED_SOURCE_REFERENCE"),
    ],
)
def test_ungrounded_details_are_blocked(text, code):
    response = answer(text=text)
    assert code in grounding_issues(response)
    with pytest.raises(VoiceSafetyError):
        render_answer_text(response)


def test_number_is_not_grounded_by_a_longer_number():
    response = answer(text="Polling closes at 4:30 in Kano.")  # excerpt says 14:30
    assert "UNGROUNDED_NUMBER" in grounding_issues(response)


def test_grounded_statement_passes_and_exposes_protected_spans():
    response = answer()
    assert grounding_issues(response) == []
    assert protected_spans(response) == ["8:30", "Kano"]


# --- rendering: what is shown is what is spoken -----------------------------


def test_official_answer_names_source_and_date():
    text = render_answer_text(answer())
    assert text.startswith("Official guidance says: Polling units in Kano open at 8:30.")
    assert text.endswith("Source: INEC, published 5 January 2027.")


def test_under_review_never_sounds_like_a_verdict():
    text = render_answer_text(answer(basis=AnswerBasis.UNDER_REVIEW, high_impact=True))
    assert "still checking" in text and "true or false" in text
    for word in ("supports", "not correct", "false.", "fabricated", "verified"):
        assert word not in text.replace("true or false", "")
    assert "serious election matter" in text


def test_no_evidence_does_not_imply_false():
    text = render_answer_text(answer(basis=AnswerBasis.NO_EVIDENCE, sources=[]))
    assert "does not mean it is false or true" in text
    assert "Source:" not in text


def test_published_report_uses_reviewed_wording_and_keeps_label():
    response = answer(
        basis=AnswerBasis.PUBLISHED_REPORT,
        published_report_id=UUID(int=5),
        verification_label="INSUFFICIENT_EVIDENCE",
        high_impact=True,
    )
    text = render_answer_text(response)
    assert text.startswith("Our reviewed report did not find enough evidence")
    assert "does not mean it is false" in text
    assert "serious election matter" not in text  # already human-reviewed


def test_unknown_label_is_refused():
    response = answer(
        basis=AnswerBasis.PUBLISHED_REPORT,
        published_report_id=UUID(int=5),
        verification_label="REVIEW_REQUIRED",
    )
    with pytest.raises(VoiceSafetyError):
        render_answer_text(response)


def test_mock_answers_announce_test_data_and_have_no_confidence_numbers():
    text = render_answer_text(answer(mock=True))
    assert text.startswith("Test data, not a real answer.")
    assert not re.search(r"\b[01]\.\d", text) and "%" not in text


def test_non_english_framing_is_refused_until_native_reviewed():
    with pytest.raises(VoiceSafetyError, match="FRAMING_TEMPLATES_UNAVAILABLE"):
        render_answer_text(answer(answer_language="ha", machine_translated=True))


# --- speech synthesis -------------------------------------------------------


def test_speech_request_is_bound_to_the_exact_visible_text():
    text = render_answer_text(answer())
    request = speech_request(
        text,
        request_id=RID,
        language="en",
        provider="gemini-api",
        model="gemini-3.8-flash-tts",
        voice="Kore",
        approved_providers=frozenset({"gemini-api"}),
    )
    assert request is not None and request.text == text
    assert request.text_sha256 == hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.parametrize(
    ("language", "provider", "approved"),
    [
        ("en", "gemini-api", frozenset()),  # not approved yet
        ("yo", "gemini-api", frozenset({"gemini-api"})),  # not documented
        ("pcm", "gemini-api", frozenset({"gemini-api"})),  # not documented
    ],
)
def test_speech_falls_back_to_text_only(language, provider, approved):
    assert (
        speech_request(
            "Text.",
            request_id=RID,
            language=language,
            provider=provider,
            model="gemini-3.8-flash-tts",
            voice="Kore",
            approved_providers=approved,
        )
        is None
    )


def test_synthesis_result_must_explain_text_only():
    digest = "0" * 64
    with pytest.raises(ValidationError):
        SpeechSynthesisResult(
            request_id=RID, status="text_only", text_sha256=digest,
            provider="p", model="m", mock=False, elapsed_ms=0,
        )
    ok = SpeechSynthesisResult(
        request_id=RID, status="text_only", text_sha256=digest,
        text_only_reason="language_not_supported", provider="p", model="m",
        mock=False, elapsed_ms=0,
    )
    assert ok.audio_ref is None


# --- capability registry: no claim without evidence ------------------------


def test_every_support_claim_has_a_source():
    for cap in CAPABILITIES:
        if cap.status != "not_documented":
            assert cap.source_url and cap.source_url.startswith("https://")


def test_documented_coverage_matches_research():
    assert {c.language for c in CAPABILITIES if c.task == "stt" and documented("stt", c.language)} == {
        "en", "ha", "yo", "ig",
    }
    assert {c.language for c in CAPABILITIES if c.task == "tts" and documented("tts", c.language)} == {
        "en", "ha", "ig",
    }
    assert documented("stt", "pcm") == []
    assert documented("tts", "yo") == [] and documented("tts", "pcm") == []
