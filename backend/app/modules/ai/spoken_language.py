"""Which language a spoken sentence is in, and whether that is clear enough to switch to.

Speech services report Pidgin as English, can report accented English as a Nigerian
language, and guess at single words. So the words themselves decide where they can; the
service's guess is used only for a whole sentence that the words do not contradict.

NOT YET NATIVE-REVIEWED. These lists only recognise words. Nothing here is ever spoken.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

LANGUAGES = ("en", "pcm", "ha", "yo", "ig")
_HOOKED = str.maketrans("ɓɗƙƴ", "bdky")


def fold(text: str) -> str:
    """Lower case without tone marks, dots or hooked letters: "Ìdìbò" and "idibo" are one word."""
    plain = unicodedata.normalize("NFD", text.casefold().replace("ʼ", "'").replace("’", "'"))
    return "".join(c for c in plain if not unicodedata.combining(c)).translate(_HOOKED)


def words_of(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?", fold(text))


# Words found in one of the five languages only. A word that two of them share ("ina", "ba",
# "na", "ni", "wa", "aka", "ana", "ka") is left out: it says nothing about which one it is.
_MARKERS: dict[str, frozenset[str]] = {
    "en": frozenset(
        "the is are was were what when where which who whom whose how why does did can could will would should have "
        "has had this that these those they their there my your his her its if than then many much more until about "
        "please tell because before after with from and or but not been being".split()),
    "pcm": frozenset(
        "dey wetin wey una dem neva pikin comot sabi oya dis dat dia dose sef wahala wan bin joor abi shey wia wen".split()),
    "ha": frozenset(
        "yaushe wane wace wanene wacece waye menene mene nawa yaya shin ake kuke zaka zai zata zaku zasu zan bai "
        "babu akwai cikin kan zabe zaben zabuka kuri'a kuri'ar kuri'u gwamna gwamnan gwamnoni shugaban kasa kasar "
        "jihar ranar katin rumfar rumfuna rumfunan bude budewa kuma amma wannan wadannan mutane kada mutum zabi domin "
        "lokacin iya inda idan sannu majalisar dattawa wakilai rajista dan takara yaushene fa cewa bukata bukatar "
        "tare shekara shekaru nake muke suke ake abin".split()),
    "yo": frozenset(
        "awon nibo nigba igba idibo dibo gomina aare ipinle ojo oludibo yoo maa lati fun gbogbo pelu nipa eniyan jowo "
        "kii won ati tabi sugbon yen nigbati bawo elo kini ibudo orile ede omo ilu ijoba forukosile odun "
        "idije wole oruko sise bere awa eyin iru".split()),
    "ig": frozenset(
        "kedu gini mgbe ebee onye ntuli ntuliaka nke ahu nwere ike anyi unu maka banyere gbasara steeti ubochi votu "
        "votuo biko ndi ebe obodo ozo ochichi ndorondoro govano onyeisi emepe mechie iji tupu emume nhoputa bu aga "
        "enwe enweta debanye aha di mmadu afo ihe ozugbo".split()),
}
# After "go" these are English: "how do we go about it", "elections go on".
_NOT_A_VERB = (r"(?!(?:to|about|on|ahead|back|through|in|into|for|from|there|home|and|or|if|when|after|before|every)\b)")
# Pidgin grammar built from English words: "I no get PVC", "we go vote", "make I check".
_PIDGIN_GRAMMAR = re.compile(
    r"\b(?:i|we|you|una|dem|e|he|she|they|person|people|who|inec) (?:no (?:get|dey|go|fit|be|wan|sabi|see|gree|reach|hear)"
    r"|fit|don)\b|\b(?:we|una|dem|e|person|inec) go " + _NOT_A_VERB + r"\w|\b(?:na|no be) (?:who|which|wetin|when|lie|true|so)\b"
    r"|\bgo (?:fit|dey|don|be)\b|\belections? go (?:hold|happen|start|begin|end|finish|take)\b"
    # "How I go do am?", but not "tell me where I go to vote" or "how we go about it".
    r"|\b(?:where|how|when|which \w+) (?:i|we|you|he|she|e|person) go "
    + _NOT_A_VERB + r"\w|\b(?:how much|who|where|which \w+) be\b"
    r"|\bfit (?!(?:in|into|inside|for|to|and|with|the|a|an|on|my|your|our|this|that|all)\b)\w"
    r"|\bdon (?:finish|start|end|close|open|spoil|change|register|vote|win|reach|lose|loss)\b"
    r"|\bwho (?:go )?win\b|\bno be\b|\bmake (?:i|we|una|dem|e|you)\b")
# Letters only one of the languages writes. Yoruba and Igbo share "ọ" and tone marks.
_LETTERS = {"ha": re.compile("[ɓɗƙƴ]", re.IGNORECASE), "ig": re.compile("[ịụṅ]", re.IGNORECASE),
            "yo": re.compile("[ẹṣ]", re.IGNORECASE)}
# "What about": Pidgin and Yoruba both say "nko". On its own it is Pidgin; next to Yoruba, Yoruba.
_SHARED_BY_PIDGIN_AND_YORUBA = "nko"
# Pidgin words that English speakers also drop into an English sentence.
_POLITE = frozenset({"abeg", "oga", "ehen"})
# Names, places, offices, numbers and small replies are the same in every language.
_NEUTRAL = frozenset((
    "inec pvc bvas irev apc pdp lp nnpp adc apga infotrust okay ok yes no hello hi thanks mm hmm uh "
    "election elections presidential president governorship governor senate senator house assembly vote votes voting "
    "voter voters polling unit units card result results candidate party register registration date time day "
    "january february march april may june july august september october november december nigeria nigerian naijiria "
    "abia adamawa akwa ibom anambra bauchi bayelsa benue borno cross river delta ebonyi edo ekiti enugu gombe imo "
    "jigawa kaduna kano katsina kebbi kogi kwara lagos legas nasarawa niger ogun ondo osun oyo plateau rivers sokoto "
    "taraba yobe zamfara abuja fct north south east west central").split())
_SHORT = 3


def read_language(text: str, detected: str | None = None) -> tuple[str | None, bool]:
    """The main language, and whether it is clear enough to change the conversation to it.

    One to three words, names, places and numbers are not clear unless a word that exists in
    only one language says so ("Governorship nko?", "Yaushe?"). For a mixed sentence the
    language with most of the words wins; when that is close, nothing is clear.
    """
    detected = detected if detected in LANGUAGES else None
    spoken = words_of(text)
    telling = [word for word in spoken if word not in _NEUTRAL and not any(c.isdigit() for c in word)]
    if not telling:
        return detected, False
    found = Counter({code: sum(word in words for word in telling) for code, words in _MARKERS.items()})
    raw = unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).translate({0x300: None, 0x301: None, 0x304: None}))
    for code, letters in _LETTERS.items():
        found[code] += sum(bool(letters.search(word)) for word in raw.split()
                           if not any(part in _MARKERS[code] for part in words_of(word)))
    found["pcm"] += len(_PIDGIN_GRAMMAR.findall(" ".join(spoken)))
    others = found["ha"] + found["yo"] + found["ig"]
    if _SHARED_BY_PIDGIN_AND_YORUBA in telling:
        found["yo" if found["yo"] or "ń" in text else "pcm"] += 1
    if found["pcm"] and not others:
        return "pcm", True  # Pidgin is mostly English words, so those do not count against it
    if not others and not _POLITE.isdisjoint(telling):
        # "Abeg, when is the election?" is English said politely; "Abeg help me" may be either.
        return ("en", True) if found["en"] >= 3 else ("pcm", False)
    found["pcm"] = 0 if others else found["pcm"]
    (first, most), (_, next_most) = found.most_common(2)
    if not most:
        # Nothing recognised: trust the service, but only for a whole sentence.
        return detected, detected is not None and len(telling) > _SHORT
    if most == next_most:
        return (detected, len(telling) > _SHORT) if detected and found[detected] == most else (detected, False)
    # One English word may be borrowed; a whole sentence with nothing else in it is English.
    enough = 2 if first == "en" and (len(spoken) <= _SHORT + 1 or next_most) else 1
    if len(telling) > _SHORT and most - next_most < 2 and next_most and detected != first:
        return first, False
    return first, most >= enough
