"""Which language was spoken, and whether it is clear enough to switch to."""

import pytest

from app.modules.ai.spoken_language import _MARKERS, read_language
from app.modules.ai.turns import turn_type


def test_no_marker_belongs_to_two_languages():
    words = [word for marked in _MARKERS.values() for word in marked]
    assert len(words) == len(set(words))


@pytest.mark.parametrize("text,detected,language", [
    ("When is the presidential election in Lagos?", "yo", "en"),  # accented English
    ("Wetin time polling unit dey open?", "en", "pcm"),  # Pidgin is reported as English
    ("Can I vote if I no get PVC?", "en", "pcm"),
    ("Yaushe ake buɗe rumfunan zaɓe?", "yo", "ha"),
    ("Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?", "ig", "yo"),
    ("Kedu mgbe a ga-eme ntuli aka?", None, "ig"),
    ("Kedu mgbe a na-emepe ebe ịtụ vootu?", "yo", "ig"),
    ("Governorship nko?", "en", "pcm"),
    ("When governorship election go be?", "en", "pcm"),
    ("Who win governorship election for Kano?", "en", "pcm"),
    ("Where I go collect my voter card?", "en", "pcm"),
    ("Tell me where I go to vote", "en", "en"),
    ("Police fit enter the polling unit?", "en", "pcm"),
    ("The election don finish?", "en", "pcm"),
    ("Elections go on for how many hours?", "en", "en"),
    ("How do we go about changing a polling unit?", "en", "en"),
    ("What time do polling units open?", "en", "en"),
    ("Gómìnà ńkọ́?", "en", "yo"),
    ("Yaushe?", "en", "ha"),
    ("Where I go fit collect my card? Abeg tell me.", None, "pcm"),
])
def test_a_clear_sentence_is_read_from_its_words(text, detected, language):
    assert read_language(text, detected) == (language, True)


@pytest.mark.parametrize("text", [
    "Lagos", "INEC", "okay", "Kano", "Peter Obi", "2027", "8:30", "Akwa Ibom", "yes", "mm hmm", "PVC", "", "Who won?",
])
@pytest.mark.parametrize("detected", ["en", "ha", "yo", "ig", None])
def test_names_places_numbers_and_small_replies_are_never_clear(text, detected):
    assert read_language(text, detected)[1] is False


@pytest.mark.parametrize("text,detected,language", [
    ("Yaushe ne governorship election in Kano?", "ha", "ha"),
    ("Please, kedu ụbọchị ntuli aka presidential?", "en", "ig"),
    ("Abeg, when is the election?", "pcm", "en"),
    ("When is the zaben gwamna?", "en", "en"),
    ("When dem go do the presidential election?", "en", "pcm"),
])
def test_a_mixed_sentence_is_in_its_main_language(text, detected, language):
    assert read_language(text, detected) == (language, True)


def test_an_even_mixture_is_not_clear():
    assert read_language("When is the zaben gwamna?", "ha")[1] is False  # the service hears Hausa too
    assert read_language("Where nibo polling unit", None)[1] is False


def test_the_service_is_trusted_for_a_sentence_of_unknown_words_only():
    assert read_language("Xaba guru melo tinka sowa", "ha") == ("ha", True)
    assert read_language("Xaba guru", "ha") == ("ha", False)
    assert read_language("Xaba guru melo tinka sowa", "fr") == (None, False)


@pytest.mark.parametrize("text", [
    "Tell me more", "Abeg tell me more", "Ƙara min bayani", "Ṣàlàyé sí i", "Gwakwuo m", "Wetin else?",
])
def test_tell_me_more_is_understood_in_every_language(text):
    assert turn_type(text) == "more"


@pytest.mark.parametrize("text", ["Wetin else I need to vote?", "Kedu ihe ọzọ m ga-eweta?", "Me kuma zan kawo?"])
def test_a_question_that_starts_like_it_is_still_a_question(text):
    assert turn_type(text) == "question"
