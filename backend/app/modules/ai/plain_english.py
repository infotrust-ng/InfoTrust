"""Recognise a plainly English question without calling a model.

Anything short, mixed or with a Pidgin word still goes to language detection.
"""

from __future__ import annotations

import re

_VERBS = frozenset("is are was were do does did can will should must has have".split())
_WORDS = _VERBS | frozenset(
    "the what when where which who why how my your their a an of to for in on at i we if and it there this that "
    "many much from with before after until not".split())
_PIDGIN = re.compile(
    r"\b(?:dey|wetin|abeg|una|na|wey|don|dem|dis|dat|sabi|fit|oga|wan|im|pikin|comot|waka|no be|(?:i|we|e|you|person) go"
    r"|make (?:i|we|una|dem)|go vote)\b", re.IGNORECASE)


# Words that are Pidgin and not English, Hausa, Yoruba or Igbo.
_CLEAR_PIDGIN = re.compile(r"\b(?:dey|wetin|abeg|wey|pikin|comot)\b", re.IGNORECASE)


def is_clear_pidgin(text: str) -> bool:
    """Pidgin that speech recognition reports as English and that is too short to detect."""
    return text.replace("’", "'").isascii() and _CLEAR_PIDGIN.search(text) is not None


def is_plain_english(text: str) -> bool:
    if not text.isascii() and re.search(r"[^\x00-\x7f‘’“”–—]", text):
        return False
    words = re.findall(r"[a-z]+", text.casefold())
    common = {word for word in words if word in _WORDS}
    return (len(words) >= 4 and len(common) >= 3 and bool(common & _VERBS)
            and sum(word in _WORDS for word in words) >= len(words) * 0.4 and not _PIDGIN.search(text))
