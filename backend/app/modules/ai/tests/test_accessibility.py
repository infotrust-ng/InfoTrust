"""Citizen message catalogue, diagnostic separation and accessibility metadata."""

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import get_args
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.modules.ai import (
    LanguagePipeline,
    TextInput,
    TextPipeline,
    TranslationPipeline,
    TranslationRequest,
    evaluate_triage_escalation,
)
from app.modules.ai.accessibility import (
    CODE_TO_MESSAGE,
    CONTEXT_CODE_TO_MESSAGE,
    CONTEXT_FALLBACK_MESSAGE,
    FALLBACK_MESSAGE,
    MESSAGES,
    AccessibleText,
    CitizenMessage,
    accessible_original,
    accessible_translation,
    catalogue_export,
    citizen_message,
    citizen_messages,
    messages_for_escalation,
    messages_for_language,
    messages_for_translation,
    messages_for_triage,
)
from app.modules.ai.handoff import (
    CLAIM_VALIDATION_REVIEW_REASONS,
    ReviewEscalationReason,
)
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.language import MockLanguageProvider
from app.modules.ai.providers.mock import MockProvider
from app.modules.ai.providers.translation import MockTranslationProvider
from app.modules.ai.translation_schemas import Flag, TranslationFailure

MODULE = Path(__file__).parents[1]
EXTRACTION = json.loads((MODULE / "evaluation/fixtures/extraction.json").read_text())
BY_ID = {case["id"]: case for case in EXTRACTION}
CODE = r"^[A-Z][A-Z_]+$"


# Modules whose codes are declared in typed registries and checked per message
# context in test_message_registry.py (question answering and voice are not
# submissions, so their codes must not resolve to submission wording).
_REGISTRY_MODULES = {
    "accessibility.py",
    "grounding.py",
    "qa.py",
    "qa_validation.py",
    "voice_policy.py",
}


def _emitted_codes() -> set[str]:
    """Every literal reason/error code the submission-path source can emit."""
    import re

    codes: set[str] = set()
    for path in MODULE.rglob("*.py"):
        if "tests" in path.parts or path.name in _REGISTRY_MODULES:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            args = list(node.args)
            first = args[0] if args else None
            if (
                name.endswith("Error")
                and isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and re.match(CODE, first.value)
            ):
                codes.add(first.value)
            if name in {"append", "extend"} and isinstance(func, ast.Attribute):
                target = func.value
                target_name = getattr(target, "id", getattr(target, "attr", ""))
                if "reason" in target_name:
                    for arg in args:
                        items = arg.elts if isinstance(arg, (ast.List, ast.Tuple)) else [arg]
                        # Identifier-shaped strings only: reviewer prose such as
                        # JEV's "Grounding score ... is not conclusive." is not a code.
                        codes.update(
                            item.value
                            for item in items
                            if isinstance(item, ast.Constant)
                            and isinstance(item.value, str)
                            and re.match(r"^[A-Za-z][A-Za-z0-9_]*$", item.value)
                        )
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.List)
                and any("reason" in getattr(t, "id", "") for t in node.targets)
            ):
                codes.update(
                    e.value
                    for e in node.value.elts
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)
                )
    codes.update(r.value for r in ReviewEscalationReason)
    codes.update(CLAIM_VALIDATION_REVIEW_REASONS)
    codes.update(get_args(Flag))
    codes.update(get_args(TranslationFailure.model_fields["code"].annotation))
    return codes


def test_scan_finds_known_codes():
    # Guards the scanner itself against silently finding nothing.
    codes = _emitted_codes()
    for expected in [
        "triage_only",
        "attribution_scope_uncertain",
        "language_hint_conflict",
        "same_language_identity",
        "NEGATION_CONTEXT_LOSS",
        "TRUNCATED_RESPONSE",
        "prompt_injection",
    ]:
        assert expected in codes
    assert len(codes) >= 70


def test_every_emitted_code_has_a_citizen_message():
    missing = sorted(_emitted_codes() - set(CODE_TO_MESSAGE))
    assert not missing, f"add plain-English messages for: {missing}"


