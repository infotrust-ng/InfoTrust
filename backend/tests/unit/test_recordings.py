"""A native speaker's recording is used only with an approved text, a signed form and an unchanged file."""

import importlib.util
import io
import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1 import voice as voice_api
from app.core.config import Settings, get_settings
from app.main import app
from app.modules.ai import prepared_texts as texts
from app.modules.ai import voice_trials
from app.services import recordings, storage
from app.services import voice as voice_service

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("voice_recordings", ROOT / "scripts/voice_recordings.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)
_guide = importlib.util.spec_from_file_location("recording_guide", ROOT / "scripts/recording_guide.py")
recording_guide = importlib.util.module_from_spec(_guide)
_guide.loader.exec_module(recording_guide)

CLIP = "president.ha"
TEXT = texts.PREPARED["president"].say["ha"]
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg reads the recordings")


def tone(seconds=5.0, loud=0.3) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(b"".join(int(32767 * loud * math.sin(i / 8)).to_bytes(2, "little", signed=True) for i in range(int(16_000 * seconds))))
    return out.getvalue()


@pytest.fixture(autouse=True)
def fresh():
    recordings.forget()
    yield
    recordings.forget()


@pytest.fixture
def settings(tmp_path):
    return Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", elevenlabs_api_key="x", voice_speak_hausa=True,
                    storage_backend="local", local_storage_dir=str(tmp_path / "private"), voice_audio_cache_mb=0)


@pytest.fixture
def store(settings):
    return storage.build_storage_from_settings(settings)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "from-the-phone").mkdir()
    (tmp_path / "form.pdf").write_bytes(b"signed")
    (tmp_path / "from-the-phone" / f"{CLIP}.wav").write_bytes(tone())
    return tmp_path / "from-the-phone"


def approve(monkeypatch, *clips):
    for clip in clips or (CLIP,):
        name, language = clip.rsplit(".", 1)
        monkeypatch.setitem(texts.APPROVED, clip, texts.code(name, language))


def put(store, folder, *more):
    return tool.main(["add", str(folder), "--speaker", "7", "--consent", str(folder.parent / "form.pdf"), "--signed", "2026-12-28", *more], store)


def heard(settings, text=TEXT, language="ha"):
    recordings.forget()
    return recordings.recorded_speech(text, language, settings)


# --- the whole way ------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_recording_is_played_for_exactly_its_text_and_no_speech_service_is_asked(monkeypatch, settings, store, folder):
    approve(monkeypatch)
    assert put(store, folder) == 0
    monkeypatch.setattr(voice_api, "get_speech_provider", lambda *_: type("None", (), {"provider": "x", "tts_model": "x", "tts_voice": "x"})())
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        binding = voice_service.bind_speech(TEXT, "ha", settings)
        reply = TestClient(app).post("/api/v1/voice/speak", json=binding)
    finally:
        app.dependency_overrides.pop(get_settings)
    assert reply.status_code == 200 and reply.content == store.get_object("voice-recordings/ha/president.wav")
    assert voice_service.bind_speech(TEXT + " Na gode.", "ha", settings) is None  # one word more was never recorded
    assert voice_service.bind_speech("Sannu.", "ha", settings) is None  # nor may the computer say anything else


@needs_ffmpeg
def test_the_private_storage_holds_the_form_and_no_name(monkeypatch, store, folder):
    approve(monkeypatch)
    put(store, folder)
    listed = json.loads(store.get_object(recordings.MANIFEST))
    assert set(listed[CLIP]) == {"code", "sha256", "made_by", "speaker", "consent_signed", "consent_sha256"}
    assert listed[CLIP]["speaker"] == "7" and store.get_object("voice-recordings/consent/speaker-7.pdf") == b"signed"


# --- what ends it -------------------------------------------------------------------------------

def _text_changed(monkeypatch, store):
    monkeypatch.setitem(texts.PREPARED["president"].ask, "ha", ("Yaushe ne?",))


def _page_changed(monkeypatch, store):
    monkeypatch.setitem(texts.PAGES, texts.CALENDAR, "another page")


