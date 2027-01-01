"""Phone numbers, e-mail addresses and exceptions, kept exactly as the source prints them.

Every part of "4632 0700 (CALL-INEC)" is in the source, yet nobody can dial it: 4632 and
0700-CALL-INEC are two numbers. Checking digit groups one by one cannot see that.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# "0700-CALL-INEC", "+234 908 444 4333", "0803 123 4567", and a short code after "dial".
_LETTERS = r"0[789]00(?:[- ]?[A-Z]{2,})+"
_LONG = r"\+\d{1,3}(?:[ -]?\d{2,4}){2,4}|\b0[789]\d{2}[ -]?\d{3}[ -]?\d{4}\b"
_SHORT = re.compile(r"\b(?:dial|call|text|sms)\s+(\d{3,6})\b(?!\s*[-.:/]\s*\d)", re.IGNORECASE)
_NUMBER = re.compile(rf"(?:{_LETTERS})|(?:{_LONG})")
# Digits a reader would dial: 7 or more with only spaces, hyphens or brackets between.
_DIALLED = re.compile(r"\+?\d(?:[ ()-]{0,2}\d){6,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_EXCEPTION = re.compile(r"\b(?:excluding|except(?: for)?)\s+[a-z][a-z ]{2,50}?(?=[.,;]|$)")
_DIGITS = re.compile(r"\d+")
_BETWEEN = r"[\s().+-]*"
_LONG_DIGITS = re.compile(rf"\d(?:{_BETWEEN}\d){{4,}}")


def _plain(value: str) -> str:
    return re.sub(r"[^0-9A-Z+]", "", value.upper())


def phone_numbers(text: str) -> list[str]:
    """Complete numbers in the order the source lists them."""
    text = " ".join(text.split())
    found = [(m.start(1), m[1]) for m in _SHORT.finditer(text)]
    found += [(m.start(), m[0].strip()) for m in _NUMBER.finditer(text)]
    return list(dict.fromkeys(number for _, number in sorted(found)))


def garbled_number(statement: str, source: str) -> bool:
    """Whether the statement runs numbers together or uses only part of one."""
    known = {_plain(number): number for number in phone_numbers(source)}
    if not known:
        return False
    rest = " ".join(statement.split())
    for number in sorted(phone_numbers(rest), key=len, reverse=True):
        if _plain(number) in known:
            rest = rest.replace(number, " ; ")
    if any(_plain(run) not in known for run in _DIALLED.findall(rest)
           if not re.search(r"(?<![\w-])" + re.escape(run) + r"(?![\w-])", source)):
        return True
    # "0700" on its own, when the source prints it only inside "0700-CALL-INEC".
    outside = _NUMBER.sub(" ", " ".join(source.split()))
    parts = {part for number in known.values() for part in _DIGITS.findall(number) if len(part) >= 3}
    parts -= set(_DIGITS.findall(outside)) | {number for number in known if number.isdigit()}
    return bool(parts.intersection(_DIGITS.findall(rest)))


def number_list(source: str) -> str | None:
    numbers = phone_numbers(source)
    if not numbers:
        return None
    listed = numbers[0] if len(numbers) == 1 else ", ".join(numbers[:-1]) + " or " + numbers[-1]
    return f"You can call {listed}."


def source_numbers(sentence: str, pages: Iterable[str]) -> list[str]:
    """The long numbers of a sentence that stand in one of these pages, digits only.

    A phone never saves an answer that seems to hold somebody's phone number. INEC's own line is
    the exception, and only the server can tell: it has the page. Spaces may differ.
    """
    pages = list(pages)
    found = dict.fromkeys(re.sub(r"\D", "", number) for number in _LONG_DIGITS.findall(sentence))
    return [digits for digits in found
            if any(re.search(rf"(?<!\d){_BETWEEN.join(digits)}(?!\d)", page) for page in pages)]


def unknown_email(statement: str, source: str) -> bool:
    known = {address.casefold().rstrip(".") for address in _EMAIL.findall(source)}
    return any(address.casefold().rstrip(".") not in known for address in _EMAIL.findall(statement))


def with_exception(statement: str, source: str) -> str:
    """Put back "excluding public holidays" when the dates it limits are repeated without it."""
    numbers = set(_DIGITS.findall(statement))
    if len(numbers) < 2 or _EXCEPTION.search(statement.rstrip(". ") + "."):
        return statement
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", " ".join(source.split())):
        match = _EXCEPTION.search(sentence)
        # The exception follows the last date of its sentence; that date must be repeated.
        before = _DIGITS.findall(sentence[:match.start()]) if match else []
        if len(before) >= 2 and set(before[-2:]) <= numbers and numbers <= set(before):
            return f"{statement.rstrip('. ')}, {match[0].strip()}."
    return statement
