"""Spitch hears and speaks the four Nigerian languages, and the usual services take over when it cannot.

The key was missing on 2026-12-29, so the real service has not been tried. Requests are checked against its
documentation of that day. Nothing here leaves the computer.
"""

import json
import logging
import re

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1 import voice as voice_api
from app.core.config import Settings, get_settings
from app.main import app
from app.modules.ai import local_phrases, prepared_texts
from app.modules.ai.providers.spitch_voice import LANGUAGES, SPECIAL_WORDS, SpitchVoiceProvider
from app.modules.ai.providers.voice import SynthesizedAudio, Transcript, VoiceProviderError
from app.modules.ai.question_match import match_question, nots
from app.modules.ai.spoken_language import fold
from app.services import voice as voice_service

KEY = "sk_spitch_0123456789abcdef"
ASKED = {code: prepared_texts.PREPARED["president"].ask[code][0] for code in LANGUAGES}
SOUND = b"\1\0" * 24_000


def _settings(**more) -> Settings:
    return Settings(**(dict(
        app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="xi", voice_token_secret="t",
        spitch_api_key=KEY, spitch_hears="pcm,ha,yo,ig", spitch_speaks="pcm,ha,yo,ig", voice_speak_pidgin=True,
        voice_speak_hausa=True, voice_speak_yoruba=True, voice_speak_igbo=True, voice_computer_languages="en,pcm,ha,yo") | more))


def _spitch(answer, sent=None, **more):
    def handle(request):
        if sent is not None:
            sent.append((request, request.read()))
        reply = answer(request)
        if isinstance(reply, Exception):
            raise reply
        return reply
    return SpitchVoiceProvider(**({"api_key": KEY, "voice": "amina", "transport": httpx.MockTransport(handle)} | more))


def _words(text):
    return lambda _request: httpx.Response(200, json={"request_id": "r", "text": text, "detected_language": "en"})


class Usual:
    """The service that is used now."""

    provider, tts_model, tts_voice = "elevenlabs", "eleven_v3", "v"

    def __init__(self, text="", language=None):
        self.text, self.language, self.told = text, language, []

    def transcribe(self, _audio, _mime, language=None, others=()):
        self.told.append(language)
        return Transcript(text=self.text, model="scribe_v3", language=self.language)

    def synthesize(self, _text, language):
        self.told.append(language)
        return SynthesizedAudio(pcm=b"\2\0" * 24_000, sample_rate_hz=24_000, model=self.tts_model)


FAILURES = {
    "a wrong key": lambda _: httpx.Response(401, json={"detail": f"bad key {KEY}"}),
    "no credit": lambda _: httpx.Response(402, json={"detail": "credit"}),
    "a language it refuses": lambda _: httpx.Response(400, json={"detail": "Unsupported language"}),
    "too many requests": lambda _: httpx.Response(429, headers={"Retry-After": "2"}),
    "out of order": lambda _: httpx.Response(503),
    "too slow": lambda _: httpx.ReadTimeout("slow"),
    "not reachable": lambda _: httpx.ConnectError("down"),
    "nothing": lambda _: httpx.Response(200, content=b""),
}


# --- what is sent ----------------------------------------------------------

@pytest.mark.parametrize("language", LANGUAGES)
def test_it_is_told_the_language_and_the_election_words(language):
    sent = []
    heard = _spitch(_words(f" {ASKED[language]} "), sent).transcribe(b"sound", "audio/ogg", language, ("en",))
    [(request, body)] = sent
    assert str(request.url) == "https://api.spitch.app/v1/transcriptions" and request.method == "POST"
    assert request.headers["authorization"] == f"Bearer {KEY}" and request.headers["x-data-retention"] == "false"
    fields = dict(re.findall(r'name="(\w+)"\r\n\r\n(.*?)\r\n--', body.decode()))
    assert fields == {"language": language, "special_words": ",".join(SPECIAL_WORDS[language])}
    assert b'name="content"; filename="recording.ogg"' in body and b"sound" in body
    # What it says about the language is not used: it was told.
    assert (heard.text, heard.language) == (ASKED[language], None)


@pytest.mark.parametrize("language", [None, "en", "fr"])
def test_it_never_listens_without_one_of_the_four_languages(language):
    sent = []
    with pytest.raises(VoiceProviderError, match="LANGUAGE_UNKNOWN"):
        _spitch(_words("x"), sent).transcribe(b"sound", "audio/ogg", language)
    assert not sent


def test_it_speaks_the_checked_words_and_keeps_nothing():
    sent = []
    made = _spitch(lambda _: httpx.Response(200, content=SOUND), sent).synthesize("Sannu", "ha")
    [(request, body)] = sent
    assert str(request.url) == "https://api.spitch.app/v1/speech" and request.headers["x-data-retention"] == "false"
    assert json.loads(body) == {"text": "Sannu", "language": "ha", "voice": "amina", "format": "pcm_s16le"}
    assert (made.pcm, made.sample_rate_hz) == (SOUND, 24_000)
    with pytest.raises(VoiceProviderError, match="MALFORMED"):
        _spitch(lambda _: httpx.Response(200, content=b"abc")).synthesize("Sannu", "ha")


