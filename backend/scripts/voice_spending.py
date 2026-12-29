"""The spending limit for tests with real speech and answer services.

Every request to a paid service passes through ``Meter``, retries too. Before a request leaves,
the most it could possibly cost is set aside. If that could pass a limit, the request is not
sent, and neither is any later one. Afterwards the real use, as the service reports it, takes
the place of what was set aside. A request that a service refuses (a wrong key, a plan without that
voice, a quota that is used up) also stops everything, with the service's own words. Only the speech services can be
reached: any other address, such as the live site, is refused.
"""

from __future__ import annotations

import datetime
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import httpx
from pydantic import ValidationError

HOSTS = {"generativelanguage.googleapis.com": "gemini", "api.elevenlabs.io": "elevenlabs", "api.spitch.app": "spitch"}

# US dollars for a million tokens, in and out; the last pair is from 1 January 2027.
# https://ai.google.dev/gemini-api/docs/pricing, read on 2026-12-27.
GOOGLE = {
    "gemini-3.5-flash-lite": ((0.30, 2.50), (0.30, 2.50)),
    "gemini-3.8-flash": ((0.75, 3.75), (1.50, 7.50)),
    "gemini-3.5-transcribe": ((2.00, 12.00), (2.00, 12.00)),
    "gemini-transcribe-1": ((1.25, 7.50), (1.25, 7.50)),
    "gemini-3.8-flash-tts": ((0.50, 9.00), (1.00, 18.00)),
    "gemini-3.8-flash-lite-tts": ((0.50, 6.00), (1.00, 12.00)),
}
GOOGLE_RISE = datetime.date(2027, 1, 1)
# The most Google lets a speech model answer with; the text requests carry their own limit.
MOST_TOKENS_OUT = 16_384
# Eleven v3 and Scribe: given by the owner on 2026-12-27. Multilingual v2: the higher figure from
# search results on that day, not confirmed. Eleven v4 is listed at $0.08 (elevenlabs.io/pricing/api, read
# on 2026-12-28); nothing says what its dialogue address costs, so it is counted at almost four times that.
A_CHARACTER = {"eleven_v3": 0.08 / 1000, "eleven_multilingual_v2": 0.10 / 1000, "eleven_v4": 0.30 / 1000}
A_SECOND_HEARD = {"scribe_v3": 0.20 / 3600}
# On top of that, with words to listen for: $0.05 an hour (elevenlabs.io/pricing/api, read on 2026-12-29; the page about the
# address says 20%, which is less). Above 100 words there would be a least price for each recording.
KEY_TERMS_A_SECOND, MOST_KEY_TERMS = 0.05 / 3600, 100
# https://developers.spitch.app/pricing, read on 2026-12-29: a second of sound, made or heard.
SPITCH_SPOKEN, SPITCH_HEARD = 0.0014, 0.00042


# "Model 'eleven_v3' does not support language_code 'yo'": about a language, and not about the key, the plan or the bill.
_A_LANGUAGE = re.compile(r"unsupported_language|\b(?:not support|unsupported|invalid)\b[^.]{0,60}\blanguage"
                         r"|\blanguage\b.{0,80}\b(?:not supported|unsupported|invalid|input should be)\b", re.IGNORECASE)
_THE_ACCOUNT = re.compile(r"api[ _]?key|quota|billing|credit|payment|\bplan\b|subscription|permission", re.IGNORECASE)

T = TypeVar("T")


def load(settings: Callable[[], T]) -> T:
    """Reads the settings. The library's own error message would print the values, and they can be keys."""
    try:
        return settings()
    except ValidationError as error:
        names = [".".join(map(str, problem["loc"])) or "a combination of settings" for problem in error.errors()]
    raise SystemExit(f"backend/.env has a setting that is not valid: {', '.join(names)}")


@dataclass
class Call:
    service: str
    purpose: str  # "listening", "speaking" or "text"
    model: str
    step: str = ""
    language: str = ""  # the language a speech service was told, with the others that it may hear
    characters: int = 0
    audio_seconds: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    credits: str = ""  # what ElevenLabs says it took, if it does
    status: int | str = "no answer"
    seconds: float = 0.0
    usd: float = 0.0
    returned: str = ""  # the words a service heard or wrote, with the language it reported; or its error
    certain: bool = False  # False: the most it can have cost, because the real use is not known


