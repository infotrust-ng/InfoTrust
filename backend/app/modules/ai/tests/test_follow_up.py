"""Follow-ups are completed only with words the person said."""

import pytest

from app.modules.ai.awaited_result import asks_who_won
from app.modules.ai.follow_up import completed_question, needs_earlier
from app.modules.ai.providers.base import ProviderError
from app.modules.ai.providers.qa import ProviderReply
from app.modules.ai.qa import QuestionAnsweringPipeline
from app.modules.ai.qa_schemas import EarlierQuestion, ModelFollowUp

WHEN = "When is the presidential election?"


def asked(question=WHEN, back=None):
    return [EarlierQuestion(question=question, asked_back=back)]


@pytest.mark.parametrize("text,needs", [
    ("What about governorship?", True), ("And in Lagos?", True), ("Who won?", True), ("When is it?", True),
    ("What time does it open there?", True), ("Can they vote on that day?", True),
    ("How do I vote on election day?", False), ("Where can I collect my PVC in Kano?", False),
    ("Is there a governorship election in Lagos?", False),
])
def test_only_a_follow_up_costs_a_model_call(text, needs):
    assert needs_earlier(text, asked()) is needs
    assert needs_earlier(text, []) is False
    assert needs_earlier(text, asked(back="location")) is True


@pytest.mark.parametrize("text,earlier,full,accepted", [
    ("What about governorship?", asked(), "When is the governorship election?", True),
    ("What about governor?", asked(), "When is the governorship election?", True),
    ("Kano", asked("Who won the governorship election?", "location"), "Who won the governorship election in Kano?", True),
    ("And with a PVC?", asked("Can I vote at any polling unit?"), "Can I vote at any polling unit with a PVC?", True),
    ("What about 2023?", asked("Who won the 2027 presidential election?"), "Who won the 2023 presidential election?", True),
    # A year, a place or a party nobody mentioned.
    ("What about governorship?", asked(), "When is the 2027 governorship election?", False),
    ("What about governorship?", asked(), "When is the governorship election in Lagos?", False),
    ("Who won?", asked(), "Who won the APC presidential election?", False),
    # Similar names are different places.
    ("What about Niger?", asked("Who won the governorship election in Kano?"),
     "Who won the governorship election in Nigeria?", False),
    # Something just said is missing, or a "not" has gone.
    ("What about governorship in Kano?", asked(), "When is the governorship election?", False),
    ("And if I can't?", asked("Can I vote in Lagos?"), "Can I vote in Lagos?", False),
    ("And in Lagos?", asked("Who can't vote in Kano?"), "Who can vote in Lagos?", False),
    ("And in Lagos?", asked("Who can't vote in Kano?"), "Who cannot vote in Lagos?", True),
    # Nothing was completed.
    ("When is it?", asked(), "when is it", False),
])
def test_code_decides_whether_a_completed_question_is_used(text, earlier, full, accepted):
    model = ModelFollowUp(depends_on_earlier=True, full_question=full, uncertain=False)
    assert completed_question(text, earlier, model) == (full if accepted else None)


@pytest.mark.parametrize("change", [{"uncertain": True}, {"depends_on_earlier": False}])
def test_a_doubtful_question_is_taken_as_heard(change):
    model = ModelFollowUp(**{"depends_on_earlier": True, "full_question": "When is the governorship election?",
                             "uncertain": False, **change})
    assert completed_question("What about governorship?", asked(), model) is None


class Model:
    provider, model, mock = "gemini", "test", False

    def __init__(self, result):
        self.result, self.requests = result, []

    def complete(self, request):
        self.requests.append(request)
        if isinstance(self.result, Exception):
            raise self.result
        return ProviderReply(ModelFollowUp(depends_on_earlier=True, full_question=self.result, uncertain=False))


@pytest.mark.parametrize("text,full,expected", [
    ("And who won it?", "And who won the presidential election?", "Who won the presidential election?"),
    ("Okay, so who won it?", "okay, so who won the presidential election?", "Who won the presidential election?"),
    ("And what about Kano?", "What about Kano?", None),  # only echoed, not completed
    ("And what about Kano?", "And what about Kano?", None),
])
def test_a_completed_question_drops_the_link_word(text, full, expected):
    model = ModelFollowUp(depends_on_earlier=True, full_question=full, uncertain=False)
    assert completed_question(text, asked(), model) == expected


@pytest.mark.parametrize("text,asks", [
    ("And who won the presidential election?", True), ("Okay, so who won the 2027 presidential election?", True),
    ("And who won the presidential election in Kano?", False), ("Android who won the presidential election?", False),
])
def test_who_won_may_start_with_a_link_word(text, asks):
    assert asks_who_won(text) is asks


