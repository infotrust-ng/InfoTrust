"""Hearing a sentence, hearing it again with a better hint, and saying that it was not understood."""

import re

import pytest

from app.core.config import Settings
from app.modules.ai.local_phrases import PHRASES
from app.modules.ai.providers.voice import Transcript, VoiceProviderError
from app.modules.ai.spoken_language import LANGUAGES, language_to_try, makes_sense, words_of
from app.services import voice as voice_service

DUTCH = "Ik bouw niet in die boare."  # what Scribe wrote down for a Yoruba question
HEBREW = "\u05e9\u05de\u05d9 \u05e7\u05d5\u05dc\u05d3\u05d9 \u05d1\u05d5\u05e4\u05d5\u05df."  # and for the other one
YORUBA = "Ìgbà wo ni ìdìbò ààrẹ?"
HAUSA = "Yaushe ne zaɓen shugaban ƙasa?"


class Service:
    """Hears the next line each time, and remembers what it was told to expect."""

    provider = "elevenlabs"

    def __init__(self, *lines):
        self.lines, self.told = list(lines), []

    def transcribe(self, _audio, _mime, language=None, others=()):
        self.told.append((language, others))
        line = self.lines.pop(0)
        if isinstance(line, Exception):
            raise line
        text, reported = line
        return Transcript(text=text, model="scribe_v3", language=reported if reported in LANGUAGES else None,
                          foreign=reported not in (None, *LANGUAGES))


def _hear(service, hint=None, language=None):
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="xi-test")
    return voice_service.transcribe(service, b"x" * 100, "audio/webm", 1000, language, settings, hint=hint)


def test_a_first_recording_is_heard_without_expecting_anything():
    service = Service((HAUSA, "ha"))
    heard = _hear(service)
    assert (heard.transcript, heard.language, heard.language_clear, heard.understood) == (HAUSA, "ha", True, True)
    assert service.told == [(None, ())]


def test_in_a_conversation_its_language_is_expected_and_the_others_are_allowed():
    service = Service((HAUSA, "ha"))
    assert _hear(service, hint="ha").language == "ha"
    assert service.told == [("ha", ("en", "pcm", "yo", "ig"))]


@pytest.mark.parametrize(("hint", "said", "reported", "language"), [
    ("ha", "When is the presidential election?", "en", "en"),
    ("ha", YORUBA, "yo", "yo"),
    ("en", HAUSA, "ha", "ha"),
    ("yo", "Kedu mgbe a ga-eme ntuli aka onyeisi ala?", "ig", "ig"),
    ("ig", "When dem go do presidential election?", "en", "pcm"),
    # The service may name the language it was told to expect. The words still decide.
    ("ha", "When is the presidential election?", "ha", "en"),
    ("en", YORUBA, "en", "yo"),
])
def test_an_expected_language_never_holds_back_a_switch(hint, said, reported, language):
    service = Service((said, reported))
    heard = _hear(service, hint=hint)
    assert (heard.language, heard.language_clear, heard.understood) == (language, True, True)
    assert len(service.told) == 1


@pytest.mark.parametrize("nonsense", [(DUTCH, "nld"), (HEBREW, "heb"), (HEBREW, "yo")])
def test_nonsense_is_listened_to_once_more_with_a_hint(nonsense):
    service = Service(nonsense, (YORUBA, "yo"))
    heard = _hear(service)
    assert (heard.transcript, heard.language, heard.language_clear, heard.understood) == (YORUBA, "yo", True, True)
    assert service.told == [(None, ()), ("yo", ("en", "pcm", "ha", "ig"))]


@pytest.mark.parametrize(("without", "with_hint", "language", "understood"), [
    # What Scribe wrote down for the trial's four recordings on 2026-12-27, first without a hint and then with one.
    (("Yauchen ezayan sugoban kasa.", "eus"), ("Yaushe ne za a yi shugaban ƙasa?", "ha"), "ha", True),
    (("Shin bazan iya yin zai a madadin wani mutum ba?", "fil"), None, "ha", True),
    ((DUTCH, "nld"), ("Igba wo ni idibo aare?", "yo"), "yo", True),
    # The "not" was lost here. The person is asked to say it again.
    (("שמי קולדי בופון אלומירן.", "heb"), ("¿Qué me cole dibofun elomiran?", "yo"), None, False),
])
def test_what_the_real_service_heard_is_put_right_or_asked_again(without, with_hint, language, understood):
    service = Service(without, *([with_hint] if with_hint else []))
    heard = _hear(service)
    assert heard.understood is understood and len(service.told) == (2 if with_hint else 1)
    if understood:
        assert (heard.language, heard.transcript) == (language, (with_hint or without)[0])