def test_every_code_points_to_a_real_message_and_every_message_is_used():
    used = set(CONTEXT_FALLBACK_MESSAGE.values())
    for table in CONTEXT_CODE_TO_MESSAGE.values():
        assert set(table.values()) <= set(MESSAGES)
        used.update(table.values())
    assert set(MESSAGES) - used == set()


@pytest.mark.parametrize("key", list(MESSAGES))
def test_catalogue_text_has_no_diagnostics_and_is_short(key):
    message = CitizenMessage(key=key, category=MESSAGES[key][0], text=MESSAGES[key][1])
    assert len(message.text.split()) <= 25
    assert message.text.endswith(".")


@pytest.mark.parametrize(
    "text",
    [
        "Confidence 0.62 for ha.",
        "Topic electoral_security.",
        "Error RATE_LIMIT occurred.",
        "Detected pcm with 62% certainty.",
        "Language und.",
    ],
)
def test_diagnostic_text_is_rejected(text):
    with pytest.raises(ValidationError):
        CitizenMessage(key="unclear", category="status", text=text)


def test_unknown_code_never_leaks():
    message = citizen_message("SOME_FUTURE_INTERNAL_CODE")
    assert message.key == FALLBACK_MESSAGE
    assert "SOME_FUTURE" not in message.text


def test_messages_are_deduplicated_and_order_independent():
    codes = ["uncertainty", "mock_output", "high_impact_topic", "model_uncertainty", "abstention"]
    forward = citizen_messages(codes)
    assert forward == citizen_messages(reversed(codes))
    keys = [m.key for m in forward]
    assert keys == ["test_data", "high_impact", "unable_to_decide", "unclear", "review_pending"]
    assert len(keys) == len(set(keys))


def test_review_message_is_always_present():
    assert citizen_messages([])[-1].key == FALLBACK_MESSAGE


def test_exported_json_matches_catalogue():
    exported = json.loads((MODULE / "accessibility_messages.en.json").read_text())
    assert exported == catalogue_export()
    assert json.loads(json.dumps(catalogue_export())) == catalogue_export()


# --- reviewer summary determinism -----------------------------------------


def _high_impact_result():
    case = BY_ID["hausa-negation-results"]
    payload = json.loads(json.dumps(case["expected"]))
    payload["relevance"]["topics"] = ["scam", "results", "electoral_security", "impersonation"]
    payload["relevance"]["rationale"] = "The supplied text concerns several topics."
    payload["language"]["confidence"] = 0.62
    provider = MockProvider({case["text"]: payload})
    return TextPipeline(provider).run(TextInput(content_id=UUID(int=1), text=case["text"]))


def test_escalation_summary_lists_topics_in_sorted_order():
    escalation = evaluate_triage_escalation(_high_impact_result())
    assert (
        "sensitive electoral topic(s): electoral_security, impersonation, results, scam."
        in escalation.escalation_summary
    )


def test_escalation_summary_is_identical_across_hash_seeds():
    script = (
        "import sys, json\n"
        f"sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
        "from test_accessibility import _high_impact_result\n"
        "from app.modules.ai import evaluate_triage_escalation\n"
        "e = evaluate_triage_escalation(_high_impact_result())\n"
        "print(json.dumps([e.escalation_summary, [str(r) for r in e.reasons]]))\n"
    )
    outputs = set()
    for seed in ("1", "2", "3", "4"):
        completed = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            check=True,
            cwd=MODULE.parents[2],
            env={"PYTHONHASHSEED": seed, "PATH": ""},
        )
        outputs.add(completed.stdout)
    assert len(outputs) == 1


def test_citizen_messages_never_carry_reviewer_diagnostics():
    escalation = evaluate_triage_escalation(_high_impact_result())
    # The reviewer summary keeps its diagnostics (unchanged behaviour)...
    assert "0.62" in escalation.escalation_summary
    assert "electoral_security" in escalation.escalation_summary
    # ...but the citizen view does not.
    for message in messages_for_escalation(escalation):
        assert "0.62" not in message.text
        assert "electoral_security" not in message.text
        assert message.text != escalation.escalation_summary
    keys = [m.key for m in messages_for_escalation(escalation)]
    assert "high_impact" in keys and "language_unclear" in keys


