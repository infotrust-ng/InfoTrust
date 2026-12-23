import pytest

from app.modules.ai.turns import SaidDate, check_reply, dates_in, turn_type, without_repeats

GOVERNORSHIP = ["The Governorship / State House Of Assembly Election is on February 6, 2027."]


@pytest.mark.parametrize(("text", "kind"), [
    ("You sure it's February 6th, 2027?", "check"),
    ("Isn't it the 13th?", "check"),
    ("Is the governorship election on 6 February?", "check"),
    ("Really? February 13?", "check"),
    ("So it's January 16th 2027 for president?", "check"),
    ("When is the governorship election?", "question"),
    ("When is it, February 6th?", "question"),
    ("Who won on 6 February?", "question"),
    ("Is it on 6 February or 13 February?", "question"),  # two dates: an either-or question
    ("Is voting on Saturday?", "question"),
    ("Tell me more", "more"),
    ("Okay, tell me more please.", "more"),
    ("Explain that", "more"),
    ("Tell me more about the presidential election", "question"),  # a new question
])
def test_turn_type(text, kind):
    assert turn_type(text) == kind


def test_dates_are_read_however_they_are_said():
    for text in ("February 6th, 2027", "6 February 2027", "6th of February, 2027", "Feb 6 2027", "february the 6th 2027"):
        assert dates_in(text) == [SaidDate(6, 2, 2027)], text
    assert dates_in("the 13th") == [SaidDate(13, None, None)]
    assert dates_in("May I vote?") == []


@pytest.mark.parametrize(("text", "reply"), [
    ("You sure it's February 6th, 2027?", ("same", "Yes, that's right.")),
    ("Is it February 6?", ("same", "Yes, that's right.")),
    ("Is it the 6th?", ("same", "Yes, that's right.")),
    ("Isn't it the 13th?", ("differs", "No, not the 13th.")),
    ("Is it February 13th?", ("differs", "No, not 13 February.")),
    ("Is it 6 February 2026?", ("differs", "No, not 6 February 2026.")),  # right day, wrong year
])
def test_check_reply_compares_with_the_one_checked_date(text, reply):
    assert check_reply(text, GOVERNORSHIP) == reply


def test_check_reply_never_guesses():
    two = GOVERNORSHIP + ["The Presidential Election is on January 16, 2027."]
    assert check_reply("Is it February 6?", two) is None  # which election's date?
    assert check_reply("Is it February 6?", ["Polling units open at 8:30 AM."]) is None
    assert check_reply("Is it February 6?", []) is None
    assert check_reply("Is it on time?", GOVERNORSHIP) is None
    assert check_reply("Is it February 6?", ["The vote is on the 6th."]) is None  # no month in the source


@pytest.mark.parametrize(("heard", "kept"), [
    ("You sure it's February 6th, 2027? 6th, 2027.", "You sure it's February 6th, 2027?"),
    ("When is the election? the election.", "When is the election?"),
    ("Where do I vote where do I vote", "Where do I vote"),
    ("When is the the election?", "When is the the election?"),  # one word: left for the model
    ("Bye bye", "Bye bye"),
    ("Is it 6 6 February?", "Is it 6 6 February?"),
])
def test_without_repeats(heard, kept):
    assert without_repeats(heard) == kept
