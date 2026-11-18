"""Citizen-message coverage from typed code registries, per message context.

Registries declare every code a component can emit. Two kinds of test keep
them honest:

* completeness: a source scan finds no literal code missing from a registry;
* coverage: every registered code resolves to an explicit message in the
  context where citizens would see it (never the context's fallback).

Question answering and voice have no reviewer and no submission, so their
messages must never promise review or mention a submission.
"""

import ast
import builtins
import re
from pathlib import Path
from typing import get_args

import pytest

from app.modules.ai.accessibility import (
    CONTEXT_CODE_TO_MESSAGE,
    CONTEXT_FALLBACK_MESSAGE,
    MESSAGES,
    catalogue_export,
    citizen_message,
    citizen_messages,
)
from app.modules.ai.grounding import GROUNDING_CODES
from app.modules.ai.jev_assessment import JEV_FALLBACK_CODES
from app.modules.ai.language import LANGUAGE_ERROR_CODES, LANGUAGE_REVIEW_REASONS
from app.modules.ai.providers.gemini import GEMINI_ERROR_CODES
from app.modules.ai.providers.jev import JEV_ERROR_CODES
from app.modules.ai.providers.qa import QA_PROVIDER_CODES
from app.modules.ai.qa import QA_LANGUAGE_FAILURE_PREFIX, QA_PIPELINE_CODES
from app.modules.ai.qa_validation import QA_VALIDATION_ERRORS, QA_VALIDATION_NOTES
from app.modules.ai.voice_policy import VOICE_SAFETY_CODES
from app.modules.ai.voice_schemas import ClarificationReason

MODULE = Path(__file__).parents[1]
IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
# QA drops this language reason before building diagnostics (qa.py, _language).
QA_FILTERED_LANGUAGE_REASONS = {"language_quality_unvalidated"}
QA_LANGUAGE_REASONS = set(LANGUAGE_REVIEW_REASONS) - QA_FILTERED_LANGUAGE_REASONS
# A failed detection is recorded as "language_<code>" for any detector error code.
QA_LANGUAGE_FAILURES = {
    QA_LANGUAGE_FAILURE_PREFIX + c
    for c in {*GEMINI_ERROR_CODES, *LANGUAGE_ERROR_CODES, "MOCK_FIXTURE_MISSING"}
}

REGISTRIES = {
    "submission": {
        "GEMINI_ERROR_CODES": set(GEMINI_ERROR_CODES),
        "LANGUAGE_REVIEW_REASONS": set(LANGUAGE_REVIEW_REASONS),
        "LANGUAGE_ERROR_CODES": set(LANGUAGE_ERROR_CODES),
        "JEV_ERROR_CODES": set(JEV_ERROR_CODES),
        "JEV_FALLBACK_CODES": set(JEV_FALLBACK_CODES),
    },
    "question_answer": {
        "GEMINI_ERROR_CODES": set(GEMINI_ERROR_CODES),
        "QA_PROVIDER_CODES": set(QA_PROVIDER_CODES),
        "QA_VALIDATION_ERRORS": set(QA_VALIDATION_ERRORS),
        "QA_VALIDATION_NOTES": set(QA_VALIDATION_NOTES),
        "QA_PIPELINE_CODES": set(QA_PIPELINE_CODES),
        "language reasons": QA_LANGUAGE_REASONS,
        "language failures": QA_LANGUAGE_FAILURES,
    },
    "voice": {
        "ClarificationReason": set(get_args(ClarificationReason)),
        "VOICE_SAFETY_CODES": set(VOICE_SAFETY_CODES),
    },
}
CASES = [
    (context, name, code)
    for context, registries in REGISTRIES.items()
    for name, codes in registries.items()
    for code in sorted(codes)
]


# --- coverage -----------------------------------------------------------------