def test_the_few_words_that_were_heard_choose_the_hint():
    service = Service(("Yau shi ne zan shuga ban ƙasa.", "spa"), (HAUSA, "ha"))
    assert _hear(service).transcript == HAUSA
    assert [told[0] for told in service.told] == [None, "ha"]


def test_a_hint_that_gave_nonsense_is_not_tried_again():
    service = Service((DUTCH, "nld"), (HAUSA, "ha"))
    assert _hear(service, hint="yo").language == "ha"
    assert [told[0] for told in service.told] == ["yo", "ha"]


@pytest.mark.parametrize("second", [
    (DUTCH, "nld"), ("", None), (HEBREW, "yo"), VoiceProviderError("PROVIDER_TIMEOUT", True), VoiceProviderError("RATE_LIMIT", True)])
def test_what_is_still_nonsense_is_reported_and_not_tried_a_third_time(second):
    service = Service((DUTCH, "nld"), second)
    heard = _hear(service)
    assert (heard.understood, heard.language_clear) == (False, False)
    assert len(service.told) == 2


def test_the_same_nonsense_twice_is_still_nonsense():
    said = "Mi bodu wanle furuka simado."
    service = Service((said, "yo"), (said, "ha"))
    heard = _hear(service, hint="yo")
    assert (heard.understood, len(service.told)) == (False, 2)


def test_silence_is_not_listened_to_again():
    service = Service(("", None))
    heard = _hear(service, hint="ha")
    assert (heard.transcript, heard.understood, len(service.told)) == ("", True, 1)


def test_a_failure_of_the_first_listening_is_still_a_failure():
    with pytest.raises(voice_service.VoiceUnavailable):
        _hear(Service(VoiceProviderError("PROVIDER_TIMEOUT", True)), hint="ha")


def test_a_language_chosen_for_good_is_not_questioned():
    service = Service((DUTCH, "nld"))
    heard = _hear(service, language="yo")
    assert (heard.language, heard.understood, service.told) == ("yo", True, [("yo", ())])


@pytest.mark.parametrize("text", [
    "Lagos", "INEC", "2027", "Okay", "Yes", "Akwa Ibom", "PVC", "Hausa", "Speak Hausa", "Mu yi magana da Turanci",
    "Polls close at 4:00 PM on election day.", "Each BVAS machine serves up to 1,250 voters.",
    "Dakata", "Kuma", YORUBA, HAUSA, "Governorship nko?", "Wetin be PVC?", "Amina ta ce ba a sanar da sakamakon ba.",
])
def test_ordinary_words_make_sense_even_when_the_service_is_unsure(text):
    assert makes_sense(text, unsure=True)


@pytest.mark.parametrize("text", [DUTCH, HEBREW, "Cuando es la eleccion presidencial", "Ik weet niet wat dit is"])
def test_another_language_does_not_make_sense(text):
    assert not makes_sense(text, foreign=True)


@pytest.mark.parametrize(("text", "guess", "tried", "better"), [
    (DUTCH, None, None, "yo"), (DUTCH, None, "yo", "ha"), (DUTCH, "ig", None, "ig"), (DUTCH, "ig", "ig", "yo"),
    ("Yau shi ne zan shuga ban ƙasa.", "en", "en", "ha"),
])
def test_the_next_hint(text, guess, tried, better):
    assert language_to_try(text, guess, tried) == better


def test_asking_to_repeat_cannot_be_taken_for_a_command():
    """InfoTrust may hear the end of its own sentence. "Say it again" is a command."""
    commands = re.compile(r"(?:say (?:that|it) again|come again|repeat|(?:talk|say|yarn) am again|(?:ka )?(?:sake fada|maimaita)"
                          r"|tun (?:un )?so|kwu(?:o|ghachi))")
    for text in (voice_service.SAY_AGAIN_REPLY, *(phrases["say_again"] for phrases in PHRASES.values())):
        assert not commands.search(" ".join(words_of(text))), text
