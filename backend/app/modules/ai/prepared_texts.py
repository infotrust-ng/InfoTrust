"""Five common questions, answered in words that a native speaker can check, and record, beforehand.

The facts are INEC's, from the approved pages in ``PAGES``. NONE OF THESE TEXTS HAS BEEN
CHECKED BY A NATIVE SPEAKER YET, so none is approved and none is used.

A text is used only while its code is in ``APPROVED``. The code is made from the text and from
the page behind it, so changing either cancels the approval. ``app.services.prepared_answers``
also compares the page with the database each time. ``python -m app.modules.ai.prepared_texts``
prints the sheet for native speakers, with the codes.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date

from .local_phrases import PHRASES, phrase

LANGUAGES = {"en": "English", "pcm": "Pidgin", "ha": "Hausa", "yo": "Yoruba", "ig": "Igbo"}
CALENDAR = "https://www.inecnigeria.org/elections/calendar"
VOTING = "https://www.inecnigeria.org/voters/education"


def fingerprint(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()


# The pages these texts were written from, as approved on 19 December 2026.
PAGES = {
    CALENDAR: "8dc543675abb0dd7e982a8bfebdc1edd33cef58ebea9a62a105680d09e12be84",
    VOTING: "a1ebf98f9902fb5550995ac6aeb92c1639507e73764c290f788fcff6459152ff",
}


@dataclass(frozen=True)
class Prepared:
    pages: tuple[str, ...]
    last_day: date  # after this day the text is not true any more
    ask: dict[str, tuple[str, ...]]  # the only wordings that are answered with it
    say: dict[str, str]


PREPARED: dict[str, Prepared] = {
    "president": Prepared(
        pages=(CALENDAR,), last_day=date(2027, 1, 16),
        ask={
            "en": ("When is the presidential election?", "What is the date of the presidential election?"),
            "pcm": ("When dem go do presidential election?", "Wetin be the date of presidential election?"),
            "ha": ("Yaushe ne zaɓen shugaban ƙasa?", "Wace rana ce za a yi zaɓen shugaban ƙasa?"),
            "yo": ("Ìgbà wo ni ìdìbò ààrẹ?", "Ọjọ́ wo ni wọ́n máa dìbò yan ààrẹ?"),
            "ig": ("Kedu mgbe a ga-eme ntuli aka onyeisi ala?", "Kedu ụbọchị ntuli aka onyeisi ala?"),
        },
        say={
            "en": "According to INEC, the presidential election is on 16 January 2027.",
            "pcm": "INEC talk say presidential election go hold on 16 January 2027.",
            "ha": "A cewar INEC, za a gudanar da zaɓen shugaban ƙasa ranar 16 ga Janairu, 2027.",
            "yo": "Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò ààrẹ yóò wáyé ní ọjọ́ 16 oṣù January, ọdún 2027.",
            "ig": "Dịka INEC si kwuo, a ga-eme ntuli aka onyeisi ala n'abalị 16 nke ọnwa Jenụwarị, afọ 2027.",
        }),
    "governor": Prepared(
        pages=(CALENDAR,), last_day=date(2027, 2, 6),
        ask={
            "en": ("When is the governorship election?", "What is the date of the governorship election?"),
            "pcm": ("When governorship election go be?", "Wetin be the date of governorship election?"),
            "ha": ("Yaushe ne zaɓen gwamna?", "Wace rana ce za a yi zaɓen gwamna?"),
            "yo": ("Ìgbà wo ni ìdìbò gómìnà?", "Ọjọ́ wo ni wọ́n máa dìbò yan gómìnà?"),
            "ig": ("Kedu mgbe a ga-eme ntuli aka gọvanọ?", "Kedu ụbọchị ntuli aka gọvanọ?"),
        },
        # INEC's calendar says "Participating States": not every state votes for a governor.
        say={
            "en": "According to INEC, the governorship election is on 6 February 2027, in the states that are taking part.",
            "pcm": "INEC talk say governorship election go hold on 6 February 2027, for the states wey dey take part.",
            "ha": "A cewar INEC, za a gudanar da zaɓen gwamna ranar 6 ga Fabrairu, 2027, a jihohin da za su shiga zaɓen.",
            "yo": "Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò gómìnà yóò wáyé ní ọjọ́ 6 oṣù February, ọdún 2027, ní àwọn ìpínlẹ̀ tí ìdìbò náà kàn.",
            "ig": "Dịka INEC si kwuo, a ga-eme ntuli aka gọvanọ n'abalị 6 nke ọnwa Febụwarị, afọ 2027, na steeti ndị so na ya.",
        }),
    "hours": Prepared(
        pages=(CALENDAR, VOTING), last_day=date(2027, 2, 6),
        ask={
            "en": ("What time does voting start and end?", "What time do polling units open?", "When do polling units open and close?"),
            "pcm": ("Wetin time voting dey start and end?", "Wetin time polling unit dey open?"),
            "ha": ("Da ƙarfe nawa ake fara zaɓe kuma a ƙare?", "Yaushe ake buɗe rumfunan zaɓe?"),
            "yo": ("Aago mélòó ni ìdìbò máa bẹ̀rẹ̀, aago mélòó ni yóò sì parí?", "Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?"),
            "ig": ("Kedu elekere ịtụ vootu na-amalite na nke ọ na-akwụsị?", "Kedu mgbe a na-emepe ebe ịtụ vootu?"),
        },
        say={
            "en": "According to INEC, voting starts at 8:30 in the morning and ends at 2:30 in the afternoon. "
                  "If you are already in the queue by 2:30, you can still vote.",
            "pcm": "INEC talk say voting dey start 8:30 for morning and e dey end 2:30 for afternoon. "
                   "If you don dey for queue by 2:30, you still fit vote.",
            "ha": "A cewar INEC, ana fara kaɗa ƙuri'a da ƙarfe 8:30 na safe, a ƙare da ƙarfe 2:30 na rana. "
                  "Idan kun riga kun shiga layi zuwa ƙarfe 2:30, za ku iya kaɗa ƙuri'a.",
            "yo": "Gẹ́gẹ́ bí INEC ṣe sọ, ìdìbò máa ń bẹ̀rẹ̀ ní aago 8:30 àárọ̀, ó sì máa ń parí ní aago 2:30 ọ̀sán. "
                  "Tí ẹ bá ti wà lórí ìlà ní aago 2:30, ẹ ṣì lè dìbò.",
            "ig": "Dịka INEC si kwuo, ịtụ vootu na-amalite n'elekere 8:30 nke ụtụtụ ma na-akwụsị n'elekere 2:30 nke ehihie. "
                  "Ọ bụrụ na ị nọrịị n'ahịrị ka ọ na-erule elekere 2:30, ị ka nwere ike ịtụ vootu.",
        }),
    "pvc": Prepared(
        pages=(CALENDAR, VOTING), last_day=date(2027, 2, 6),
        ask={
            "en": ("What must I bring to vote?", "What do I need to bring to vote?", "Can I vote without a PVC?"),
            "pcm": ("Wetin I go carry go vote?", "I fit vote without PVC?"),
            "ha": ("Me zan zo da shi domin kaɗa ƙuri'a?", "Zan iya kaɗa ƙuri'a ba tare da PVC ba?"),
            "yo": ("Kí ni mo gbọ́dọ̀ mú wá láti dìbò?", "Ṣé mo lè dìbò láìsí PVC?"),
            "ig": ("Gịnị ka m ga-ewete iji tụọ vootu?", "Enwere m ike ịtụ vootu na-enweghị PVC?"),
        },
        say={
            "en": "You must bring your Permanent Voter Card, the PVC. INEC says that nobody can vote without it.",
            "pcm": "You must carry your Permanent Voter Card, the PVC. INEC talk say nobody fit vote without am.",
            "ha": "Dole ne ku zo da katin zaɓe na dindindin, wato PVC. INEC ta ce babu wanda zai iya kaɗa ƙuri'a ba tare da shi ba.",
            "yo": "Ẹ gbọ́dọ̀ mú káàdì ìdìbò alálòpẹ́ yín, ìyẹn PVC, wá. INEC sọ pé kò sí ẹni tó lè dìbò láìsí i.",
            "ig": "Ị ga-ewetarịrị kaadị ntuli aka gị na-adịgide adịgide, ya bụ PVC. INEC kwuru na ọ dịghị onye nwere ike ịtụ vootu na-enweghị ya.",
        }),
    "fingerprint": Prepared(
        pages=(VOTING,), last_day=date(2027, 2, 6),
        ask={
            "en": ("What if the machine does not read my fingerprint?", "What if my fingerprint does not work?"),
            "pcm": ("If the machine no read my fingerprint nko?", "Wetin go happen if BVAS no read my fingerprint?"),
            "ha": ("Idan na'urar ba ta karanta zanen yatsana ba fa?", "Me zai faru idan BVAS ba ta karanta zanen yatsana ba?"),
            "yo": ("Tí ẹ̀rọ náà kò bá ka ìka ọwọ́ mi ńkọ́?", "Kí ló máa ṣẹlẹ̀ tí BVAS kò bá ka ìka ọwọ́ mi?"),
            "ig": ("Ọ bụrụ na igwe ahụ agụghị akara mkpịsị aka m?", "Gịnị ga-eme ma ọ bụrụ na BVAS agụghị akara mkpịsị aka m?"),
        },
        say={
            "en": "According to INEC, if the BVAS machine cannot read your fingerprint, it checks your face instead.",
            "pcm": "INEC talk say if the BVAS machine no fit read your fingerprint, e go check your face instead.",
            "ha": "A cewar INEC, idan na'urar BVAS ba ta iya karanta zanen yatsanku ba, za ta duba fuskarku maimakon haka.",
            "yo": "Gẹ́gẹ́ bí INEC ṣe sọ, tí ẹ̀rọ BVAS kò bá lè ka ìka ọwọ́ yín, yóò yẹ ojú yín wò dípò rẹ̀.",
            "ig": "Dịka INEC si kwuo, ọ bụrụ na igwe BVAS enweghị ike ịgụ akara mkpịsị aka gị, ọ ga-elele ihu gị kama.",
        }),
}

# Only the owner adds a line here, after a native speaker has said yes: "president.ha": "its code".
APPROVED: dict[str, str] = {}

# What InfoTrust says in the four languages besides the answers. A recording may be made of each.
CHECK = "check-"
SPOKEN_PHRASES = ("say-again", "offer-typing", "switched", "thanks", "which-language", "languages")


def check(name: str, language: str) -> str:
    """"Did you mean: ...?", with the question as it is usually asked."""
    return (phrase(language, "check") or "Did you mean: “{question}”").format(question=PREPARED[name].ask[language][0])


def spoken_texts(language: str) -> dict[str, str]:
    """Every sentence that may be recorded in this language, by the name that its file gets."""
    if language not in PHRASES:
        return {}
    return ({name: prepared.say[language] for name, prepared in PREPARED.items()}
            | {CHECK + name: check(name, language) for name in PREPARED}
            | {name: phrase(language, name.replace("-", "_")) for name in SPOKEN_PHRASES})


def code(name: str, language: str) -> str:
    """Changes with the text, and with each page behind it."""
    if name in PREPARED:
        prepared = PREPARED[name]
        parts = [prepared.say[language], *prepared.ask[language], *(PAGES[page] for page in prepared.pages)]
    else:
        parts = [name, spoken_texts(language)[name]]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:10]


def approved(name: str, language: str) -> bool:
    return APPROVED.get(f"{name}.{language}") == code(name, language)


def sheet() -> str:
    """For native speakers to check: is it right?"""
    lines = []
    for language, title in LANGUAGES.items():
        lines += [f"## {title}", ""]
        texts = spoken_texts(language) or {name: prepared.say[language] for name, prepared in PREPARED.items()}
        for name, text in texts.items():
            lines += [f"**{name}.{language}** · code `{code(name, language)}`", ""]
            if name in PREPARED:
                lines.append(f"- Asked as: {' / '.join(PREPARED[name].ask[language])}")
            lines.append(f"- InfoTrust says: **{text}**")
            if language != "en":
                lines.append(f"- In English: {in_english(name)}")
            lines += ["- Correct? (yes, no or not sure):", "- Better wording:", ""]
    return "\n".join(lines)


_IN_ENGLISH = {
    "say-again": "Sorry, I didn't hear you well. Please ask again.",
    "offer-typing": "Sorry, I still can't hear you well. You can type your question instead.",
    "switched": "Okay. I am listening.",
    "thanks": "You are welcome. You can ask another question at any time.",
    "which-language": "Please, which language would you like us to speak?",
    "languages": "You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?",
}


def in_english(name: str) -> str:
    if name in PREPARED:
        return PREPARED[name].say["en"]
    return check(name.removeprefix(CHECK), "en") if name.startswith(CHECK) else _IN_ENGLISH[name]


if __name__ == "__main__":
    print(sheet())
