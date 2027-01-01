"""One more request after a short failure or a very slow reply. No service is contacted."""

import threading
import time
from http.cookiejar import CookieJar

import httpx
import pytest

from app.api.v1 import qa as qa_api
from app.core.config import Settings
from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers import connections, promptly
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.gemini import GeminiProviderError
from app.modules.ai.providers.promptly import SecondChanceLanguage, SecondChanceTranslation, beside, second_chance
from app.modules.ai.providers.qa import GeminiQAProvider, ResilientQAProvider


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(promptly, "PAUSE", 0.0)


class Service:
    """Each entry is the reply, an error, or seconds to wait before "late"."""

    def __init__(self, *turns):
        self.turns, self.calls, self.lock = list(turns), 0, threading.Lock()

    def __call__(self):
        with self.lock:
            turn = self.turns[self.calls]
            self.calls += 1
        if isinstance(turn, Exception):
            raise turn
        if isinstance(turn, float):
            time.sleep(turn)
            return f"after {turn}"
        return turn


BUSY = GeminiProviderError("PROVIDER_UNAVAILABLE", True)


def test_one_503_is_followed_by_one_more_request():
    service = Service(BUSY, "good")
    assert second_chance(service) == "good" and service.calls == 2


def test_never_a_third_request():
    service = Service(BUSY, GeminiProviderError("PROVIDER_UNAVAILABLE", True), "too late")
    with pytest.raises(ProviderError) as failure:
        second_chance(service, slow_after=5)
    assert failure.value.code == "PROVIDER_UNAVAILABLE" and service.calls == 2


@pytest.mark.parametrize("error", [
    ProviderError("PROVIDER_REJECTED"), ProviderError("RATE_LIMIT", True), ProviderError("SCHEMA_VALIDATION_ERROR"),
    ProviderError("PROVIDER_TIMEOUT", True), ValueError("a mistake in our own code")])
def test_other_failures_are_not_asked_again(error):
    service = Service(error, "never")
    with pytest.raises(type(error)):
        second_chance(service)
    assert service.calls == 1


def test_a_failure_that_took_long_is_not_asked_again(monkeypatch):
    monkeypatch.setattr(promptly, "MOMENTARY", 0.02)

    def slow_failure():
        time.sleep(0.05)
        raise BUSY

    with pytest.raises(ProviderError):
        second_chance(slow_failure)


def test_a_slow_request_is_overtaken_by_a_second_one():
    service = Service(0.6, "quick")
    started = time.monotonic()
    assert second_chance(service, slow_after=0.05) == "quick"
    assert service.calls == 2 and time.monotonic() - started < 0.5


def test_the_first_reply_still_counts_when_the_second_fails():
    service = Service(0.2, BUSY)
    assert second_chance(service, slow_after=0.05) == "after 0.2" and service.calls == 2


def test_a_quick_reply_costs_one_request():
    service = Service("good", "never")
    assert second_chance(service, slow_after=5) == "good" and service.calls == 1


def test_two_steps_beside_each_other_take_as_long_as_the_longer_one():
    started = time.monotonic()
    one, two = beside(Service(0.2)), beside(Service(0.2))
    assert (one(), two()) == ("after 0.2", "after 0.2") and time.monotonic() - started < 0.35
    with pytest.raises(ProviderError):
        beside(Service(BUSY))()


def test_translation_and_language_detection_get_the_second_chance():
    class Inner:
        provider, model, mock = "gemini", "m", False

        def __init__(self):
            self.translate = self.identify = lambda request, service=Service(BUSY, "good"): service()

    assert SecondChanceTranslation(Inner()).translate("x") == "good"
    assert SecondChanceLanguage(Inner()).identify("x") == "good"
    live = qa_api.get_qa_pipeline(Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", gemini_api_key="k"))
    assert isinstance(live.translation_pipeline.provider, SecondChanceTranslation)
    assert isinstance(live.language_pipeline.provider, SecondChanceLanguage)
    assert live.provider.slow_after == promptly.SLOW_TEXT


def test_the_question_model_is_asked_twice_at_most_for_one_slow_attempt():
    asked = []

    class Slow(GeminiQAProvider):
        def understand(self, request):
            asked.append(request)
            time.sleep(0.3 if len(asked) == 1 else 0)
            return promptly_reply

    from app.modules.ai.providers.qa import ProviderReply
    promptly_reply = ProviderReply(value="read")
    inner = Slow(GeminiConfig(api_key="k", model="m"))
    assert ResilientQAProvider(inner, slow_after=0.05).understand("q").value == "read" and len(asked) == 2
    asked.clear()
    assert ResilientQAProvider(inner).understand("q").value == "read" and len(asked) == 1


def test_a_slow_step_never_costs_more_requests_than_before():
    """A request beside a slow one uses up the second try. Then the backup model gets its turn."""
    asked = []

    class Down(GeminiQAProvider):
        def understand(self, request):
            asked.append(request)
            time.sleep(0.1)
            raise GeminiProviderError("PROVIDER_TIMEOUT", True)

    provider = Down(GeminiConfig(api_key="k", model="m"))
    for limits, most in (({"max_attempts": 2, "slow_after": 0.03}, 2), ({"max_attempts": 3, "slow_after": 0.03}, 3),
                         ({"max_attempts": 2}, 2)):
        asked.clear()
        with pytest.raises(ProviderError) as failure:
            ResilientQAProvider(provider, sleep=lambda _: None, **limits).understand("q")
        assert failure.value.code == "PROVIDER_TIMEOUT" and len(asked) == most


def test_a_reached_limit_is_not_made_worse_by_a_second_request_beside_it():
    asked = []

    class Full(GeminiQAProvider):
        def understand(self, request):
            asked.append(request)
            raise GeminiProviderError("RATE_LIMIT", True)

    with pytest.raises(ProviderError) as failure:
        ResilientQAProvider(Full(GeminiConfig(api_key="k", model="m")), max_attempts=2, slow_after=5,
                            sleep=lambda _: None).understand("q")
    assert failure.value.code == "RATE_LIMIT" and len(asked) == 2


def test_one_connection_is_shared_and_keeps_no_cookies(monkeypatch):
    monkeypatch.setattr(connections, "_client", None)
    with connections.client_for(None, 10) as (one, seconds), connections.client_for(None, 20) as (two, _):
        assert one is two and seconds == 10
    assert not one.is_closed and one.follow_redirects is False and one.trust_env is False
    assert isinstance(one.cookies.jar, CookieJar)
    request = httpx.Request("GET", "https://service.example/")
    one.cookies.extract_cookies(httpx.Response(200, headers={"set-cookie": "who=you; Path=/"}, request=request))
    assert not list(one.cookies.jar)
    one.close()
    with connections.client_for(None, 10) as (again, _):
        assert again is not one


def test_a_given_transport_never_uses_the_shared_connection():
    with connections.client_for(httpx.MockTransport(lambda _: httpx.Response(200)), 10) as (client, _):
        assert client is not connections._client
    assert client.is_closed
