"""Opt-in AI execution envelope; existing triage contracts are unchanged."""

from pydantic import Field

from .providers.gemini import GeminiUsage
from .schemas import Contract, TriageResult


class TriageExecution(Contract):
    """Validated triage plus call-local usage; absent counts mean unknown."""

    result: TriageResult = Field(repr=False)
    usage: GeminiUsage | None = None