@pytest.mark.parametrize(("context", "registry", "code"), CASES)
def test_every_registered_code_has_an_explicit_message(context, registry, code):
    table = CONTEXT_CODE_TO_MESSAGE[context]
    explicit = code in table or (
        context == "question_answer" and code.startswith(QA_LANGUAGE_FAILURE_PREFIX)
    )
    assert explicit, f"{registry}: {code} has no {context} message"
    assert citizen_message(code, context).key in MESSAGES


def test_registries_are_not_empty():
    for registries in REGISTRIES.values():
        for name, codes in registries.items():
            assert codes, name


# --- completeness: registries list every literal code in source ---------------

_EMITTERS = {"append", "extend", "_unavailable"}


def _literal_codes(path: Path) -> set[str]:
    """Identifier-shaped string literals passed to *Error(...), list.append/extend
    on reason/code/issue lists, ``_unavailable(...)`` or returned in a list."""
    found: set[str] = set()

    def take(node):
        items = node.elts if isinstance(node, (ast.List, ast.Tuple)) else [node]
        for item in items:
            if (
                isinstance(item, ast.Constant)
                and isinstance(item.value, str)
                and IDENTIFIER.match(item.value)
            ):
                found.add(item.value)
            elif isinstance(item, ast.JoinedStr) and not any(  # code family, not prose
                isinstance(v, ast.Constant) and re.search(r"\s", v.value) for v in item.values
            ):  # f"prefix_{...}": record the prefix
                head = item.values[0] if item.values else None
                if isinstance(head, ast.Constant) and IDENTIFIER.match(head.value):
                    found.add(head.value + "*")
                elif isinstance(head, ast.FormattedValue):  # f"{PREFIX}{...}"
                    found.add(ast.unparse(head.value) + "*")

    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            target = getattr(func, "value", None)
            target_name = getattr(target, "id", getattr(target, "attr", "")) if target else ""
            # Project error classes only; builtins like AssertionError carry prose.
            if name.endswith("Error") and not hasattr(builtins, name) and node.args or name == "_unavailable" and node.args:
                take(node.args[0])
            elif name in {"append", "extend"} and re.search(
                "reason|code|issue", target_name
            ):
                for arg in node.args:
                    take(arg)
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.List):
            take(node.value)
        elif isinstance(node, ast.Assign) and any(
            re.fullmatch(r"(?:\w+_)?code", getattr(name, "id", ""))
            for target in node.targets
            for name in ast.walk(target)
        ):  # code = "X" / code, retryable = table.get(..., ("X", True))
            for value in ast.walk(node.value):
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    take(value)
    return found


MODULE_REGISTRIES = {
    "grounding.py": set(GROUNDING_CODES),
    "qa_validation.py": set(QA_VALIDATION_ERRORS) | set(QA_VALIDATION_NOTES),
    "qa.py": set(QA_PIPELINE_CODES) | {"QA_LANGUAGE_FAILURE_PREFIX*"},
    "providers/qa.py": set(QA_PROVIDER_CODES) | set(GEMINI_ERROR_CODES),
    "providers/gemini.py": set(GEMINI_ERROR_CODES),
    "providers/jev.py": set(JEV_ERROR_CODES),
    "jev_assessment.py": set(JEV_FALLBACK_CODES),
    "language.py": set(LANGUAGE_REVIEW_REASONS) | set(LANGUAGE_ERROR_CODES),
    "voice_policy.py": set(get_args(ClarificationReason)) | set(VOICE_SAFETY_CODES),
}


@pytest.mark.parametrize(("module", "registry"), MODULE_REGISTRIES.items())
def test_registry_lists_every_literal_code_in_its_module(module, registry):
    literal = _literal_codes(MODULE / module)
    assert literal, f"scanner found nothing in {module}"
    assert literal - registry == set(), f"add to the {module} registry"


def test_jev_status_table_codes_are_registered():
    from app.modules.ai.providers.jev import _STATUS_ERRORS

    assert {code for code, _ in _STATUS_ERRORS.values()} <= set(JEV_ERROR_CODES)