def test_the_code_for_pidgin_can_be_changed():
    sent = []
    _spitch(_words("x"), sent, pidgin_code="pg").transcribe(b"sound", "audio/ogg", "pcm")
    assert b'name="language"\r\n\r\npg\r\n' in sent[0][1]


def test_the_special_words_are_the_projects_own_and_never_a_not():
    ours = {code: fold(" ".join([*(" ".join((*p.ask[code], p.say[code])) for p in prepared_texts.PREPARED.values()),
                                 *local_phrases.PHRASES[code].values(), "InfoTrust IReV BVAS PVC INEC"])) for code in LANGUAGES}
    for language, words in SPECIAL_WORDS.items():
        assert not [word for word in words if fold(word) not in ours[language]]
        assert not any(nots(word, language) or "," in word for word in words)


# --- when it is used -------------------------------------------------------

def test_a_key_alone_switches_nothing_on():
    """The private test needs the key in backend/.env. The site must stay as it is."""
    only_key = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="e", spitch_api_key=KEY)
    assert voice_service.build_spitch(only_key) is None and voice_api.get_spitch(only_key) is None
    for language in (None, "en", *LANGUAGES):
        assert not only_key.uses_spitch(language, to="hear") and not only_key.uses_spitch(language, to="speak")
        assert voice_service.build_voice_provider(only_key, language).provider == "elevenlabs"


def test_it_is_off_until_it_is_switched_on():
    plain = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x")
    assert (plain.spitch_api_key, plain.spitch_hears, plain.spitch_speaks) == ("", "", "")
    for off in (_settings(spitch_api_key=""), _settings(spitch_hears="", spitch_speaks="")):
        assert voice_service.build_spitch(off) is None
        assert voice_service.build_voice_provider(off, "ha").provider == "elevenlabs"
    one = _settings(spitch_speaks="ha")
    assert voice_api.get_speech_provider(one, "ha").provider == "spitch"
    assert voice_api.get_speech_provider(one, "yo").provider == voice_api.get_speech_provider(one, "en").provider == "elevenlabs"


def test_each_language_has_its_own_voice_and_the_usual_service_behind_it():
    settings = _settings()
    speakers = {code: voice_service.build_voice_provider(settings, code) for code in LANGUAGES}
    assert {code: s.tts_voice for code, s in speakers.items()} == {"pcm": "boma", "ha": "amina", "yo": "sade", "ig": "ngozi"}
    assert {s.backup.provider for s in speakers.values()} == {"elevenlabs"}


@pytest.mark.parametrize("bad", [{"spitch_hears": "en"}, {"spitch_speaks": "ha;yo"}, {"spitch_voices": "ha=amina"}])
def test_a_wrong_setting_is_refused(bad):
    with pytest.raises(ValidationError):
        _settings(**bad)


# --- hearing ---------------------------------------------------------------

def _hear(usual, spitch, **more):
    settings = more.pop("settings", None) or _settings()
    return voice_service.transcribe(usual, b"x" * 100, "audio/ogg", 1000, more.pop("language", None), settings, spitch=spitch, **more)


@pytest.mark.parametrize("language", LANGUAGES)
def test_in_a_conversation_it_hears_that_language(language):
    usual = Usual()
    heard = _hear(usual, _spitch(_words(ASKED[language])), hint=language)
    assert (heard.transcript, heard.language, heard.language_clear) == (ASKED[language], language, True)
    assert heard.model == "spitch-default" and usual.told == []


@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES)
def test_the_usual_service_hears_when_it_fails(failure, caplog):
    with caplog.at_level(logging.DEBUG):
        heard = _hear(Usual(ASKED["ha"], "ha"), _spitch(failure), hint="ha")
        final = _hear(Usual(ASKED["ha"], "ha"), _spitch(failure), language="ha")
    assert heard.transcript == final.transcript == ASKED["ha"] and heard.model == final.model == "scribe_v3"
    assert KEY not in caplog.text and ASKED["ha"] not in caplog.text


@pytest.mark.parametrize("written, said, language", [
    ("wen is di fresidenshal elekshon", "When is the presidential election?", "en"),  # somebody changed to English
    ("When is the presidential election?", "When is the presidential election?", "en"),
    ("spik inglish", "Speak English", "en"),
    ("igba wo ni", ASKED["yo"], "yo"),
    ("", ASKED["ha"], "ha"),
])
def test_words_that_are_not_clearly_in_that_language_are_heard_again_by_the_usual_service(written, said, language):
    usual = Usual(said, language)
    heard = _hear(usual, _spitch(_words(written)), hint="ha")
    assert (heard.transcript, heard.language, heard.model) == (said, language, "scribe_v3") and usual.told == ["ha"]


