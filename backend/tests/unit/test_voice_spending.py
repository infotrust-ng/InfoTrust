"""The spending limit must hold whatever the services do. Nothing here leaves the computer."""

import csv
import datetime
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from voice_spending import Meter, load  # noqa: E402

from app.modules.ai.providers.elevenlabs_voice import ElevenLabsVoiceProvider  # noqa: E402
from app.modules.ai.providers.spitch_voice import SpitchVoiceProvider  # noqa: E402
from app.modules.ai.providers.voice import GeminiVoiceProvider, VoiceProviderError  # noqa: E402

BEFORE, AFTER = datetime.date(2026, 12, 31), datetime.date(2027, 1, 1)


def service(answer, sent):
    def handle(request):
        sent.append(request)
        reply = answer(request)
        if isinstance(reply, Exception):
            raise reply
        return reply
    return httpx.MockTransport(handle)


def eleven(meter, model="eleven_v3"):
    return ElevenLabsVoiceProvider(api_key="x", tts_model=model, transport=meter)


def gemini(meter, tts="gemini-3.8-flash-tts"):
    return GeminiVoiceProvider(api_key="x", transcribe_model="gemini-3.5-transcribe", tts_model=tts, transport=meter)


def spoken(tokens):
    part = {"inlineData": {"mimeType": "audio/L16;rate=24000", "data": "AAAA"}}
    body = {"candidates": [{"content": {"parts": [part]}}]}
    return httpx.Response(200, json=body | ({"usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": tokens}} if tokens else {}))


def test_characters_are_priced_before_they_are_sent_and_the_limit_is_never_passed():
    sent = []
    meter = Meter(service(lambda _: httpx.Response(200, content=b"\0\0", headers={"character-cost": "100"}), sent), max_usd=0.05)
    voice = eleven(meter)
    for _ in range(6):  # 100 characters are $0.008
        voice.synthesize("a" * 100, "ha")
    assert meter.spent == pytest.approx(0.048) and meter.calls[0].credits == "100" and meter.calls[0].certain
    with pytest.raises(VoiceProviderError):
        voice.synthesize("a" * 100, "ha")
    assert len(sent) == len(meter.calls) == 6 and "limit of $0.05" in meter.stopped
    # Once stopped, nothing is sent any more, not even what would still fit.
    with pytest.raises(VoiceProviderError):
        voice.synthesize("a", "ha")
    assert len(sent) == 6


def test_a_speech_answer_is_set_aside_at_its_longest_and_then_counted_as_it_was():
    sent = []
    meter = Meter(service(lambda _: spoken(250), sent), max_usd=0.149, today=BEFORE)
    gemini(meter).synthesize("Kedu", "ig")
    assert meter.spent == pytest.approx((10 * 0.50 + 250 * 9.00) / 1e6)
    # The longest answer costs $0.1475: with what is spent, one more could pass the limit.
    with pytest.raises(VoiceProviderError):
        gemini(meter).synthesize("Kedu", "ig")
    assert len(sent) == 1


@pytest.mark.parametrize("answer", [
    lambda _: spoken(None),
    lambda _: httpx.ReadTimeout("slow"),
])
def test_what_cannot_be_known_counts_as_the_most_it_can_have_cost(answer):
    meter = Meter(service(answer, []), max_usd=1.0, today=BEFORE)
    try:
        gemini(meter).synthesize("Kedu", "ig")
    except VoiceProviderError:
        pass
    assert meter.spent > 0.147 and not meter.calls[0].certain


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 429])
def test_a_refusal_stops_everything_and_is_told_without_the_key(status):
    sent, key = [], "sk_0123456789abcdef0123456789abcdef"
    body = {"detail": {"status": "refused", "message": f"The key {key} (…{key[-8:]}) cannot use this voice."}}
    meter = Meter(service(lambda _: httpx.Response(status, json=body), sent))
    voice = ElevenLabsVoiceProvider(api_key=key, tts_model="eleven_v3", transport=meter)
    for _ in range(3):
        with pytest.raises(VoiceProviderError):
            voice.synthesize("Sannu", "ha")
    assert len(sent) == 1 and meter.spent == 0
    assert f"HTTP {status}" in meter.stopped and "cannot use this voice" in meter.stopped
    assert "eleven_v3" in meter.stopped and not any(key[n:n + 6] in meter.stopped + meter.calls[0].returned for n in range(len(key) - 5))


