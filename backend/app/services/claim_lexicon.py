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
    "pcm": {
        "dem don shift": "postpone", "spoil": "damaged", "loss": "lost",
    },
    # English election phrases written in several ways ("Permanent Voter Card", "PVC").
    "en": {
        "permanent voter card": "voter card", "permanent voters card": "voter card", "voter card": "voter card",
        "voters card": "voter card", "polling units": "polling unit",
        "polling booth": "polling unit",
    },
}
# Function words that carry no claim content (question words, pronouns, particles).
STOP = frozenset(
    # Hausa
    "ta ya zan za ko yi da don nake ake su ne ce cewa wannan mini mai ga akwai menene wanne wadanne wani "
    "iya nawa karfe sun shi ita mu ku kai ni nayi wurin "
    # Yoruba
    "bawo ni se le mo ti lati mi temi wo awon o wa fun to ki ba tabi si n pe yi eyi je gba ri nibo "
    "lo yoo maa sugbon "
    # Igbo
    "kedu ka m ga esi mara ma ndi iji maka nke bu buru nwere ike gini ha eme choro onye ebe anaghi aka "
    # Pidgin
    "wey fit abi sef".split()
)

_ALL = {}
for _table in _LEX.values():
    _ALL.update(_table)
_PHRASES = sorted((k for k in _ALL if " " in k), key=len, reverse=True)
_PHRASE_RE = re.compile(r"(?<![a-z0-9'])(?:" + "|".join(re.escape(k) for k in _PHRASES) + r")(?![a-z0-9'])")
_WORD_RE = re.compile(r"[a-z0-9']+")
# Entries of a non-English glossary, for telling which glossary matched.
_LANG_OF = {k: lang for lang, table in _LEX.items() if lang != "en" for k in table}

# Content words the glossary knows: never treated as a possible name by the entity guard.
VOCABULARY = frozenset(
    {w for k in _ALL for w in re.split(r"[\s']+", k) if w and w not in STOP}
    | {w for v in _ALL.values() for w in v.split()}
)


def localise(folded: str) -> tuple[str, frozenset[str]]:
    """Map known election terms in already-folded text to English words.

    Returns the rewritten text and the non-English glossaries that matched."""
    if not folded:
        return folded, frozenset()
    languages: set[str] = set()
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", folded)  # Igbo "na-atụ" -> "na atu"

    def phrase(match: re.Match) -> str:
        if match.group(0) in _LANG_OF:
            languages.add(_LANG_OF[match.group(0)])
        return f" {_ALL[match.group(0)]} "

    def word(match: re.Match) -> str:
        w = match.group(0)
        if w in _ALL and " " not in w:
            if w in _LANG_OF:
                languages.add(_LANG_OF[w])
            return _ALL[w]
        return w

    text = _PHRASE_RE.sub(phrase, text)
    text = _WORD_RE.sub(word, text)
    if "yo" in languages and "ha" not in languages:
        # Yoruba "wọn" (they) folds to English "won", which the polarity guard reads as a result.
        text = re.sub(r"\bwon\b", "they", text)
    return text, frozenset(languages)


_IGBO_NEGATIVE = re.compile(r"^[a-z]{2,}[aeiou]ghi$")


def extra_negations(text: str, languages: frozenset[str], counted_igbo: int) -> int:
    """Negation cues that :mod:`app.modules.ai.negation` misses when tone marks are not written.

    Yoruba "ko"/"kii"/"ma" and Hausa "ban"/"babu" are only counted when that language's
    glossary matched (Hausa "ko" means "or"). Igbo negative verbs ("enweghi") are counted
    when written without the under-dot; ``counted_igbo`` are the ones already counted.
    """
    words = re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", text.casefold()))
    plain = ["".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c)) for w in words]
    extra = 0
    if "yo" in languages and "ha" not in languages:
        extra += sum(1 for w in words if w in {"ko", "kii", "ma"})  # unmarked; marked forms are counted already
        extra += sum(1 for w in plain if w in {"aisi", "laisi", "lai"})  # "without", as English "without" is
        extra += sum(1 for a, b in zip(words, words[1:]) if (a, b) == ("ki", "i"))
    if "ha" in languages:
        extra += sum(1 for w in plain if w in {"ban", "babu"})
    extra += max(0, sum(1 for w in plain if _IGBO_NEGATIVE.match(w)) - counted_igbo)
    return extra


# "May/could/perhaps" in each language. First-person ability ("zan iya", "mo le", "m nwere ike":
# "I can") is not tentative, as English "can I vote" is not.
_TENTATIVE = {
    "ha": re.compile(r"\b(?:watakila|wata kila|mai yiwuwa|ana sa ran|za a iya|zai iya|za ta iya|za su iya|"
                     r"zasu iya|ana iya)\b"),
    "yo": re.compile(r"\b(?:boya|o see se|o seese|seese|(?:won|o|a|e|yoo|awon)\s+le)\b"),
    "ig": re.compile(r"\b(?:ikekwe|eleghi anya|(?:o|ha|a|ndi)\s+nwere\s+ike)\b"),
}


def tentative(folded: str, languages: frozenset[str]) -> bool:
    """Whether folded (not yet localised) text hedges its claim in a glossary language."""
    return any(_TENTATIVE[lang].search(folded) for lang in languages if lang in _TENTATIVE)