def test_qa_still_filters_the_language_quality_reason():
    assert 'r != "language_quality_unvalidated"' in (MODULE / "qa.py").read_text()


# --- wording per context ------------------------------------------------------

PROMISE = re.compile(r"\b(?:person|review|reviewed|submission|saved|checked later)\b", re.IGNORECASE)


@pytest.mark.parametrize("context", ["question_answer", "voice"])
def test_no_reviewer_context_never_promises_review_or_a_submission(context):
    keys = {*CONTEXT_CODE_TO_MESSAGE[context].values(), CONTEXT_FALLBACK_MESSAGE[context]}
    for code in ["SOME_FUTURE_CODE", "language_SOMETHING", *CONTEXT_CODE_TO_MESSAGE[context]]:
        keys.add(citizen_message(code, context).key)
    for key in keys:
        assert not PROMISE.search(MESSAGES[key][1]), (context, key, MESSAGES[key][1])


@pytest.mark.parametrize(
    ("context", "code", "key"),
    [
        # The same code reads differently depending on where the citizen is.
        ("submission", "PROVIDER_TIMEOUT", "delay"),
        ("question_answer", "PROVIDER_TIMEOUT", "answer_unavailable"),
        ("submission", "FABRICATED_SOURCE_REFERENCE", "automatic_check_failed"),
        ("question_answer", "FABRICATED_SOURCE_REFERENCE", "answer_unavailable"),
        ("voice", "FABRICATED_SOURCE_REFERENCE", "answer_unavailable"),
        ("submission", "mock_output", "test_data"),
        ("question_answer", "mock_output", "test_data"),
        ("submission", "low_language_confidence", "language_unclear"),
        ("question_answer", "low_language_confidence", "choose_language"),
        ("question_answer", "language_RATE_LIMIT", "choose_language"),
        ("question_answer", "translation_rejected", "answer_not_translated"),
        ("question_answer", "evidence_truncated", "answer_limited"),
        ("question_answer", "INTERNAL_ERROR", "answer_unavailable"),
        ("submission", "INTERNAL_ERROR", "review_pending"),
        ("submission", "TIMEOUT", "automatic_check_failed"),
        ("submission", "JEV_DISABLED_OR_UNCONFIGURED", "automatic_check_failed"),
        ("voice", "low_transcription_confidence", "confirm_transcript"),
        ("voice", "empty_transcript", "confirm_transcript"),
        ("voice", "mock_transcription", "test_data"),
        ("voice", "UNREVIEWED_VERDICT", "answer_unavailable"),
    ],
)
def test_context_wording(context, code, key):
    assert citizen_message(code, context).key == key


def test_unknown_codes_fall_back_per_context_and_never_leak():
    for context, fallback in CONTEXT_FALLBACK_MESSAGE.items():
        message = citizen_message("SOME_FUTURE_INTERNAL_CODE", context)
        assert message.key == fallback and "SOME_FUTURE" not in message.text


def test_only_submissions_always_add_the_review_message():
    assert [m.key for m in citizen_messages([])] == ["review_pending"]
    assert citizen_messages([], "question_answer") == []
    assert citizen_messages([], "voice") == []
    qa = [m.key for m in citizen_messages(["PROVIDER_TIMEOUT", "mock_output"], "question_answer")]
    assert qa == ["test_data", "answer_unavailable"]


def test_default_context_is_unchanged_for_existing_callers():
    assert citizen_message("PROVIDER_TIMEOUT") == citizen_message("PROVIDER_TIMEOUT", "submission")
    assert citizen_messages(["mock_output"]) == citizen_messages(["mock_output"], "submission")


def test_unknown_context_is_rejected():
    with pytest.raises(ValueError):
        citizen_message("PROVIDER_TIMEOUT", "chat")


def test_export_carries_every_context():
    contexts = catalogue_export()["contexts"]
    assert set(contexts) == {"submission", "question_answer", "voice"}
    assert contexts["submission"]["codes"] == catalogue_export()["codes"]
    assert contexts["question_answer"]["always"] == []
