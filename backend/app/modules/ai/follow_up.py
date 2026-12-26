"""Turn a follow-up such as "What about governorship?" into a whole question.

Earlier questions only help to read the new one. They are never evidence: the completed
question goes through the same search and checks as a typed one. A model proposes the
wording, and code accepts it only if every word that matters was said by the person, and
nothing they just said was dropped. Otherwise the question is answered as it was heard.

This works in all five languages, and across them: "When is the presidential election?"
then "Governorship nko?". The word lists for Pidgin, Hausa, Yoruba and Igbo are NOT YET
NATIVE-REVIEWED. A word missing from them can only make code refuse a completion; a "not"
is never on them, so it can never be dropped or added quietly.
"""

from __future__ import annotations

import re

from .negation import negation_markers
from .qa_schemas import EarlierQuestion, ModelFollowUp
from .spoken_language import fold, read_language

MAX_EARLIER = 3
_OPENER = re.compile(
    r"\s*(?:and|but|or|so|then|also|what about|how about|what of|same for|the same|for|in|at|on|yes|no|i mean(?:t)?)\b",
    re.IGNORECASE)
# "And who won it?" completes to "Who won the election?": a whole question needs no link word.
_LINK = re.compile(r"(?:(?:and|but|so|then|also|okay|ok)\b[\s,]+)+", re.IGNORECASE)
# Only words that are English in every language InfoTrust reads: "so" is also Hausa.
_ANY_LANGUAGE_LINK = re.compile(r"(?:(?:and|but|then|also)\b[\s,]+)+", re.IGNORECASE)
_REFERS = re.compile(
    r"\b(?:it|its|that|those|these|this|they|them|their|he|she|him|her|his|then|there|one|ones|same|else|instead"
    r"|again)\b", re.IGNORECASE)
_EXISTS = re.compile(r"\b(?:is|are|was|were|will|if) there\b|\bthere (?:is|are|was|were|will|be)\b", re.IGNORECASE)
# "What about", "and", "there", "that one" in the other languages, without tone marks. One
# too many here costs a model call, never a wrong question.
_LEANS = {
    "pcm": re.compile(r"\b(?:nko|sef|what about|how about|wetin about|and|dat one|that one|dem|there|am|e)\b"),
    "ha": re.compile(r"\b(?:fa|batun|kuma|shi|ita|su|can|nan|hakan|wannan|wancan|haka|to|sai)\b"),
    "yo": re.compile(r"\b(?:nko|ati|naa|ibe|yen|eyi|re|won|bakan naa|sugbon)\b"),
    "ig": re.compile(r"\b(?:kedu maka|kwanu|banyere|ya|ha|ahu|nke a|ebe ahu|ozo|ma)\b"),
}
# A sentence this short in the other languages may lean on the one before.
_SHORT = 4

# Words that carry no fact: adding or dropping one cannot change what is asked about.
_PLAIN = frozenset((
    "a an the and or but so then also of to for in on at by from with about into as than "
    "is are was were be been being am do does did will would can could should shall may might must has have had "
    "what when where which who whom whose why how many much long far "
    "i me my we us our you your it its that those these this they them their he she him her his there here one ones "
    "same else instead again please ok okay yes yeah oh well just mean meant tell know want say said "
    "happen happens happened take takes taking taken place hold holds held holding s re ll ve d t m").split())
_LOCAL_PLAIN = {
    "pcm": frozenset(
        "nko sef dey go don be na wetin wey una dem e im am wen wia wan abeg oya sabi make dis dat dia for se talk fit "
        "bin wich hau concern matter side oga kon come".split()),
    "ha": frozenset(
        "yaushe wane wace wanene wacece wa wadanne ina me mene menene nawa yaya shin ne ce da a na ta ya yi yin za zai "
        "zata zaa fa to kuma batun game kan akan ga shi ita su ni mu ku kai ke don domin sai ko kuwa wannan wancan can "
        "nan haka hakan ake aka an iya wajen cikin daga zuwa gudanar gudanarwa".split()),
    "yo": frozenset(
        "nko ati ni ti ta tani ki kini wo nibo ibo igba nigba igbati bawo elo melo se n a e won mo mi re yoo maa "
        "fun si lati ninu nipa pelu naa yen eyi ibe jowo je bi le lo waye".split()),
    "ig": frozenset(
        "kedu gini mgbe ebee ebe olee ole onye na n ka ga aga ma maka banyere gbasara ya ha anyi unu m i o a e bu bukwa "
        "nke ahu si were nwere ike biko ozo kwanu kwa eme emume di".split()),
}
# The same thing said in different languages. Phrases first, then single words. Only the
# contests, places and "not" that a follow-up swaps; anything else must be said word for word.
_SAME_THING = [(re.compile(rf"\b(?:{words})\b"), f" {name} ") for name, words in (
    ("cpresident", r"presidential|presidents?|shugaban kasa(?:r)?|shugabancin kasa|aare(?: orile ede)?|onye ?isi ala"),
    ("cgovernor", r"governorships?|governors?|governor'?s|gubernatorial|gwamnan?|gwamnoni[nr]?|gomina"
                  r"|govano|gov(?:o|a)nor|govnor"),
    ("creps", r"house of representatives|house of reps|reps|majalisar wakilai|ile igbimo asoju(?: sofin)?"
              r"|ulo omeiwu nke ndi nnochite anya"),
    ("csenate", r"senate|senatorial|senators?|majalisar dattawa|ile igbimo asofin agba|ulo ome iwu ukwu"),
    ("celection", r"elections?|eleshon|zaben?|zabuka|zabubbuka|idibo|ntuli ?aka"),
    ("cresult", r"results?|sakamakon?|rizot"),
    ("clagos", r"lagos|legas|ipinle eko"),
    ("cnigeria", r"nigeria|naijiria|najeriya|naijeriya|nigeria's"),
    ("cstate", r"states?|jihar?|jihohi|ipinle|steeti"),
    ("cwin", r"won|win|wins|winner|winners|winning|lashe|yi nasara|bori|jawe olubori|meriri|mmeri"),
)]
_NEGATION = frozenset("not no never without cannot nor neither none".split())
_LOCAL_NEGATION = {
    "pcm": frozenset("no not never neva without nor".split()),
    "ha": frozenset("ba bai ban babu bata basu baya bana bamu bakwa baa kada kar banda".split()),
    "yo": frozenset("ko koo kii ma kosi laisi".split()),  # "má" and "kò" lose their marks in speech-to-text
    "ig": frozenset("mba".split()),
}
_NOT = "cnot"
_ENDINGS = ("s", "es", "d", "ed", "er", "ers", "or", "ors", "ing", "ion", "ions", "al", "ial", "ship", "ships")


