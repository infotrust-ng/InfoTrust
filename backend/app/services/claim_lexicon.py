"""Small offline election vocabulary for Hausa, Yoruba, Igbo and Nigerian Pidgin.

Used by :mod:`app.services.claim_matching` to put common election terms from these
languages into the matcher's English concept words before lexical comparison
("zaɓe" -> election, "káàdì ìdìbò" -> votercard, "ìbò" -> vote). It is a deterministic
glossary, not a translator: sentences it does not cover still need the live translation
provider, and a missed match is always preferred to a wrong one. Every meaning guard
(negation, numbers, dates, places, election type, modality, names) still applies, and
:func:`extra_negations` adds negation cues that are commonly written without tone marks.

Sources: general knowledge of standard election vocabulary in each language, plus the
development rows FAQ-001..010 of the organisers' synthetic FAQ (whose spellings, such as
"fukọsilẹ", are not always standard). Nothing here was taken from FAQ-011..020 or from
the held-out matching sets. The entries have not been reviewed by native speakers.

Forms are listed after the matcher's folding: lower case, tone marks and under-dots
removed, Hausa hooked letters ɓ ɗ ƙ ƴ -> b d k y. Words that are also English words,
common names or places are deliberately left out (Yoruba "ogun" twenty / Ogun State,
"mẹta" three / Meta, Igbo "otu" one / group, "iri" ten / eat, "ego" money, Hausa "tara"
nine / gather, "Mayu" May, which would fire the "may" modality rule).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

LEXICON_VERSION = "ng-election-lexicon-v1"

# Applied before Unicode decomposition: these letters do not decompose to ASCII.
HOOKED = str.maketrans({"ɓ": "b", "ɗ": "d", "ƙ": "k", "ƴ": "y", "Ɓ": "b", "Ɗ": "d", "Ƙ": "k", "Ƴ": "y",
                        "’": "'", "ʼ": "'"})

# Per language: multi-word phrases and single words -> English words the matcher already
# canonicalises. Longest phrase wins.
_LEX: dict[str, dict[str, str]] = {
    "ha": {
        "katin zabe na dindindin": "voter card", "katina zabe ta dindindin": "voter card",
        "katin zabe ta dindindin": "voter card", "katin zabena": "voter card", "katin zaben": "voter card",
        "katin zabe": "voter card", "katina zabe": "voter card",
        "rumfar zabe": "polling unit", "rumfunan zabe": "polling unit", "wuraren zabe": "polling unit",
        "wurin zabe": "polling unit", "wajen zabe": "polling unit",
        "hukumar zabe": "commission", "hukumar zaben": "commission",
        "zaben shugaban kasa": "presidential election", "shugaban kasa": "president",
        "zaben gwamna": "governorship election", "sayen kuri'a": "buy vote", "sayen kuri'u": "buy vote",
        "kada kuri'a": "vote", "jefa kuri'a": "vote", "yi zabe": "vote", "an dage": "postpone",
        "an soke": "cancel", "tashin hankali": "violence", "'yan sanda": "police", "masu sa ido": "observer",
        "masu kada kuri'a": "voter", "ba tare da": "without",
        "zabe": "election", "zaben": "election", "zabena": "election", "kuri'a": "vote", "kuri'u": "vote",
        "rajista": "register", "rajistar": "register", "takardu": "document", "takarda": "document",
        "dage": "postpone", "soke": "cancel", "sakamako": "result", "sakamakon": "result", "gwamna": "governor",
        "hoto": "photo", "rufe": "close", "bude": "open", "gobe": "tomorrow", "yau": "today", "jiya": "yesterday",
        "nakasassu": "disability", "bace": "lost", "lalace": "damaged", "karbi": "collect", "karba": "collect",
        "gano": "find", "sanar": "announce", "sanarwa": "announcement", "idan": "if", "katin": "card",
        "tallafi": "support", "kudi": "money",
        "litinin": "monday", "talata": "tuesday", "laraba": "wednesday", "alhamis": "thursday",
        "juma'a": "friday", "jumma'a": "friday", "asabar": "saturday", "lahadi": "sunday",
        "janairu": "january", "fabrairu": "february", "maris": "march", "afrilu": "april", "yuni": "june",
        "yuli": "july", "agusta": "august", "satumba": "september", "oktoba": "october", "nuwamba": "november",
        "disamba": "december",
        "daya": "1", "biyu": "2", "uku": "3", "hudu": "4", "biyar": "5", "shida": "6", "bakwai": "7",
        "takwas": "8", "goma": "10", "ashirin": "20", "talatin": "30", "dari": "100", "dubu": "1000",
    },
    "yo": {
        "kaadi idibo": "voter card", "kaadi ibo": "voter card", "kaadi oludibo": "voter card",
        "ibudo idibo": "polling unit", "ibudo ibo": "polling unit",
        "ajo eleto idibo": "commission", "ajo to n se eto idibo": "commission",
        "esi idibo": "result", "abajade idibo": "result", "pali idibo": "ballot", "iwe idibo": "ballot",
        "idibo aare": "presidential election", "idibo gomina": "governorship election",
        "ifi owo ra ibo": "buy vote", "ra ibo": "buy vote", "iwa ipa": "violence", "ya aworan": "take photo",
        "abuku ara": "disability", "ni aisi": "without", "lai ni": "without",
        "sun idibo siwaju": "postpone election", "sun siwaju": "postpone", "fagile": "cancel",
        "ojo aje": "monday", "ojo isegun": "tuesday", "ojo eti": "friday", "ojo abameta": "saturday",
        "ojo aiku": "sunday",
        "idibo": "election", "ibo": "vote", "dibo": "vote", "fukosile": "register", "forukosile": "register",
        "akosile": "document", "abajade": "result", "gomina": "governor", "aare": "president", "olopaa": "police",
        "aworan": "photo", "akoko": "time", "sonu": "lost", "baje": "damaged", "iranlowo": "support",
        "loni": "today", "owo": "money", "siwaju": "postpone", "nilo": "need", "ojoru": "wednesday",
        "ojobo": "thursday",
        "okan": "1", "meji": "2", "merin": "4", "marun": "5", "mefa": "6", "meje": "7", "mejo": "8",
        "mesan": "9", "mewa": "10", "ogoji": "40", "ogorun": "100", "egberun": "1000",
    },
    "ig": {
        "kaadi ndembanye aha ndi na atu vootu": "voter card", "kaadi ntuli aka": "voter card",
        "kaadi vootu": "voter card",
        "ebe a na atu vootu": "polling unit", "ebe ntuli aka": "polling unit", "ebe atu vootu": "polling unit",
        "ntuli aka": "election", "tuo vootu": "vote", "itu vootu": "vote", "atu vootu": "vote",
        "tu vootu": "vote", "edebanyela aha": "registered", "debanye aha": "register",
        "ndebanye aha": "register", "nsonaazu ntuli aka": "result", "pepa vootu": "ballot",
        "zuta vootu": "buy vote", "onye isi ala": "president", "ime ihe ike": "violence",
        "ndi uwe ojii": "police", "ise foto": "take photo", "ma o buru na": "if", "na enweghi": "without",
        "vootu": "vote", "votu": "vote", "nkwaru": "disability", "enyemaka": "support", "foto": "photo",
        "oge": "time", "emeghe": "open", "emechi": "close", "efuo": "lost", "mebie": "damaged",
        "nweta": "collect", "chota": "find", "akwukwo": "document", "echi": "tomorrow", "taa": "today",
        "unyahu": "yesterday", "nsonaazu": "result", "kagbuo": "cancel",
        "monde": "monday", "tuzde": "tuesday", "wenezde": "wednesday", "toozde": "thursday",
        "fraide": "friday", "satode": "saturday", "sonde": "sunday",
        "jenuwari": "january", "febuwari": "february", "maachi": "march", "eprel": "april", "juun": "june",
        "julai": "july", "ogoost": "august", "septemba": "september", "novemba": "november",
        "disemba": "december",
        "abuo": "2", "ato": "3", "ano": "4", "isii": "6", "asaa": "7", "asato": "8", "itoolu": "9",
        "nari": "100", "puku": "1000",
    },
    # English election phrases written in several ways ("Permanent Voter Card", "PVC").
    "en": {
        "permanent voter card": "voter card", "permanent voters card": "voter card", "voter card": "voter card",
        "voters card": "voter card", "polling units": "polling unit",
        "polling booth": "polling unit",
    },
}
# Ambiguous with names, places or English words: never mapped, never exempted from the name guard.
_AMBIGUOUS = frozenset("owo akoko kudi ibo isi ise itu ido ojo oge echi okan daya uku ato ano taa yau ego "
                       "gano bude rufe sanda tare iwe ara ala ike ime aje eti juma laraba nawa gini".split())
for _table in _LEX.values():
    for _k in [k for k in _table if k in _AMBIGUOUS and k not in {"ibo", "taa", "yau", "ato", "ano"}]:
        del _table[_k]
# Question words that open a sentence and are never names; exempt from the name guard only there.
QUESTION_WORDS = frozenset("bawo kedu menene wanne wadanne gini nibo nawa".split())
# Question words and pronouns only. Tense, aspect, negation and modality words ("ko", "ma", "le", "iya",
# "yoo", "ti", "ga", "za", "sun", "ba") are deliberately kept visible to the meaning guards.
STOP = frozenset(
    # Hausa
    "menene wanne wadanne nawa karfe yaya shi ita mu ku kai ni mini wannan cewa ce ne ga don wani "
    # Yoruba
    "bawo ni se mo mi temi wo awon o wa fun to si pe yi eyi je gba ri nibo lati tabi sugbon "
    # Igbo
    "kedu ka m esi mara ndi iji maka nke bu buru gini ha onye ebe aka "
    # Pidgin
    "wey sef".split()
)

_ALL: dict[str, str] = {}
for _table in _LEX.values():
    _ALL.update(_table)
_PHRASES = sorted((k for k in _ALL if " " in k), key=len, reverse=True)
_PHRASE_RE = re.compile(r"(?<![a-z0-9'])(?:" + "|".join(re.escape(k) for k in _PHRASES) + r")(?![a-z0-9'])")
_WORD_RE = re.compile(r"[a-z0-9']+")
_NUMERIC = frozenset(k for k, v in _ALL.items() if v.isdigit())
# A language counts as present only with at least this many glossary hits (a phrase counts
# twice), so one coincidental word in an English claim ("Ibo voters") changes nothing.
MIN_HITS = 2


@dataclass(frozen=True)
class Localised:
    text: str                       # folded text with glossary terms replaced by English words
    languages: frozenset[str]       # glossary languages detected (>= MIN_HITS hits)
    vocabulary: frozenset[str]      # words of this text that are glossary vocabulary, never names


def _hits(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    covered = [False] * len(text)
    for m in _PHRASE_RE.finditer(text):
        for lang, table in _LEX.items():
            if lang != "en" and m.group(0) in table:
                # A multi-word glossary phrase is not a coincidence: it counts as two hits.
                found.setdefault(lang, []).extend([m.group(0)] * 2)
        covered[m.start():m.end()] = [True] * (m.end() - m.start())
    for m in _WORD_RE.finditer(text):
        if covered[m.start()]:
            continue
        for lang, table in _LEX.items():
            if lang != "en" and m.group(0) in table:
                found.setdefault(lang, []).append(m.group(0))
    return found


def localise(folded: str) -> Localised:
    """Map known election terms in already-folded text to English words.

    Only the English phrase table applies unless a Nigerian language is detected with at
    least ``MIN_HITS`` glossary hits; then that language's table applies too."""
    if not folded:
        return Localised(folded, frozenset(), frozenset())
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", folded)  # Igbo "na-atụ" -> "na atu"
    hits = _hits(text)
    languages = frozenset(lang for lang, items in hits.items() if len(items) >= MIN_HITS)
    table: dict[str, str] = dict(_LEX["en"])
    for lang in sorted(languages):
        table.update(_LEX[lang])
    # Only words inside a matched multi-word glossary phrase are vocabulary ("Katin Zaɓe ta
    # Dindindin"); a lone glossary word may be a name or place (Gano, Bude) and stays a name.
    vocabulary = set()
    for lang in languages:
        for entry in hits[lang]:
            if " " in entry:
                vocabulary.update(w for w in re.split(r"[\s']+", entry) if w)
    vocabulary -= _AMBIGUOUS | _NUMERIC | STOP
    phrases = sorted((k for k in table if " " in k), key=len, reverse=True)
    if phrases:
        pattern = re.compile(r"(?<![a-z0-9'])(?:" + "|".join(re.escape(k) for k in phrases) + r")(?![a-z0-9'])")
        text = pattern.sub(lambda m: f" {table[m.group(0)]} ", text)
    text = _WORD_RE.sub(lambda m: table.get(m.group(0), m.group(0)) if " " not in m.group(0) else m.group(0), text)
    return Localised(text, languages, frozenset(vocabulary))


