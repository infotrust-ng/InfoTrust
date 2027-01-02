"""Read a Hausa, Yoruba, Igbo or Pidgin question with the checks that are written in English.

The checks that decide whether a voter must be asked "which election?" or "which date?" know
English wording only, so in the other languages every doubt a model raised became a question
back: "Kedu mgbe a ga-eme ntuli aka onye isi ala?" ("When will the presidential election be
held?") was answered with "Which date do you mean?".

The model also writes the question in English. That version is used for these checks, but only
when it names the same elections as the person did, in their own words: a model must not settle
"which election?" by adding "presidential". The word lists are NOT YET NATIVE-REVIEWED. A word
missing from them can only cause one question too many, never a guess.
"""

from __future__ import annotations

import re

from .spoken_language import fold

# Each kind of election, without tone marks, in all five languages.
_CONTESTS = [(name, re.compile(rf"\b(?:{words})\b")) for name, words in (
    ("president", r"presidential|presidents?|presidency|shugaban kasa(?:r)?|shugabancin kasa|aare|onye ?isi ala"),
    ("governor", r"governorships?|governors?|gubernatorial|gwamnan?|gwamnoni[nr]?|gomina|govano|gov(?:o|a)nor|govnor"),
    ("senate", r"senate|senatorial|senators?|majalisar dattawa|sanatoci|sanata|ile igbimo asofin agba|seneto"
               r"|ulo ?ome ?iwu ukwu|sineti?|sineto"),
    ("representatives", r"house of representatives|house of reps|reps|representatives|majalisar wakilai(?: ta tarayya)?"
                        r"|ile igbimo asoju(?: sofin)?|ulo ?ome ?iwu nke ndi nnochite ?anya|ndi nnochite ?anya"),
    ("national assembly", r"national assembly|majalisar (?:tarayya|kasa|dokoki ta kasa)|ile igbimo asofin orile ede"
                          r"|ulo ?ome ?iwu (?:mba|obodo)"),
    ("state assembly", r"houses? of assembly|state (?:house of )?assembly|majalis(?:ar|un|ar dokokin|un dokokin) jiha(?:r)?"
                       r"|majalisun dokoki|ile igbimo asofin ipinle|ulo ?ome ?iwu steeti"),
    ("general", r"general elections?|babban zabe|babban zaben|manyan zabuka|idibo gbogbogbo|idibo gbogboogbo"
                r"|ntuli ?aka (?:izugbe|zuru oke|ukwu)"),
    ("local", r"local government|area council|lga|chairmanship|councillors?|kananan hukumomi|karamar hukuma"
              r"|ijoba ibile|ochichi ime ?obodo|ime ?obodo|okpuru ochichi"),
    ("bye-election", r"bye?[- ]?elections?|re-?runs?|supplementary|zaben cike gurbi|cike gurbi|atundi ibo|atundi idibo"
                     r"|ntuli ?aka (?:mmeju|mweghachi)"),
)]

# Words that give a date or point to one. "Day", "week", "month" and "year" alone do not:
# "wane wata" and "oṣù wo" (which month) are how somebody asks for one.
_DATES = {
    "ha": re.compile(
        r"\b(?:yau|gobe|jibi|gata|citta|jiya|shekaranjiya|yanzu|badi|bana|bara|kwanan nan|kwanaki"
        r"|(?:makon?|watan?|shekarar?|ranar?|lokacin?) (?:mai|masu) (?:zuwa|kamawa|gaba)"
        r"|(?:makon?|watan?|shekarar?|ranar?) (?:nan|da (?:ya|ta) (?:gabata|wuce))"
        r"|(?:wannan|wancan) (?:mako|wata|shekara|rana|lokaci)"
        r"|litinin|talata|laraba|alhamis|juma'?a|asabar|lahadi"
        r"|janairu|fabrairu|maris|afrilu|mayu|yuni|yuli|agusta|satumba|oktoba|nuwamba|disamba)\b"),
    "yo": re.compile(
        r"\b(?:oni|ola|otunla|ana|ijeta|lana|lola|loni|nisisiyi|laipe|(?:ose|osu|odun|ojo) (?:to n bo|ti n bo|ti o n bo|to koja|ti o koja|to kan|yii|yen|naa)"
        r"|opin ose|monde|aje|tusde|isegun|wesde|ojoru|tosde|ojobo|fraide|eti|satide|abameta|sonde|aiku"
        r"|seere|erele|erena|igbe|ebibi|okudu|agemo|ogun|owere|owewe|owara|belu|ope)\b"),
    "ig": re.compile(
        r"\b(?:taa|tata|echi|unyaahu|nnyaafu|nnyaahu|ugbu a|izuuka|n'oge na-adighi anya"
        r"|(?:izu|onwa|afo|ubochi) (?:na-abia|n'abia|gara aga|ahu|ozo|a(?! (?:ga|na)\b))"
        r"|monde|mond[ei]e|tuzdee|wenezdee|toozdee|fraidee|satodee|sondee"
        r"|jenuwari|februari|machi|eprel|mee|jun|julai|ogost|septemba|oktoba|novemba|disemba)\b"),
}
_NUMBER = re.compile(r"\d")
# The polling unit, the voter's card and the machine there are the same for everybody. Nobody has
# to be asked which one they mean, any more than in English.
_KNOWN = {
    "ha": re.compile(r"rumfa(?:r|una|unan)?(?: zabe)?|katin (?:zabe|zabena)|na'ura(?:r)?(?: bvas)?"),
    "yo": re.compile(r"ibudo idibo|kaadi (?:idibo|pvc)(?: mi)?|ero(?: (?:naa|idibo|bvas))?"),
    "ig": re.compile(r"ebe (?:itu vootu|ntuli aka)|kaadi (?:itu vootu|ntuli aka)(?: m)?|igwe(?: (?:ahu|bvas))?"),
}
_CLOCK = {"ha": re.compile(r"\bkarfe\b"), "yo": re.compile(r"\baago\b"), "ig": re.compile(r"\belekere\b")}


def contest_words(text: str) -> dict[str, str]:
    """The kinds of election that the words name, in any of the five languages, and those words."""
    plain = " ".join(re.findall(r"[^\W_]+(?:['-][^\W_]+)*", fold(text)))
    return {name: found[0] for name, pattern in _CONTESTS if (found := pattern.search(plain))}


def contests_named(text: str) -> frozenset[str]:
    return frozenset(contest_words(text))


def faithful_english(question: str, english: list[str]) -> list[str]:
    """The model's English versions that name exactly the elections the person named."""
    named = contests_named(question)
    return [text for text in english if contests_named(text) == named]


def holds_a_date(text: str, language: str | None) -> bool:
    """Whether words in Hausa, Yoruba or Igbo contain a date, or point to one."""
    pattern = _DATES.get(language or "")
    if language in _CLOCK and _CLOCK[language].search(fold(text)):
        return pattern.search(fold(text)) is not None  # "aago 3" is an hour
    return bool(_NUMBER.search(text)) or pattern is None or pattern.search(fold(text)) is not None


def is_known_thing(words: str, language: str | None) -> bool:
    """Whether these words are only the polling unit, the voter's card or the machine there."""
    pattern = _KNOWN.get(language or "")
    return pattern is not None and pattern.fullmatch(" ".join(fold(words).split())) is not None
