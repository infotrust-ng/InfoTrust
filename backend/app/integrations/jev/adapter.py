"""Typed JEV decision adapter constrained to supplied evidence context."""

from __future__ import annotations

from dataclasses import dataclass
from time import sleep

import httpx
from pydantic import ValidationError

from app.integrations.gemini.adapter import _mock_response
from app.schemas.assessment import (
    ClaimAssessmentInput,
    ClaimAssessmentOutput,
    ProviderResponse,
    ProviderStatus,
)
from app.schemas.common import VerificationLabel


class JEVError(RuntimeError):
    pass


@dataclass(frozen=True)
class JEVConfig:
    endpoint: str = ""
    api_key: str = ""
    version: str = "jev-system-one-v1"
    model: str = "jev-system-one-v1"
    prompt_version: str = "jev-routing-v1"
    timeout_seconds: float = 5.0
    max_retries: int = 2
    mock_mode: bool = False
    fallback_on_error: bool = True


class JEVAdapter:
    provider = "jev"

    def __init__(self, config: JEVConfig, client: httpx.Client | None = None) -> None:
        self.config = config
        self.client = client or httpx.Client(timeout=config.timeout_seconds)

    def assess(self, request: ClaimAssessmentInput) -> ClaimAssessmentOutput:
        if self.config.mock_mode:
            return self._output(_mock_response(request), ProviderStatus.MOCK)
        if not self.config.endpoint:
            return self._fallback("JEV endpoint is unavailable")

        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                headers = {"Accept": "application/json"}
                if self.config.api_key:
                    headers["Authorization"] = f"Bearer {self.config.api_key}"
                response = self.client.post(
                    self.config.endpoint,
                    headers=headers,
                    json={
                        "version": self.config.version,
                        "question": "Assess only the supplied claim and evidence context.",
                        "input": request.model_dump(mode="json"),
                    },
                    timeout=self.config.timeout_seconds,
                )
                if response.status_code in {429, 500, 502, 503, 504}:
                    raise JEVError(f"transient provider status {response.status_code}")
                response.raise_for_status()
                parsed = ProviderResponse.model_validate(response.json())
                allowed = {item.id for item in request.context_documents}
                if not set(parsed.evidence_ids) <= allowed:
                    raise JEVError("provider returned unknown evidence IDs")
                return self._output(parsed, ProviderStatus.SUCCESS)
            except (httpx.HTTPError, ValidationError, JEVError, ValueError, TypeError) as exc:
                last_error = exc
                if attempt < self.config.max_retries:
                    sleep(min(0.05 * (2**attempt), 0.2))
        if self.config.fallback_on_error:
            return self._fallback("JEV decision failed validation or was unavailable")
        raise JEVError("JEV decision failed") from last_error

    def _output(self, response: ProviderResponse, status: ProviderStatus) -> ClaimAssessmentOutput:
        return ClaimAssessmentOutput(
            **response.model_dump(),
            provider=self.provider,
            model_name="jev",
            model_version=self.config.version,
            prompt_version=self.config.prompt_version,
            jev_version=self.config.version,
            provider_status=status,
        )

    def _fallback(self, reason: str) -> ClaimAssessmentOutput:
        return ClaimAssessmentOutput(
            decision=VerificationLabel.UNVERIFIED,
            summary="JEV unavailable; ingestion can continue without a decision.",
            uncertainty=reason,
            evidence_ids=[],
            requires_human_review=True,
            provider=self.provider,
            model_name="jev",
            model_version=self.config.version,
            prompt_version=self.config.prompt_version,
            jev_version=self.config.version,
            provider_status=ProviderStatus.FALLBACK,
        )