# Yoruba "wọn" (they), written with its under-dot, is not English "won".
_YORUBA_THEY = re.compile(r"\bwo\u0323[\u0300\u0301]?n\b", re.IGNORECASE)


def mark_yoruba_pronoun(text: str) -> str:
    return _YORUBA_THEY.sub("they", unicodedata.normalize("NFD", text or ""))


_IGBO_NEGATIVE = re.compile(r"^[a-z]{2,}[aeiou]ghi$")


def extra_negations(text: str, languages: frozenset[str], counted_igbo: int) -> int:
    """Negation cues that :mod:`app.modules.ai.negation` misses when tone marks are not written.

    Yoruba "ko"/"kii" and Hausa "ban" are only counted when that language is detected (Hausa "ko"
    means "or"). Unmarked Yoruba "ma" is not counted: it usually means "will" (máa), and counting
    it would let "will cancel" balance a real negation elsewhere. Igbo negative verbs
    ("enweghi") are counted when written without the under-dot; ``counted_igbo`` are the ones
    already counted. Hausa "babu" ("there is no") is not counted: it often negates another clause.
    """
    words = re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", text.casefold()))
    plain = ["".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c)) for w in words]
    extra = 0
    if "yo" in languages and "ha" not in languages:
        extra += sum(1 for w in words if w in {"ko", "kii"})  # unmarked; marked forms are counted already
        extra += sum(1 for w in plain if w in {"aisi", "laisi", "lai"})  # "without", as English "without" is
        extra += sum(1 for a, b in zip(words, words[1:]) if (a, b) == ("ki", "i"))
    if "ha" in languages:
        extra += sum(1 for w in plain if w == "ban")
    extra += max(0, sum(1 for w in plain if _IGBO_NEGATIVE.match(w)) - counted_igbo)
    return extra


# "May/could/can/perhaps" in each language. Ability and possibility share words here ("iya",
# "le", "nwere ike"), so both count as hedging: a missed match is safer than a wrong one.
_TENTATIVE = {
    "ha": re.compile(r"\b(?:watakila|wata kila|mai yiwuwa|ana sa ran|iya)\b"),
    "yo": re.compile(r"\b(?:boya|o see se|o seese|seese|le)\b"),
    "ig": re.compile(r"\b(?:ikekwe|eleghi anya|nwere ike|nwekwara ike)\b"),
}


def tentative(folded: str, languages: frozenset[str]) -> bool:
    """Whether folded (not yet localised) text hedges its claim in a detected glossary language."""
    return any(_TENTATIVE[lang].search(folded) for lang in languages if lang in _TENTATIVE)