class Meter(httpx.BaseTransport):
    """Counts, limits and prices the requests, and hands them to ``inner``."""

    def __init__(self, inner: httpx.BaseTransport, *, max_calls: int | None = None, max_usd: float | None = None,
                 today: datetime.date | None = None, languages_may_be_refused: bool = False):
        self.inner, self.max_calls, self.max_usd = inner, max_calls, max_usd
        self.languages_may_be_refused = languages_may_be_refused  # the refusal is kept in ``calls``, and the rest goes on
        self.after_rise = (today or datetime.datetime.now(datetime.UTC).date()) >= GOOGLE_RISE
        self.calls: list[Call] = []
        self.stopped = ""
        self.audio_seconds: float | None = None  # how long the recording is that is sent next
        self._lock = threading.Lock()

    @property
    def spent(self) -> float:
        """Never less than the real cost at the prices above."""
        return sum(call.usd for call in self.calls)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request.read()
        with self._lock:
            call = self._admit(request)
            self.calls.append(call)
        started = time.perf_counter()
        try:
            reply = self.inner.handle_request(request)
            body = reply.read()
        finally:
            call.seconds = time.perf_counter() - started
        call.status = reply.status_code
        self._settle(call, reply, body)
        call.returned = self._words(call, reply.status_code, body, request)
        if 400 <= reply.status_code < 500 and reply.status_code != 408 and not self._only_the_language(call):
            self.stopped = f"{call.service} refused {call.purpose} with {call.model}: HTTP {reply.status_code} {call.returned}"
        headers = [(name, value) for name, value in reply.headers.multi_items()
                   if name not in ("content-encoding", "content-length", "transfer-encoding")]
        return httpx.Response(reply.status_code, headers=headers, content=body)

    def _only_the_language(self, call: Call) -> bool:
        return (self.languages_may_be_refused and call.purpose in ("speaking", "listening") and call.status in (400, 422)
                and _A_LANGUAGE.search(call.returned) is not None and not _THE_ACCOUNT.search(call.returned))

    # --- before ---------------------------------------------------------

    def _admit(self, request: httpx.Request) -> Call:
        if not self.stopped:
            call, why = self._most(request)
            if why:
                self.stopped = why
            elif self.max_calls is not None and len(self.calls) >= self.max_calls:
                self.stopped = f"the limit of {self.max_calls} calls was reached"
            elif self.max_usd is not None and self.spent + call.usd > self.max_usd:
                self.stopped = (f"the next call could cost up to ${call.usd:.4f}; with ${self.spent:.4f} spent, "
                                f"that could pass the limit of ${self.max_usd:.2f}")
            else:
                return call
        # The application takes this for a service that cannot be reached.
        raise httpx.ConnectError("not sent", request=request)

    def _most(self, request: httpx.Request) -> tuple[Call | None, str]:
        """What is asked, with the most it can cost; or why it must not be sent."""
        service = HOSTS.get(request.url.host) if request.url.scheme == "https" else None
        path = request.url.path
        if service == "gemini" and (found := re.fullmatch(r"/v1beta/models/([\w.-]+):generateContent", path)):
            payload = json.loads(request.content)
            setup, model = payload.get("generationConfig", {}), found[1]
            if model not in GOOGLE:
                return None, f"there is no price for {model}"
            texts = [part.get("text", "") for block in (payload.get("systemInstruction", {}), *payload["contents"])
                     for part in block.get("parts", [])]
            call = Call(service, "text", model, step=setup.get("responseJsonSchema", {}).get("title", ""))
            # A token is at least one byte.
            most_in = len(("".join(texts) + json.dumps(setup, ensure_ascii=False)).encode())
            if "AUDIO" in setup.get("responseModalities", []):
                call.purpose, call.characters = "speaking", len("".join(texts))
            elif not call.step:
                if self.audio_seconds is None:
                    return None, "the length of a recording was not known"
                call.purpose, call.audio_seconds = "listening", self.audio_seconds
                most_in += int(50 * self.audio_seconds) + 50  # twice Google's 25 tokens a second
            call.usd = self._google(model, most_in, setup.get("maxOutputTokens", MOST_TOKENS_OUT))
            return call, ""
        if service == "elevenlabs" and re.fullmatch(r"/v1/(text-to-speech/[\w-]+|text-to-dialogue)", path):
            payload = json.loads(request.content)
            text = payload["text"] if "text" in payload else "".join(line["text"] for line in payload["inputs"])
            call = Call(service, "speaking", payload["model_id"], characters=len(text), language=payload.get("language_code", ""))
            if call.model not in A_CHARACTER:
                return None, f"there is no price for {call.model}"
            call.usd = call.characters * A_CHARACTER[call.model]
            return call, ""
        if service == "elevenlabs" and path == "/v1/speech-to-text":
            found = re.search(rb'name="model_id"\r\n\r\n([\w.-]+)\r\n', request.content)
            model = found[1].decode() if found else "an unknown model"
            if model not in A_SECOND_HEARD:
                return None, f"there is no price for {model}"
            if self.audio_seconds is None:
                return None, "the length of a recording was not known"
            told = re.findall(rb'name="(?:secondary_)?language_codes?"\r\n\r\n([\w-]+)\r\n', request.content)
            call = Call(service, "listening", model, audio_seconds=self.audio_seconds, language=" ".join(code.decode() for code in told))
            key_terms = request.content.count(b'name="keyterms"')
            if key_terms > MOST_KEY_TERMS:
                return None, f"there is no price for {key_terms} key terms"
            call.usd = call.audio_seconds * (A_SECOND_HEARD[model] + (KEY_TERMS_A_SECOND if key_terms else 0))
            return call, ""
        if service == "spitch" and path == "/v1/speech":
            payload = json.loads(request.content)
            call = Call(service, "speaking", "spitch-default", characters=len(payload["text"]), language=payload.get("language", ""))
            call.usd = (call.characters / 5 + 5) * SPITCH_SPOKEN  # much slower than anybody speaks
            return call, ""
        if service == "spitch" and path == "/v1/transcriptions":
            if self.audio_seconds is None:
                return None, "the length of a recording was not known"
            told = re.search(rb'name="language"\r\n\r\n([\w-]+)\r\n', request.content)
            call = Call(service, "listening", "spitch-default", audio_seconds=self.audio_seconds, language=told[1].decode() if told else "")
            call.usd = call.audio_seconds * SPITCH_HEARD
            return call, ""
        return None, f"a request to {request.url.host}{path} is not allowed"

    def _google(self, model: str, tokens_in: int, tokens_out: int) -> float:
        dollars_in, dollars_out = GOOGLE[model][self.after_rise]
        return (tokens_in * dollars_in + tokens_out * dollars_out) / 1e6

    # --- after ----------------------------------------------------------

    @staticmethod
    def _words(call: Call, status: int, body: bytes, request: httpx.Request) -> str:
        if status != 200:
            text = " ".join(body[:2000].decode("utf-8", "replace").split())
            for name in ("x-goog-api-key", "xi-api-key", "authorization"):  # never the key, whole or in part
                key = request.headers.get(name, "").removeprefix("Bearer ")
                for size in range(len(key), 5, -1):
                    for start in range(len(key) - size + 1):
                        text = text.replace(key[start:start + size], "[key]")
            return text
        if call.purpose == "speaking":
            return ""
        try:
            data = json.loads(body)
            if call.service == "elevenlabs":
                return json.dumps({name: data.get(name) for name in ("text", "language_code", "language_probability")}, ensure_ascii=False)
            if call.service == "spitch":
                return json.dumps({name: data.get(name) for name in ("text", "detected_language")}, ensure_ascii=False)
            return "".join(part.get("text", "") for part in data["candidates"][0]["content"]["parts"])
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return "not readable"

    def _settle(self, call: Call, reply: httpx.Response, body: bytes) -> None:
        if 400 <= reply.status_code < 500:
            call.usd, call.certain = 0.0, True  # refused: nothing was made
        elif reply.status_code >= 500 and call.service == "gemini":
            # "HTTP 4xx or 5xx error: not billed" (Google's billing page, read on 2026-12-29).
            call.usd, call.certain = 0.0, True
        elif reply.status_code != 200:
            return  # it may have been charged
        elif call.service == "spitch":
            if call.purpose == "speaking":
                call.usd = len(body) / 48_000 * SPITCH_SPOKEN
            call.certain = True
        elif call.service == "elevenlabs":
            call.credits, call.certain = reply.headers.get("character-cost", ""), True
        else:
            try:
                used = json.loads(body)["usageMetadata"]
                counts = [used["promptTokenCount"], used.get("candidatesTokenCount", 0), used.get("thoughtsTokenCount", 0)]
            except (ValueError, KeyError, TypeError):
                return
            if all(isinstance(count, int) and count >= 0 for count in counts):
                call.tokens_in, call.tokens_out = counts[0], counts[1] + counts[2]
                call.usd, call.certain = self._google(call.model, call.tokens_in, call.tokens_out), True
