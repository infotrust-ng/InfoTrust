"""Reuse spoken audio for text that has already been spoken.

Speech costs voice credits on every call, and the same words are spoken again and
again: the reply to "thank you", and popular answers such as the election date.
Audio is kept only after it passed every check in ``voice.synthesize``, and a
cached copy is handed out only for a request that carries a valid speech token
for exactly that text, so the cache never speaks anything new.

The key is a hash of the provider, model, voice, language and exact text, so
changing the voice or the wording never reuses old audio. When the evidence
changes an answer, its text changes and so does the key. Kept in memory per
process, bounded by size and age, and never written to disk.
"""

from __future__ import annotations

import hashlib
import threading
import time
import weakref
from collections import OrderedDict

from app.core.config import Settings


def speech_key(provider: str, model: str, voice: str | None, language: str, text: str) -> str:
    material = "\n".join((provider, model, voice or "", language, text))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class SpeechCache:
    def __init__(self, max_bytes: int, max_age_seconds: float, clock=time.monotonic):
        self.max_bytes = max_bytes
        self.max_age_seconds = max_age_seconds
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored_at, audio = entry
            if self._clock() - stored_at > self.max_age_seconds:
                self._drop(key)
                return None
            self._entries.move_to_end(key)
            return audio

    def put(self, key: str, audio: bytes) -> None:
        # One long answer must not push out everything else.
        if len(audio) > self.max_bytes // 4:
            return
        with self._lock:
            if key in self._entries:
                self._drop(key)
            self._entries[key] = (self._clock(), audio)
            self._size += len(audio)
            while self._size > self.max_bytes:
                self._drop(next(iter(self._entries)))

    def _drop(self, key: str) -> None:
        _, audio = self._entries.pop(key)
        self._size -= len(audio)

    def __len__(self) -> int:
        return len(self._entries)


_caches: dict[int, tuple[weakref.ref, SpeechCache]] = {}
_caches_lock = threading.Lock()


def speech_cache(settings: Settings) -> SpeechCache | None:
    """The cache for these settings, or None when it is turned off."""
    if settings.voice_audio_cache_mb <= 0:
        return None
    key = id(settings)
    with _caches_lock:
        entry = _caches.get(key)
        if entry is not None and entry[0]() is settings:
            return entry[1]
        cache = SpeechCache(
            settings.voice_audio_cache_mb * 1024 * 1024, settings.voice_audio_cache_seconds
        )
        _caches[key] = (weakref.ref(settings, lambda _ref, k=key: _caches.pop(k, None)), cache)
        return cache
