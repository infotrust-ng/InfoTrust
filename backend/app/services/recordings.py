"""Recordings of native speakers, for the prepared answers, the "Did you mean" checks and fixed phrases.

They are kept in the private storage, never in the repository, with one list (``MANIFEST``) that
``scripts/voice_recordings.py`` writes. A recording is played only while

- a native speaker's approval of exactly this text holds (``prepared_texts.APPROVED``; it ends when
  the text or the page behind it changes, and an answer is not even offered then),
- the list says that the speaker agreed in writing to public use, and
- the sound is the very file that was put there.

A computer-made clip can be put there too, once a native speaker has approved that clip. Not in Igbo,
which only people may speak here. Nothing
here sends a recording to a speech service: a speaker's voice is never copied or imitated.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from app.core.config import Settings
from app.modules.ai import prepared_texts as texts
from app.services import storage
from app.services.speech_cache import speech_cache

logger = logging.getLogger(__name__)

FOLDER = "voice-recordings"
MANIFEST = f"{FOLDER}/manifest.json"
PEOPLE_ONLY = frozenset({"ig"})  # languages in which no computer's clip may be played
_KEEP_SECONDS = 300.0  # so a recording that is withdrawn is silent within five minutes
_RETRY_SECONDS = 60.0


class Recording(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str  # of the text that was read aloud
    sha256: str
    made_by: Literal["speaker", "computer"]
    speaker: str | None = None  # a number, never a name
    consent_signed: date | None = None
    consent_sha256: str | None = None  # of the signed form, which is in the private storage as well
    approved_by: str | None = None  # the native speaker who approved a computer's clip

    @model_validator(mode="after")
    def _may_be_used(self) -> Recording:
        if self.made_by == "speaker" and not (self.speaker and self.consent_signed and self.consent_sha256):
            raise ValueError("a speaker's recording needs their written consent")
        if self.made_by == "computer" and not self.approved_by:
            raise ValueError("a computer's clip needs a native speaker's approval")
        return self


def object_name(name: str, language: str) -> str:
    return f"{FOLDER}/{language}/{name}.wav"


def read_manifest(store: storage.ObjectStorage) -> dict[str, Recording]:
    """The list, without the entries that may not be used."""
    try:
        listed = json.loads(store.get_object(MANIFEST))
    except storage.ObjectNotFound:
        return {}
    found = {}
    for key, value in listed.items():
        try:
            found[key] = Recording.model_validate(value)
        except ValidationError:
            logger.warning("voice.recording.refused", extra={"voice": {"clip": key}})
    return found


_lock = threading.Lock()
_known: dict[tuple, tuple[float, dict[str, Recording]]] = {}


def forget() -> None:
    with _lock:
        _known.clear()


def _recordings(settings: Settings) -> dict[str, Recording]:
    where = (settings.storage_backend, settings.s3_endpoint_url, settings.s3_bucket, settings.local_storage_dir,
             settings.azure_storage_container)
    with _lock:
        until, found = _known.get(where, (0.0, {}))
        if time.monotonic() < until:
            return found
        try:
            found, wait = read_manifest(storage.build_storage_from_settings(settings)), _KEEP_SECONDS
        except Exception as error:  # noqa: BLE001 - without the storage there are no recordings, and answers are written
            logger.warning("voice.recordings.unavailable", extra={"voice": {"error_type": type(error).__name__}})
            found, wait = {}, _RETRY_SECONDS
        _known[where] = time.monotonic() + wait, found
        return found


def clip_name(text: str, language: str) -> str | None:
    """The name of this sentence, if it is one that can be recorded."""
    return next((name for name, words in texts.spoken_texts(language).items() if words == text), None)


def _usable(name: str, language: str, settings: Settings) -> Recording | None:
    if not texts.approved(name, language):
        return None
    recording = _recordings(settings).get(f"{name}.{language}")
    if recording and language in PEOPLE_ONLY and recording.made_by != "speaker":
        return None
    return recording if recording and recording.code == texts.code(name, language) else None


def is_recorded(text: str, language: str, settings: Settings) -> bool:
    name = clip_name(text, language)
    return name is not None and _usable(name, language, settings) is not None


def recorded_speech(text: str, language: str, settings: Settings) -> bytes | None:
    """The WAV file for exactly these words, or None."""
    name = clip_name(text, language)
    recording = _usable(name, language, settings) if name else None
    if recording is None:
        return None
    cache, key = speech_cache(settings), f"recording:{recording.sha256}"
    if cache is not None and (kept := cache.get(key)) is not None:
        return kept
    try:
        sound = storage.build_storage_from_settings(settings).get_object(object_name(name, language))
    except Exception as error:  # noqa: BLE001 - the answer is on the screen as well
        logger.warning("voice.recording.missing", extra={"voice": {"clip": name, "error_type": type(error).__name__}})
        return None
    if hashlib.sha256(sound).hexdigest() != recording.sha256:
        logger.warning("voice.recording.changed", extra={"voice": {"clip": f"{name}.{language}"}})
        return None
    if cache is not None:
        cache.put(key, sound)
    return sound