def test_the_pipeline_completes_a_follow_up():
    model = Model("When is the governorship election?")
    pipeline = QuestionAnsweringPipeline(model)
    assert pipeline.complete_follow_up("What about governorship?", asked()) == "When is the governorship election?"
    assert pipeline.complete_follow_up("How do I vote on election day?", asked()) is None
    assert len(model.requests) == 1
    # Someone speaking Hausa may still say a short follow-up in English.
    assert pipeline.complete_follow_up("What about governorship?", asked(), "ha")
    assert model.requests[1].language == "ha"


@pytest.mark.parametrize("error", [ProviderError("RATE_LIMIT", True), RuntimeError("x")])
def test_a_failure_never_costs_the_answer(error):
    assert QuestionAnsweringPipeline(Model(error)).complete_follow_up("What about governorship?", asked()) is None


def test_follow_ups_use_the_backup_when_gemini_is_busy():
    from app.modules.ai.providers.groq import BackupQAProvider

    backup = Model("When is the governorship election?")
    provider = BackupQAProvider(Model(ProviderError("RATE_LIMIT", True)), backup)
    assert QuestionAnsweringPipeline(provider).complete_follow_up("What about governorship?", asked())
    assert len(backup.requests) == 1


HAUSA, YORUBA = "Yaushe ne zaɓen shugaban ƙasa?", "Ìgbà wo ni ìdìbò ààrẹ?"
IGBO, PIDGIN = "Kedu mgbe a ga-eme ntuli aka onyeisi ala?", "When dem go do presidential election?"


@pytest.mark.parametrize("text,language,full", [
    ("What about governorship?", "en", "When is the governorship election?"),
    ("Governorship nko?", "pcm", "When governorship election go be?"),
    ("Zaɓen gwamna fa?", "ha", "Yaushe ne zaɓen gwamna?"),
    ("Ti gómìnà ńkọ́?", "yo", "Ìgbà wo ni ìdìbò gómìnà?"),
    ("Kedu maka gọvanọ?", "ig", "Kedu mgbe a ga-eme ntuli aka gọvanọ?"),
])
@pytest.mark.parametrize("before", [WHEN, PIDGIN, HAUSA, YORUBA, IGBO])
def test_a_follow_up_keeps_the_topic_in_and_across_every_language(text, language, full, before):
    model = Model(full)
    assert needs_earlier(text, asked(before), language)
    assert QuestionAnsweringPipeline(model).complete_follow_up(text, asked(before), language) == full


@pytest.mark.parametrize("text,language,before,full,accepted", [
    # A place or a year nobody mentioned.
    ("Governorship nko?", "pcm", WHEN, "When governorship election go be for Lagos?", False),
    ("Zaɓen gwamna fa?", "ha", WHEN, "Yaushe ne zaɓen gwamna na 2027?", False),
    # Something just said is missing.
    ("Governorship for Kano nko?", "pcm", WHEN, "When governorship election go be?", False),
    # A "not" must be kept, in every language and across them.
    ("Lagos nko?", "pcm", "Who no fit vote for Kano?", "Who fit vote for Lagos?", False),
    ("Lagos nko?", "pcm", "Who no fit vote for Kano?", "Who no fit vote for Lagos?", True),
    ("Kano fa?", "ha", "Wa ba zai iya zaɓe ba a Legas?", "Wa zai iya zaɓe a Kano?", False),
    ("Kano fa?", "ha", "Wa ba zai iya zaɓe ba a Legas?", "Wa ba zai iya zaɓe ba a Kano?", True),
    ("Kano ńkọ́?", "yo", "Ta ni kò lè dìbò ní Èkó?", "Ta ni lè dìbò ní Kano?", False),
    ("Kano ńkọ́?", "yo", "Ta ni kò lè dìbò ní Èkó?", "Ta ni kò lè dìbò ní Kano?", True),
    ("Kedu maka Kano?", "ig", "Onye na-enweghị ike ịtụ vootu na Lagos?", "Onye nwere ike ịtụ vootu na Kano?", False),
    ("Kano nko?", "pcm", "Who cannot vote in Lagos?", "Who fit vote for Kano?", False),
    # Nor may one be added, or one kind become another.
    ("Governorship nko?", "pcm", WHEN, "When governorship election no go be?", False),
    ("And in Lagos?", "en", "Can I vote without a PVC?", "Can I not vote with a PVC in Lagos?", False),
])
def test_code_vouches_for_every_language(text, language, before, full, accepted):
    model = ModelFollowUp(depends_on_earlier=True, full_question=full, uncertain=False)
    assert completed_question(text, asked(before), model, language) == (full if accepted else None)