def _approval_withdrawn(monkeypatch, store):
    monkeypatch.delitem(texts.APPROVED, CLIP)


def _approved_again_with_new_words(monkeypatch, store):
    _text_changed(monkeypatch, store)
    approve(monkeypatch)


def _sound_exchanged(monkeypatch, store):
    store.put_object("voice-recordings/ha/president.wav", tone(4), "audio/wav")


def _consent_missing(monkeypatch, store):
    listed = json.loads(store.get_object(recordings.MANIFEST))
    listed[CLIP].pop("consent_signed")
    tool.write(store, listed)


def _speaker_changed_their_mind(monkeypatch, store):
    assert tool.main(["remove", "--speaker", "7"], store) == 0
    with pytest.raises(storage.ObjectNotFound):
        store.get_object("voice-recordings/ha/president.wav")


@needs_ffmpeg
@pytest.mark.parametrize("change", [_text_changed, _page_changed, _approval_withdrawn, _approved_again_with_new_words, _sound_exchanged,
                                    _consent_missing, _speaker_changed_their_mind])
def test_a_change_silences_the_recording(monkeypatch, settings, store, folder, change):
    approve(monkeypatch)
    put(store, folder)
    assert heard(settings)
    change(monkeypatch, store)
    assert heard(settings) is None


def test_without_the_storage_answers_are_written(monkeypatch, settings):
    approve(monkeypatch)
    broken = settings.model_copy(update={"storage_backend": "s3", "s3_access_key": "", "s3_secret_key": ""})
    assert heard(broken) is None and voice_service.bind_speech(TEXT, "ha", broken) is None


def test_no_storage_is_asked_while_the_voice_is_off(monkeypatch, settings):
    approve(monkeypatch, *(f"{name}.ha" for name in texts.spoken_texts("ha")))
    monkeypatch.setattr(storage, "build_storage_from_settings", lambda _settings: pytest.fail("the storage was asked"))
    off = settings.model_copy(update={"voice_speak_hausa": False})
    assert voice_service.voice_status(off)["replies"]["by_language"]["ha"]["say_again"] is None


# --- what is taken in ---------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("sound,why", [(tone(loud=0.001), "almost silent"), (tone(), "too loud"), (tone(1), "too short"),
                                       (tone(60), "too long"), (b"no sound at all", "could not be read")])
def test_a_bad_recording_is_refused_and_nothing_is_added(monkeypatch, store, folder, capsys, sound, why):
    approve(monkeypatch, CLIP, "say-again.ha")
    (folder / "say-again.ha.wav").write_bytes(tone(3))
    if why == "too loud":
        sound = sound[:44] + b"".join((32767 if i % 9 < 5 else -32768).to_bytes(2, "little", signed=True) for i in range(80_000))
    (folder / f"{CLIP}.wav").write_bytes(sound)
    assert put(store, folder) == 1 and why in capsys.readouterr().err
    assert tool.listing(store) == {}


@needs_ffmpeg
def test_what_a_phone_writes_can_be_read(monkeypatch, settings, store, folder):
    approve(monkeypatch)
    old = folder / f"{CLIP}.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-i", old, "-c:a", "aac", folder / f"{CLIP}.M4A"], check=True)
    old.unlink()
    assert put(store, folder) == 0 and heard(settings)


@pytest.mark.parametrize("arguments,why", [
    (["--speaker", "7"], "signed form"), (["--speaker", "Musa", "--consent", "x", "--signed", "2026-12-28"], "not a name"),
    (["--computer"], "number"), (["--speaker", "7", "--consent", "x", "--signed", "2999-01-01"], "signed form")])
def test_no_consent_no_recording(store, folder, capsys, arguments, why):
    assert tool.main(["add", str(folder), *arguments], store) == 1 and why in capsys.readouterr().err
    assert tool.listing(store) == {}


def test_only_approved_texts_known_names_and_files_outside_the_repository(monkeypatch, store, folder, capsys):
    if shutil.which("ffmpeg"):
        assert put(store, folder) == 1 and "not approved yet" in capsys.readouterr().err
    (folder / "hello.ha.wav").write_bytes(tone())
    assert put(store, folder) == 1 and "no sentence with this name" in capsys.readouterr().err
    assert put(store, ROOT / "tests") == 1 and "inside the repository" in capsys.readouterr().err


