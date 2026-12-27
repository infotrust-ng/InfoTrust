"""Translations of answer sentences that passed every check, kept for the next time.

Many questions get the same English sentence from the same page. Translating it took one to
five seconds each time, and could fail each time. Only sentences written from approved sources
are kept, never a question. The key holds the exact sentence, the language, the model and the
version of the instructions, so another number or name is another entry. Kept in memory only.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

_SIZE = 500
_SECONDS = 24 * 3600
_kept: OrderedDict[tuple, tuple[float, str]] = OrderedDict()
_lock = threading.Lock()


def recall(*key: str) -> str | None:
    with _lock:
        entry = _kept.get(key)
        if entry is None or time.monotonic() - entry[0] > _SECONDS:
            return None
        _kept.move_to_end(key)
        return entry[1]


def keep(text: str, *key: str) -> None:
    with _lock:
        _kept[key] = (time.monotonic(), text)
        _kept.move_to_end(key)
        while len(_kept) > _SIZE:
            _kept.popitem(last=False)


def clear() -> None:
    with _lock:
        _kept.clear()