def test_what_a_service_does_not_bill_is_not_counted():
    # Google's billing page: errors are not billed. ElevenLabs does not say, so there it counts.
    google = Meter(service(lambda _: httpx.Response(503), []), max_usd=1.0, today=BEFORE)
    other = Meter(service(lambda _: httpx.Response(503), []), max_usd=1.0)
    for voice in (gemini(google), eleven(other)):
        with pytest.raises(VoiceProviderError):
            voice.synthesize("Sannu", "ha")
    assert (google.spent, google.calls[0].certain, google.stopped) == (0, True, "")
    assert other.spent > 0 and not other.calls[0].certain


def test_spitch_is_priced_by_the_second_and_its_key_is_never_told():
    sent, key = [], "sk_0123456789abcdef0123456789abcdef"
    replies = [httpx.Response(200, content=b"\0\0" * 48_000), httpx.Response(200, json={"text": "Sannu", "detected_language": "ha"}),
               httpx.Response(400, json={"detail": "Language 'pcm' is not supported."}), httpx.Response(402, json={"detail": f"No credit for {key}"})]
    meter = Meter(service(lambda _: replies.pop(0), sent), max_usd=1.0, languages_may_be_refused=True)
    voice = SpitchVoiceProvider(api_key=key, voice="amina", transport=meter)
    voice.synthesize("Sannu", "ha")
    assert meter.spent == pytest.approx(2 * 0.0014)
    meter.audio_seconds = 10.0
    voice.transcribe(b"x", "audio/ogg", "ha")
    assert meter.spent == pytest.approx(2 * 0.0014 + 10 * 0.00042) and meter.calls[1].language == "ha"
    for language in ("pcm", "ha", "yo"):  # a language is refused; then the credit is used up; then nothing is sent
        with pytest.raises(VoiceProviderError):
            voice.transcribe(b"x", "audio/ogg", language)
    assert len(sent) == 4 and "HTTP 402" in meter.stopped and key[3:] not in meter.stopped and "No credit" in meter.stopped


@pytest.mark.parametrize("status, words, goes_on", [
    (400, "Model 'eleven_v3' does not support language_code 'yo'.", True),
    (422, "unsupported_language", True),
    (400, "The text is empty.", False),
    (400, "API key not valid for this language.", False),
    (400, "Your plan does not support this language.", False),
    (401, "unsupported_language", False), (402, "unsupported_language", False), (403, "unsupported_language", False),
    (429, "unsupported_language: quota", False),
])
def test_only_a_refused_language_lets_the_rest_go_on_and_only_if_that_was_asked_for(status, words, goes_on):
    for allowed in (True, False):
        sent = []
        meter = Meter(service(lambda _: httpx.Response(status, json={"detail": {"message": words}}), sent), languages_may_be_refused=allowed)
        for _ in range(2):
            with pytest.raises(VoiceProviderError):
                eleven(meter).synthesize("Sannu", "ha")
        assert len(sent) == (2 if goes_on and allowed else 1) and bool(meter.stopped) is not (goes_on and allowed)
        assert words in meter.calls[0].returned  # kept either way


def test_the_number_of_calls_is_limited_when_a_service_is_down():
    sent = []
    meter = Meter(service(lambda _: httpx.Response(503), sent), max_calls=2)
    for _ in range(3):
        with pytest.raises(VoiceProviderError):
            eleven(meter).synthesize("Sannu", "ha")
    assert len(sent) == 2 and "2 calls" in meter.stopped