@needs_ffmpeg
def test_a_computers_clip_needs_the_native_speaker_who_approved_it(monkeypatch, settings, store, folder):
    approve(monkeypatch)
    assert tool.main(["add", str(folder), "--computer", "--approved-by", "7"], store) == 0
    assert heard(settings) and json.loads(store.get_object(recordings.MANIFEST))[CLIP]["made_by"] == "computer"
    with pytest.raises(ValidationError):
        recordings.Recording(code="c", sha256="s", made_by="computer")


@needs_ffmpeg
def test_no_computers_clip_is_taken_or_played_in_igbo(monkeypatch, settings, store, folder, capsys):
    clip, text = "president.ig", texts.PREPARED["president"].say["ig"]
    approve(monkeypatch, clip)
    (folder / f"{CLIP}.wav").rename(folder / f"{clip}.wav")
    assert tool.main(["add", str(folder), "--computer", "--approved-by", "7"], store) == 1
    assert "no computer may speak Igbo" in capsys.readouterr().err
    assert put(store, folder) == 0 and heard(settings, text, "ig")  # a person may
    listed = json.loads(store.get_object(recordings.MANIFEST))
    entry = {key: listed[clip][key] for key in ("code", "sha256")} | {"made_by": "computer", "approved_by": "7"}
    store.put_object(recordings.MANIFEST, json.dumps({clip: entry}).encode(), "application/json")
    assert heard(settings, text, "ig") is None  # however it got onto the list


def test_a_recording_never_reaches_a_speech_service():
    for path in (ROOT / "app/services/recordings.py", ROOT / "scripts/voice_recordings.py"):
        source = path.read_text(encoding="utf-8")
        assert not any(word in source.lower() for word in ("elevenlabs", "gemini", "httpx", "requests"))


# --- switching a language on --------------------------------------------------------------------

def _live(**values):
    return Settings(app_env="production", enable_dev_auth=False, jwt_jwks_url="https://id.invalid/keys", jwt_issuer="https://id.invalid", jwt_audience="t", gemini_api_key="x", voice_speak_hausa=True, **values)


def test_on_the_live_site_a_switch_waits_for_three_real_speakers(monkeypatch):
    right = dict.fromkeys(texts.PREPARED, "right")
    assert _live().voice_speech_languages == ["en"]
    for results, passed in (({"1": right, "2": right}, False), ({"1": right, "2": right, "3": right | {"pvc": "repeat"}}, False),
                            ({"1": right, "2": right, "3": right, "4": {"pvc": "repeat"}}, True),
                            ({"1": right, "2": right, "3": right, "4": {"pvc": "wrong"}}, False)):
        monkeypatch.setitem(voice_trials.RESULTS, "ha", results)
        assert voice_trials.passed("ha") is passed
        assert ("ha" in _live().voice_speech_languages) is passed
    # Five questions say nothing about a computer's voice for every other answer.
    monkeypatch.setitem(voice_trials.RESULTS, "ha", {"1": right, "2": right, "3": right})
    assert _live().voice_computer_speaks == ["en"] and _live(voice_computer_languages="en, ha").voice_computer_speaks == ["en", "ha"]
    assert not _live(voice_computer_languages="en,yo").voice_computer_speaks[1:]


def test_no_language_has_passed_that_the_owner_has_not_marked():
    """Change this only together with ``RESULTS``, after the owner has said yes."""
    assert voice_trials.RESULTS == {}


def test_the_recording_guide_asks_for_exactly_the_words_that_are_used():
    guide = (ROOT.parent / "Docs/RECORDING_GUIDE.md").read_text(encoding="utf-8")
    assert guide == recording_guide.guide()
    for language in ("pcm", "ha", "yo", "ig"):
        part = guide.split(f"\n## {texts.LANGUAGES[language]}\n")[1].split("\n## ")[0]
        assert "Consent form" in part and "How to record" in part
        assert all(f"`{name}.{language}` | {text} |" in part for name, text in texts.spoken_texts(language).items())