def needs_earlier(text: str, earlier: list[EarlierQuestion], language: str = "en") -> bool:
    """Whether this may lean on an earlier question. A whole question costs no extra call."""
    if not earlier:
        return False
    if earlier[-1].asked_back or len(text.split()) <= 3 or _OPENER.match(text):
        return True
    if language in _LEANS and (len(text.split()) <= _SHORT or _LEANS[language].search(fold(text))):
        return True
    return language in ("en", "pcm") and _REFERS.search(_EXISTS.sub(" ", text)) is not None


def completed_question(
    text: str, earlier: list[EarlierQuestion], model: ModelFollowUp, language: str = "en"
) -> str | None:
    """The model's whole question if code can vouch for it, else None."""
    full = without_link(model.full_question, english=language in ("en", "pcm"))
    full = full[:1].upper() + full[1:]
    if model.uncertain or not model.depends_on_earlier or not 3 <= len(full) <= 1000:
        return None
    if full.casefold().strip(" ?.!") == without_link(text).casefold().strip(" ?.!"):
        return None
    before = [(item.question, _language_of(item.question, language)) for item in earlier]
    now, wanted = _words(text, language), _words(full, language)
    said = now.union(*(_words(question, code) for question, code in before))
    if any(not _known(word, said) for word in wanted):
        return None  # adds something nobody said
    if any(not _known(word, wanted) for word in now):
        return None  # loses something just said
    if _NOT in _words(*before[-1]) and _NOT not in now | wanted:
        return None  # "who cannot vote?" must not quietly become "who can vote?"
    if all(code == language for _, code in before):
        # One language throughout, so the "not" words themselves can be compared: "without"
        # is not "not". Across languages only its presence can.
        nots = _nots(full, language)
        if not _nots(text, language) <= nots <= _nots(" ".join((text, *(q for q, _ in before))), language):
            return None
    return full


def without_link(text: str, *, english: bool = True) -> str:
    """"And who won?" asks what "Who won?" asks: the link word only joins it to what came before."""
    text = " ".join(text.split())
    link = (_LINK if english else _ANY_LANGUAGE_LINK).match(text)
    return text[link.end():] if link else text


def _language_of(question: str, otherwise: str) -> str:
    code, clear = read_language(question)
    return code if clear and code else otherwise


def _plain_form(text: str) -> str:
    return fold(re.sub(r"n['’]t\b", " not", re.sub(r"\bcan['’]t\b|\bcannot\b", "can not", text.casefold())))


def _nots(text: str, language: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", _plain_form(text))) & _LOCAL_NEGATION.get(language, _NEGATION)


def _words(text: str, language: str) -> set[str]:
    """The words that matter, with each contest, place and "not" under one name in every language."""
    local = language if language in _LOCAL_PLAIN else None
    # Counted on the marked spelling, so it also sees Igbo's "-ghị" and Yoruba's "kò".
    negated = local is not None and negation_markers(text, [local]).total() > 0
    plain = _plain_form(text)
    if local == "yo" and re.search(r"\bò\b", text.casefold()):
        negated = True  # "mi ò", "wọn ò": the short form of "kò"
    for pattern, name in _SAME_THING:
        plain = pattern.sub(name, plain)
    found = set(re.findall(r"[^\W_]+", plain))
    no = _LOCAL_NEGATION.get(language, _NEGATION)
    if negated or found & no or (local == "ig" and any(len(w) > 4 and w.endswith("ghi") for w in found)):
        found = {word for word in found if word not in no} | {_NOT}
    return found - _PLAIN - _LOCAL_PLAIN.get(language, frozenset())


def _known(word: str, words: set[str]) -> bool:
    if word in words:
        return True
    if word == _NOT or any(character.isdigit() for character in word):
        return False
    return any(_same_word(word, other) for other in words)


def _same_word(one: str, two: str) -> bool:
    """governor/governorship or vote/voting, but never Niger/Nigeria."""
    short, long = sorted((one, two), key=len)
    if len(short) < 4:
        return False
    return any(long == stem + ending for stem in {short, short.removesuffix("e")} for ending in _ENDINGS)
