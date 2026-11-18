"""Release guards for the integrated AI module.

Pins the defaults that must survive any merge: JEV off, voice synthesis off,
no mock provider reachable from configuration, and an unchanged public API
for the backend.
"""

import ast
import uuid
from pathlib import Path

import pytest

from app.modules import ai
from app.modules.ai.config import JEVConfig
from app.modules.ai.jev_assessment import JEVAssessmentPipeline
from app.modules.ai.providers.jev import create_jev_provider
from app.modules.ai.voice_policy import speech_request
from app.schemas.assessment import ClaimAssessmentInput, EvidenceContext

MODULE = Path(ai.__file__).parent
JEV_ENV = ("JEV_ENABLED", "JEV_API_KEY", "TYPESAFE_API_KEY", "JEV_ENDPOINT", "JEV_MODEL")


def _claim_with_evidence() -> ClaimAssessmentInput:
    evidence = EvidenceContext(
        id=uuid.UUID(int=1),
        excerpt="INEC fixed the Edo governorship election for 21 September 2024.",
        publisher="INEC",
        url="https://inecnigeria.org/edo",
        relevance_score=0.9,
    )
    return ClaimAssessmentInput(
        claim_id=uuid.UUID(int=7),
        claim_text="The Edo governorship election holds on 21 September 2024.",
        impact_level="medium",
        context_documents=[evidence],
    )


def test_jev_is_disabled_without_explicit_configuration(monkeypatch):
    for name in JEV_ENV:
        monkeypatch.delenv(name, raising=False)
    config = JEVConfig.from_env()
    assert config.enabled is False and create_jev_provider(config) is None
    monkeypatch.setenv("JEV_API_KEY", "key-without-enable-flag")
    assert create_jev_provider(JEVConfig.from_env()) is None


def test_disabled_jev_returns_unavailable_never_a_verdict(monkeypatch):
    for name in JEV_ENV:
        monkeypatch.delenv(name, raising=False)
    pipeline = JEVAssessmentPipeline(create_jev_provider(JEVConfig.from_env()))
    output = pipeline.assess(_claim_with_evidence())
    assert output.requires_human_review is True
    assert output.evidence_ids == []
    assert output.provider_status.value != "success"


@pytest.mark.parametrize("provider", ["google_chirp_3", "gemini_tts", "azure_speech"])
def test_speech_synthesis_is_off_until_a_provider_is_approved(provider):
    request = speech_request(
        "Polling units open at 8:30.", request_id=uuid.uuid4(), language="en",
        provider=provider, model="any", voice="any",
    )
    assert request is None


def test_no_production_code_constructs_a_mock_provider():
    offenders = []
    for path in MODULE.rglob("*.py"):
        if {"tests", "evaluation"} & set(path.parts):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if name.startswith("Mock") and name.endswith("Provider"):
                    offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


def test_no_speech_provider_sdk_is_imported():
    banned = ("google.cloud", "azure", "whisper", "transformers", "torch", "speech")
    for path in MODULE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = (
                [a.name for a in node.names] if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0
                else []
            )
            assert not any(n.startswith(banned) for n in names), (path.name, names)


# Names the backend imports today (app/services, app/workers, app/integrations, app/core).
BACKEND_IMPORTS = {
    "app.modules.ai": ["TextInput", "TextPipeline", "TriageExecution", "TriageResult",
                       "TranslationPipeline", "TranslationRequest", "TranslationResult",
                       "evaluate_triage_escalation"],
    "app.modules.ai.config": ["GeminiConfig", "KNOWN_RETIRED_MODELS"],
    "app.modules.ai.providers.base": ["ProviderError"],
    "app.modules.ai.providers.gemini": ["GeminiProvider"],
    "app.modules.ai.providers.translation": ["GeminiTranslationProvider"],
}


@pytest.mark.parametrize(("module", "names"), BACKEND_IMPORTS.items())
def test_backend_import_surface_is_unchanged(module, names):
    imported = __import__(module, fromlist=names)
    assert all(hasattr(imported, n) for n in names)


def test_package_exports_resolve_and_are_sorted():
    assert ai.__all__ == sorted(ai.__all__)
    assert all(hasattr(ai, name) for name in ai.__all__)


def test_package_root_exports_no_test_doubles():
    assert not [name for name in ai.__all__ if name.startswith("Mock")]
    assert not hasattr(ai, "MockJEVProvider")
