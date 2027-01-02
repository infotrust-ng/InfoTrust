"""176 questions as people type them: small letters, no tone marks, English mixed in. 44 in each language.

Each set was written before any of it was run. On its first run the first set (24 in each language) scored
60 of 96: Pidgin 19, Hausa 14, Yoruba 14, Igbo 13. The search was then improved, and the second set (20 in each)
was written and scored 57 of 80 on its first run: Pidgin 15, Hausa 14, Yoruba 14, Igbo 14. Those are the fair
figures. The app was changed after each, so passing now shows only that nothing has slipped back.

Each goes through the real API, with nobody having chosen a language,
against the real INEC pages of December 2026 (see ``test_live_pages``). An answer must be in the person's
language, with the English beside it and the source below it.

What a model would do is scripted: its reading of the question is in the file, and it quotes the right sentence
if the search found its page, and otherwise a sentence from whatever page it was given. So this measures the
search and the checks. It says nothing about how well the real model understands these sentences.

The wording is NOT NATIVE-REVIEWED. It is only ever read by these tests.
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db
from app.api.v1 import qa
from app.core.config import Settings, get_settings
from app.main import app
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.language_schemas import LanguageIdentification, LanguageProviderResponse
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.providers.translation import TranslationProviderResponse
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import ModelAnswer
from app.modules.ai.translation import TranslationPipeline
from app.modules.ai.translation_schemas import ModelTranslation
from tests.unit.test_live_pages import CALENDAR, VOTE, search  # noqa: F401
from tests.unit.test_new_questions import Reader

SETS = json.loads((Path(__file__).parent / "typed_questions.json").read_text())
ROWS = [(language, *row) for rows in SETS.values() for language, questions in rows.items() for row in questions]
# What the real pages say, and on which one. A topic said twice has a second entry. "registered" and "none": no approved page says it.
SAID = {
    "president": (CALENDAR, {
        "en": "The presidential election is on January 16, 2027.", "pcm": "Presidential election na January 16, 2027.",
        "ha": "Zaɓen shugaban ƙasa ranar January 16, 2027 ne.", "yo": "Ìdìbò ààrẹ yóò wáyé ní January 16, 2027.",
        "ig": "Ntuli aka onyeisi ala ga-adị na January 16, 2027."}),
    "governor": (CALENDAR, {
        "en": "The governorship election is on February 6, 2027.", "pcm": "Governorship election na February 6, 2027.",
        "ha": "Zaɓen gwamna ranar February 6, 2027 ne.", "yo": "Ìdìbò gómìnà yóò wáyé ní February 6, 2027.",
        "ig": "Ntuli aka gọvanọ ga-adị na February 6, 2027."}),
    "hours": (VOTE, {
        "en": "Polling units open nationwide at 8:30 AM. Accreditation and voting conclude at 2:30 PM.",
        "pcm": "Polling units dey open everywhere for 8:30 AM. Accreditation and voting dey end for 2:30 PM.",
        "ha": "Ana buɗe rumfunan zaɓe a faɗin ƙasa da 8:30 AM. Tantancewa da kaɗa ƙuri'a suna ƙarewa da 2:30 PM.",
        "yo": "Àwọn ibùdó ìdìbò máa ń ṣí káàkiri orílẹ̀-èdè ní 8:30 AM. Àyẹ̀wò àti ìdìbò máa ń parí ní 2:30 PM.",
        "ig": "A na-emepe ebe ịtụ vootu na mba niile na 8:30 AM. Nnyocha na ịtụ vootu na-akwụsị na 2:30 PM."}),
    "pvc": (CALENDAR, {
        "en": "All voters must present their Permanent Voter Card (PVC).", "pcm": "All voters must show their Permanent Voter Card (PVC).",
        "ha": "Dole ne kowane mai zaɓe ya nuna Permanent Voter Card (PVC) ɗinsa.",
        "yo": "Gbogbo olùdìbò gbọ́dọ̀ fi Permanent Voter Card (PVC) wọn hàn.",
        "ig": "Ndị ntuli aka niile ga-egosi Permanent Voter Card (PVC) ha."}),
    "pvc 2": (VOTE, {
        "en": "Ensure you have your physical Permanent Voter Card (PVC) with you.", "pcm": "Make sure say you carry your Permanent Voter Card (PVC).",
        "ha": "Ku tabbatar kuna tare da Permanent Voter Card (PVC) ɗinku.", "yo": "Ẹ rí i pé Permanent Voter Card (PVC) yín wà lọ́wọ́ yín.",
        "ig": "Jide n'aka na i ji Permanent Voter Card (PVC) gị."}),
    "pvc 3": (VOTE, {
        "en": "⚠️ Strict Policy: NO PVC, NO VOTING!", "pcm": "⚠️ Strong rule: NO PVC, NO VOTING!", "ha": "⚠️ Doka mai tsauri: BABU PVC, BABU ZAƁE!",
        "yo": "⚠️ Òfin líle: KÒ SÍ PVC, KÒ SÍ ÌDÌBÒ!", "ig": "⚠️ Iwu siri ike: ENWEGHỊ PVC, ENWEGHỊ ỊTỤ VOOTU!"}),
    "proxy": (VOTE, {
        "en": "All voters must be physically present and verified through the BVAS device.",
        "pcm": "All voters must dey there by themself and the BVAS go check dem.",
        "ha": "Dole ne duk masu zaɓe su halarta da kansu kuma a tantance su da na'urar BVAS.",
        "yo": "Gbogbo olùdìbò gbọ́dọ̀ wà níbẹ̀ fúnra wọn, kí a sì yẹ̀ wọ́n wò pẹ̀lú ẹ̀rọ BVAS.",
        "ig": "Ndị ntuli aka niile ga-anọ ebe ahụ n'onwe ha, e jiri igwe BVAS nyochaa ha."}),
    "fingerprint": (VOTE, {
        "en": "If fingerprint capture fails, facial recognition authentication is instantly deployed.",
        "pcm": "If fingerprint capture fail, dem go use face recognition sharp sharp.",
        "ha": "Idan ɗaukar zanen yatsa ya gaza, ana amfani da tantance fuska nan take.",
        "yo": "Tí gbígba ìka ọwọ́ bá kùnà, wọ́n máa lo ìdánimọ̀ ojú lẹ́sẹ̀kẹsẹ̀.",
        "ig": "Ọ bụrụ na ịnweta akara mkpịsị aka ada, a na-eji njirimara ihu ozugbo."}),
}
# Sentences that the application adds from the page, so that the quoted one can be understood.
BESIDE = [
    {"en": "Arrive at your registered Polling Unit and join the orderly queue.", "pcm": "Reach your registered Polling Unit and join the queue.",
     "ha": "Ku isa rumfar zaɓenku kuma ku shiga layi.", "yo": "Ẹ dé ibùdó ìdìbò yín kí ẹ sì tò sórí ìlà.",
     "ig": "Bịarute ebe ịtụ vootu gị ma banye n'ahịrị."},
    {"en": "The BVAS captures and verifies your fingerprint biometrics.", "pcm": "The BVAS dey capture and check your fingerprint.",
     "ha": "Na'urar BVAS tana ɗauka kuma tana tantance zanen yatsanku.", "yo": "Ẹ̀rọ BVAS máa ń gba ìka ọwọ́ yín, ó sì máa ń yẹ̀ ẹ́ wò.",
     "ig": "Igwe BVAS na-ewere ma na-enyocha akara mkpịsị aka gị."},
]
ASKED = datetime(2027, 1, 4, 12, tzinfo=timezone.utc)


def _answers(want):
    return [SAID[name] for name in (want, f"{want} 2", f"{want} 3") if name in SAID]


class Typed(Reader):
    def answer(self, request):
        for page, said in _answers(self.want):
            for item in request.evidence:
                # The dates are in a table, the rest is on the page as it is quoted. "8:30 AM ." has a space there.
                seen = "All voters must present" if page == CALENDAR else said["en"].split(". ")[0].rstrip(".")
                if seen in item.excerpt:
                    return self._say(said["en"], item.source_id)
        # The worst it could do.
        first = request.evidence[0]
        return self._say(next(part for part in re.split(r"(?<=[.])\s+", first.excerpt) if len(part) > 30)[:300], first.source_id)

    @staticmethod
    def _say(text, source):
        return ProviderReply(ModelAnswer(
            outcome="answered", statements=[{"text": text, "source_ids": [source]}], conflicts=[],
            instructions_in_evidence=False, uncertain=False), model_version="scripted")


class Translator:
    provider, model, mock = "gemini", "scripted", False

    def __init__(self, english):
        self.english = english

    def translate(self, request):
        to = request.target_language
        text = self.english[-1] if to == "en" else request.original_text
        for said in [*(said for _, said in SAID.values()), *BESIDE] if to != "en" else ():
            text = text.replace(said["en"], said[to])
        kept = ModelTranslation.model_fields["preservation"].annotation.model_fields
        return TranslationProviderResponse(translation=ModelTranslation(
            source_language=request.source_language, target_language=to, translated_text=text, confidence=0.9,
            uncertain=False, abstained=False, ambiguity_flags=[], preservation=dict.fromkeys(kept, "preserved")),
            model_version="scripted")


class Language:
    """Names the right language, if it is asked."""

    provider, model, mock = "gemini", "scripted", False

    def __init__(self, language):
        self.language = language

    def identify(self, _request):
        return LanguageProviderResponse(language=LanguageIdentification(
            primary=self.language, languages=[self.language], mixed=False, confidence=0.95, uncertain=False), model_version="scripted")


def verdict(db, monkeypatch, language, question, want, english, kind, span):
    """None if all is well, or what went wrong. WRONG is worse than not answered."""
    pipeline = QuestionAnsweringPipeline(
        Typed(want, english, kind, span), language_pipeline=LanguagePipeline(Language(language)), skip_detection_for_plain_english=True,
        translation_pipeline=TranslationPipeline(Translator(english)))
    monkeypatch.setattr(qa, "get_qa_pipeline", lambda _settings: pipeline)
    monkeypatch.setattr(qa, "datetime", SimpleNamespace(now=lambda tz=None: ASKED))
    settings = Settings(app_env="test", enable_dev_auth=True, jwt_dev_secret="x", gemini_api_key="unused", rate_limit_enabled=False,
                        qa_trace_enabled=False, qa_answer_reuse_seconds=0, retrieval_mode="hybrid")
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        reply = TestClient(app).post("/api/v1/qa/ask", json={"text": question, "entered_by": "keyboard"})
    finally:
        app.dependency_overrides.pop(get_settings)
        app.dependency_overrides.pop(get_db)
    assert reply.status_code == 200, reply.text
    data = reply.json()["data"]
    said = " ".join(statement["text"]["text"] for statement in data["statements"])
    if data["original_language"] != language:
        return f"answered in {data['original_language']}"
    if want.startswith("ask:"):
        asked = [item["kind"] for item in data["clarifications"]]
        return None if want[4:] in asked and not said else f"WRONG: did not ask back: {said or asked or data['outcome']}"
    if want not in SAID:
        return f"WRONG: {said}" if said else None
    if not said:
        back = [item["kind"] for item in data["clarifications"]]
        return f"asked back: {', '.join(back)}" if back else "not found" if "no_citable_evidence" in data["diagnostics"]["codes"] else str(data["diagnostics"])
    page, words = next((answer for answer in _answers(want) if answer[1]["en"] in said), ("", {}))
    if not words:
        return f"WRONG: {said}"
    # In their language, with the English beside it and the source below.
    if data["statements"][0]["translation"] is None:
        return f"only in English: {data['diagnostics']['codes']}"
    shown = {block["role"]: block["text"]["text"] for block in reversed(data["display"])}
    if words[language] not in data["statements"][0]["translation"]["text"] or words[language] not in shown.get("translation", ""):
        return f"not in their language: {data['statements'][0]['translation']['text']}"
    if words["en"] not in shown.get("statement", "") or "INEC" not in shown.get("source", "") or page not in data["sources"][0]["url"]:
        return "without the English or the source"
    return None


# None of these is a wrong answer. The first two ask the person something that need not be asked. INEC's page says
# what happens when a fingerprint cannot be captured, and not what happens when it does not match.
KNOWN_GAPS = {
    "i wan travel january, which day we dey vote president?": "asked back: date",
    "i forget my pvc for village, i fit vote for here?": "asked back: location",
    "wetin dem dey do if thumb no match": "not found",
    "me ake yi idan yatsa bai dace ba": "not found",
    "kini won maa n se ti ika ko ba baamu": "not found",
    "gini ka ha na-eme ma mkpisi aka adabaghi": "not found",
}


# With the pages as first crawled, menus and all, the right page is not among the first ones found.
KNOWN_GAPS_ON_THE_FIRST_PAGES = {
    "me ake bukata a rumfar zabe": "not found",
    "kini mo nilo lati mu lo si ibudo idibo": "not found",
}


@pytest.mark.parametrize("row", ROWS, ids=lambda row: f"{row[0]}-{row[1][:40]}")
def test_a_typed_question(search, monkeypatch, request, row):  # noqa: F811
    gaps = KNOWN_GAPS | (KNOWN_GAPS_ON_THE_FIRST_PAGES if request.node.callspec.params["search"] == "first" else {})
    # The gaps are exact, so that neither a fix nor something worse goes unnoticed.
    assert verdict(search.db, monkeypatch, *row) == gaps.get(row[1])


def test_there_are_enough_questions_and_none_is_there_twice():
    for language in ("pcm", "ha", "yo", "ig"):
        asked = [row[1] for row in ROWS if row[0] == language]
        assert len(asked) == len(set(asked)) == 44
    assert set(KNOWN_GAPS | KNOWN_GAPS_ON_THE_FIRST_PAGES) <= {row[1] for row in ROWS}


@pytest.mark.parametrize("question, answered_by_a_real_page", [
    ("Can I still register to vote?", False),  # the pages only link to the registration site
    ("Is registration still open?", False),
    ("Can soldiers enter a polling unit?", False),
    ("Are the police allowed to vote twice?", False),
    ("Can voters use a phone picture of the PVC?", True),
    ("What time does voting start?", True),
    ("What time does voting end?", True),
    ("Can I vote without a voter card?", True),
    ("Can my wife vote with my card?", True),
    ("Can my wife vote with her card?", True),
])
def test_what_the_search_hands_to_the_model(search, question, answered_by_a_real_page):  # noqa: F811
    _found, selection = search(question)
    assert selection.sufficient is answered_by_a_real_page