def test_listening_is_priced_by_the_length_of_the_recording():
    sent = []
    meter = Meter(service(lambda _: httpx.Response(200, json={"text": "Sannu"}), sent))
    meter.audio_seconds = 36.0
    eleven(meter).transcribe(b"x" * 100, "audio/ogg")
    assert meter.spent == pytest.approx(0.002) and meter.calls[0].model == "scribe_v3"
    meter.audio_seconds = None
    with pytest.raises(VoiceProviderError):
        eleven(meter).transcribe(b"x" * 100, "audio/ogg")
    assert len(sent) == 1 and "length" in meter.stopped


def test_the_newest_speech_model_is_counted_at_a_high_price():
    sent = []
    meter = Meter(service(lambda _: httpx.Response(200, content=b"\0\0"), sent), max_usd=0.05)
    body = {"model_id": "eleven_v4", "language_code": "yo", "inputs": [{"text": "a" * 100, "voice_id": "v"}]}
    with httpx.Client(transport=meter) as client:
        client.post("https://api.elevenlabs.io/v1/text-to-dialogue", json=body)
        assert meter.spent == pytest.approx(0.03) and (meter.calls[0].characters, meter.calls[0].language) == (100, "yo")
        with pytest.raises(httpx.ConnectError):  # another $0.03 would pass the limit
            client.post("https://api.elevenlabs.io/v1/text-to-dialogue", json=body)
    assert len(sent) == 1


def test_google_costs_twice_as_much_from_january():
    costs = []
    for day in (BEFORE, AFTER):
        meter = Meter(service(lambda _: spoken(1000), []), today=day)
        gemini(meter).synthesize("Kedu", "ig")
        costs.append(meter.spent)
    assert costs[1] == pytest.approx(2 * costs[0])


@pytest.mark.parametrize("address", ["https://api.infotrust.ng/api/v1/qa/ask", "http://api.elevenlabs.io/v1/speech-to-text",
                                     "https://api.elevenlabs.io/v1/voices/add"])
def test_no_other_address_can_be_reached(address):
    sent = []
    meter = Meter(service(lambda _: httpx.Response(200), sent), max_usd=1.0)
    with httpx.Client(transport=meter) as client, pytest.raises(httpx.ConnectError):
        client.post(address, content=json.dumps({"text": "x"}))
    assert sent == [] and "not allowed" in meter.stopped


def test_a_model_without_a_price_is_not_used():
    sent = []
    meter = Meter(service(lambda _: spoken(10), sent))
    with pytest.raises(VoiceProviderError):
        gemini(meter, tts="gemini-9-tts").synthesize("Kedu", "ig")
    assert sent == [] and "no price" in meter.stopped


def test_a_wrong_setting_is_named_without_its_value():
    class Keys(BaseModel):
        gemini_api_key: int

    with pytest.raises(SystemExit) as stop:
        load(lambda: Keys(gemini_api_key="a-secret"))
    assert "gemini_api_key" in str(stop.value) and "a-secret" not in str(stop.value)
    assert stop.value.__context__ is None and stop.value.__cause__ is None


def test_a_whole_trial_stops_at_the_limit_and_keeps_its_results(tmp_path):
    done = subprocess.run(
        [sys.executable, "scripts/voice_conversations.py", "--rehearse", "--trial", "--max-usd", "0.03", "--max-calls", "60",
         "--keep", str(tmp_path / "trial")], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 1 and "STOPPED" in done.stdout, done.stderr[-500:]
    with (tmp_path / "trial/calls.csv").open(encoding="utf-8-sig") as file:
        costs = [float(call["usd"]) for call in csv.DictReader(file)]
    assert costs and sum(costs) <= 0.03
    with (tmp_path / "trial/results.csv").open(encoding="utf-8-sig") as file:
        assert "STOPPED" in list(csv.DictReader(file))[-1]["problem"]
