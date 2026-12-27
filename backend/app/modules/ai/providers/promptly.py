"""Keep a spoken conversation moving when an outside service is slow or fails for a moment.

In the paid trial of 2026-12-27 the speech services usually answered in under a second or in
about four, and once each took 11 and 12 seconds. The language model answered 503 to 4 of 18
requests, and the next request worked.

``second_chance`` sends at most one more request: right after a momentary failure, or when the
first one is unusually slow. Then the first good reply counts. ``beside`` starts a step while
another one is still running.
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from contextvars import copy_context
from typing import TypeVar

from .base import ProviderError

T = TypeVar("T")

# Seconds after which a request is asked a second time. Well above the usual time, so that it
# rarely costs anything: listening usually takes 0.7 s, text 2.3 s and speech 4 s.
SLOW_LISTENING = 2.0
SLOW_TEXT = 5.0
SLOW_SPEAKING = 5.0
# A 503 comes back within a second or two. After a slower failure nobody should wait again.
MOMENTARY = 2.5
PAUSE = 0.2


def second_chance(call: Callable[[], T], *, slow_after: float | None = None, after_failure: bool = True) -> T:
    """The reply of ``call``, or its error. ``call`` runs twice at the most."""
    replies: queue.SimpleQueue = queue.SimpleQueue()

    def send() -> None:
        def run() -> None:
            try:
                replies.put((True, call()))
            except BaseException as error:  # noqa: BLE001 - raised again below, by the caller's thread
                replies.put((False, error))

        threading.Thread(target=copy_context().run, args=(run,), daemon=True).start()

    started = time.monotonic()
    send()
    sent = waiting = 1
    failure: BaseException | None = None
    while waiting:
        try:
            good, reply = replies.get(timeout=slow_after if sent == 1 else None)
        except queue.Empty:
            send()
            sent, waiting = 2, waiting + 1
            continue
        waiting -= 1
        if good:
            return reply
        failure = failure or reply
        if (sent == 1 and after_failure and isinstance(reply, ProviderError) and reply.retryable
                and reply.code == "PROVIDER_UNAVAILABLE" and time.monotonic() - started <= MOMENTARY):
            time.sleep(PAUSE)
            send()
            sent, waiting = 2, waiting + 1
    assert failure is not None
    raise failure


def beside(call: Callable[[], T]) -> Callable[[], T]:
    """Start ``call`` now. The function returned waits for its result, or raises its error."""
    done: queue.SimpleQueue = queue.SimpleQueue()

    def run() -> None:
        try:
            done.put((True, call()))
        except BaseException as error:  # noqa: BLE001 - raised again by whoever asks for the result
            done.put((False, error))

    threading.Thread(target=copy_context().run, args=(run,), daemon=True).start()

    def result() -> T:
        good, reply = done.get()
        if good:
            return reply
        raise reply

    return result


class SecondChanceTranslation:
    """A translation provider with one more try. Without it, one 503 meant an English answer."""

    def __init__(self, inner):
        self.inner = inner
        self.provider, self.model, self.mock = inner.provider, inner.model, inner.mock

    def translate(self, request):
        return second_chance(lambda: self.inner.translate(request), slow_after=SLOW_TEXT)


class SecondChanceLanguage:
    """A language detector with one more try. Without it, one 503 meant "which language?"."""

    def __init__(self, inner):
        self.inner = inner
        self.provider, self.model, self.mock = inner.provider, inner.model, inner.mock

    def identify(self, request):
        return second_chance(lambda: self.inner.identify(request), slow_after=SLOW_TEXT)
