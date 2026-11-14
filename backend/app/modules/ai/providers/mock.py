"""Exact fixture replay; never pretend heuristic output is model inference."""
from ..schemas import ModelTriage, TextInput
from .base import ProviderError

class MockProvider:
    provider = "fixture"
    model = "deterministic-fixture-v1"
    model_version = "1"
    mock = True

    def __init__(self, fixtures: dict[str, dict]):
        self.fixtures = {text: ModelTriage.model_validate(payload).model_dump(mode="json")
                         for text, payload in fixtures.items()}

    def triage(self, request: TextInput) -> ModelTriage:
        if request.text not in self.fixtures:
            raise ProviderError("MOCK_FIXTURE_MISSING")
        return ModelTriage.model_validate(self.fixtures[request.text])