def test_escalation_policy_is_unchanged_by_messages():
    result = _high_impact_result()
    before = evaluate_triage_escalation(result)
    messages_for_triage(result)
    messages_for_escalation(before)
    after = evaluate_triage_escalation(result)
    assert before == after
    assert before.should_escalate and before.severity == "critical"
    assert result.requires_human_review and result.verification_performed is False


# --- accessibility metadata proposal --------------------------------------


def test_original_text_metadata_for_certain_hausa():
    case = BY_ID["hausa-attributed-schedule"]
    provider = MockProvider({case["text"]: case["expected"]})
    result = TextPipeline(provider).run(TextInput(content_id=UUID(int=1), text=case["text"]))
    text = accessible_original(result)
    assert text.text == case["text"]  # byte-identical, hooked letters intact
    assert (text.lang, text.language_certain, text.role) == ("ha", True, "original")
    assert text.machine_translated is False and text.requires_human_review is True
    assert "confidence" not in AccessibleText.model_fields


def test_uncertain_language_is_tagged_undetermined_not_guessed():
    result = _high_impact_result()  # confidence 0.62
    text = accessible_original(result)
    assert text.lang == "und" and text.language_certain is False
    assert text.languages == ["ha"]


TRANSLATION = json.loads((MODULE / "evaluation/fixtures/translation.json").read_text())


def _translated(case_id: str):
    case = next(c for c in TRANSLATION if c["id"] == case_id)
    request = TranslationRequest.model_validate_json(json.dumps(case["request"]))
    provider = MockTranslationProvider(
        {(request.original_text, request.source_language, request.target_language): case["response"]}
    )
    return request, TranslationPipeline(provider).run(request)


def test_translation_view_keeps_original_beside_translation():
    request, result = _translated("en-ha")
    view = accessible_translation(result)
    assert view.original.text == request.original_text
    assert (view.original.role, view.original.lang) == ("original", "en")
    assert view.translation is not None
    assert view.translation.text == result.translated_text
    assert (view.translation.lang, view.translation.translated_from) == ("ha", "en")
    assert view.translation.machine_translated is True
    keys = [m.key for m in view.messages]
    assert "test_data" in keys and "translation_review" in keys
    assert keys[-1] == FALLBACK_MESSAGE


class _FailingTranslator:
    provider, model, model_version, mock = "test", "test", None, False

    def __init__(self, code, retryable):
        self.error = ProviderError(code, retryable)

    def translate(self, request):
        raise self.error


def _failed(code, retryable):
    request = TranslationRequest(
        content_id=UUID(int=3),
        original_text="Ìdìbò kò bẹ̀rẹ̀.",
        source_language="yo",
        target_language="en",
    )
    return TranslationPipeline(_FailingTranslator(code, retryable)).run(request)


def test_retryable_failure_shows_original_only_with_delay_message():
    result = _failed("RATE_LIMIT", True)
    assert result.status == "failed"
    view = accessible_translation(result)
    assert view.translation is None
    assert view.original.text == "Ìdìbò kò bẹ̀rẹ̀."
    keys = [m.key for m in view.messages]
    assert "delay" in keys and "translation_failed" not in keys


def test_non_retryable_failure_says_original_is_shown():
    keys = [m.key for m in messages_for_translation(_failed("MALFORMED_RESPONSE", False))]
    assert "translation_failed" in keys and "delay" not in keys


def test_language_result_original_view_marks_mixed_language():
    text = "Amina talk say voting no start. Counting starts at 17:00."
    detection = {
        "primary": "pcm",
        "languages": ["pcm", "en"],
        "mixed": True,
        "confidence": 0.9,
        "uncertain": False,
    }
    result = LanguagePipeline(MockLanguageProvider({text: detection})).run(
        TextInput(content_id=UUID(int=5), text=text)
    )
    view = accessible_original(result)
    assert (view.lang, view.languages, view.mixed_language) == ("pcm", ["pcm", "en"], True)
    keys = [m.key for m in messages_for_language(result)]
    assert "mixed_language" in keys and "test_data" in keys
