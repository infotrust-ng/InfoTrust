"""Versioned, conservative text normalisation for claim identity."""

import hashlib
import html
import re
import unicodedata


NORMALISATION_VERSION = "claim-v1"
_SPACE = re.compile(r"\s+")
_TRAILING_PUNCTUATION = re.compile(r"[.!?]+$")


def normalise_text(value: str) -> str:
    """Clean transport artefacts without removing negation or numbers."""
    decoded = html.unescape(value)
    compatible = unicodedata.normalize("NFKC", decoded)
    visible = "".join(char for char in compatible if unicodedata.category(char) != "Cf")
    return _SPACE.sub(" ", visible).strip()


def normalise_claim(value: str) -> str:
    text = normalise_text(value).casefold()
    return _TRAILING_PUNCTUATION.sub("", text).strip()


def claim_hash(value: str) -> str:
    normalised = normalise_claim(value)
    if not normalised:
        raise ValueError("claim is empty after normalisation")
    return hashlib.sha256(f"{NORMALISATION_VERSION}\0{normalised}".encode("utf-8")).hexdigest()