def test_an_unknown_language_is_found_by_the_usual_service_first():
    sent = []
    better = "Yaushe ne ranar zaɓen gwamna a wannan shekara?"
    usual = Usual("Yaushe ne ranar zaben gwamna wannan shekara?", "ha")
    heard = _hear(usual, _spitch(_words(better), sent))
    assert usual.told == [None] and len(sent) == 1 and b'name="language"\r\n\r\nha\r\n' in sent[0][1]
    assert (heard.transcript, heard.language, heard.model) == (better, "ha", "spitch-default")


@pytest.mark.parametrize("text, language", [
    (ASKED["yo"], "yo"),  # letter for letter one of the prepared questions
    ("When is the presidential election?", "en"),
    ("Ina?", None),  # not clear which language: the person is asked, and Spitch is not made to guess
])
def test_it_is_not_asked_when_that_is_no_use(text, language):
    sent = []
    assert _hear(Usual(text, language), _spitch(_words("x"), sent)).transcript == text and not sent


def test_a_language_that_is_not_named_is_heard_as_before():
    sent = []
    settings = _settings(spitch_hears="ha")
    assert _hear(Usual(ASKED["yo"], "yo"), _spitch(_words("x"), sent), hint="yo", settings=settings).model == "scribe_v3"
    assert not sent


@pytest.mark.parametrize("language, said", [
    ("pcm", "When dem no go do presidential election?"),
    ("ha", "Yaushe ne ba za a yi zaɓen shugaban ƙasa ba?"),
    ("yo", "Ìgbà wo ni kò ní sí ìdìbò ààrẹ?"),
    ("ig", "Kedu mgbe a gaghị eme ntuli aka onyeisi ala?"),
])
def test_a_not_that_it_heard_stays(language, said):
    heard = _hear(Usual(said, language), _spitch(_words(said)), hint=language)
    assert heard.transcript == said and match_question(said, language) is None


# --- through the application -----------------------------------------------

@pytest.fixture
def client(monkeypatch):
    def make(spitch, usual, **more):
        settings = _settings(**more)
        app.dependency_overrides[get_settings] = lambda: settings
        monkeypatch.setattr(voice_api, "get_voice_provider", lambda _settings: usual)
        monkeypatch.setattr(voice_api, "get_spitch", lambda _settings: spitch)
        spitch.backup = usual
        monkeypatch.setattr(voice_api, "get_speech_provider", lambda _settings, _language: spitch)
        return TestClient(app), settings
    yield make
    app.dependency_overrides.clear()


def test_a_recording_goes_to_it_with_the_language_of_the_conversation(client):
    browser, _ = client(_spitch(_words(ASKED["ig"])), Usual())
    reply = browser.post("/api/v1/voice/transcribe?hint=ig&duration_ms=1000", content=b"x" * 100, headers={"Content-Type": "audio/ogg"})
    assert reply.json()["data"]["transcript"] == ASKED["ig"] and reply.json()["data"]["model"] == "spitch-default"


def _say(browser, settings, text="Ranar 16 ga Janairu, 2027.", language="ha"):
    return browser.post("/api/v1/voice/speak", json={
        "text": text, "language": language, "speech_token": voice_service.mint_speech_token(text, language, settings)})


def test_an_answer_is_spoken_by_it_and_used_again(client):
    sent = []
    browser, settings = client(_spitch(lambda _: httpx.Response(200, content=SOUND), sent), Usual())
    assert _say(browser, settings).content[44:] == _say(browser, settings).content[44:] == SOUND and len(sent) == 1


@pytest.mark.parametrize("failure", [*FAILURES.values(), lambda _: httpx.Response(200, content=b"\1\0" * 24_000 * 60)],
                         ids=[*FAILURES, "far too long for the words"])
def test_the_usual_service_speaks_when_it_fails(client, failure):
    usual = Usual()
    browser, settings = client(_spitch(failure), usual)
    reply = _say(browser, settings)
    assert reply.status_code == 200 and reply.content[44:] == b"\2\0" * 24_000 and usual.told == ["ha"]


def test_the_backups_sound_is_not_kept_as_its_own(client):
    replies = [httpx.Response(503), httpx.Response(200, content=SOUND)]
    browser, settings = client(_spitch(lambda _: replies.pop(0)), Usual())
    assert _say(browser, settings).content[44:] == b"\2\0" * 24_000
    assert _say(browser, settings).content[44:] == SOUND


def test_it_changes_nothing_about_what_may_be_said(client):
    browser, settings = client(_spitch(lambda _: httpx.Response(200, content=SOUND)), Usual(), voice_speak_hausa=False)
    assert _say(browser, settings).status_code == 422  # this voice is off
    prepared = prepared_texts.PREPARED["president"].say["yo"]
    assert _say(browser, settings, prepared, "yo").status_code == 422  # only a recording or an approved clip may say it
    forged = browser.post("/api/v1/voice/speak", json={"text": "Zabe gobe ne.", "language": "yo", "speech_token": "v1.9999999999.no"})
    assert forged.status_code == 403
