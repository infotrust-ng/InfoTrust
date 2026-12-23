import pytest

from app.services.contest_names import read_contest_names


@pytest.mark.parametrize(("heard", "read"), [
    ("When is the governmental election?", "When is the governorship election?"),
    ("When is the governoship election?", "When is the governorship election?"),
    ("When is the govenorship poll?", "When is the governorship poll?"),
    ("When is the governor's election in Lagos?", "When is the governorship election in Lagos?"),
    ("Who won the governors election", "Who won the governorship election"),
    ("When is the GOVERNMENTAL ELECTION?", "When is the GOVERNORSHIP ELECTION?"),
    ("gubernatoral race", "governorship race"),
    ("presidental election date", "presidential election date"),
    ("When is the Presedential election", "When is the Presidential election"),
    ("senatoral election", "senatorial election"),
])
def test_misheard_and_misspelt_election_names_are_corrected(heard, read):
    assert read_contest_names(heard) == read


@pytest.mark.parametrize("text", [
    "When is the governorship election?", "When is the local government election?",
    "When is the local governmental election?", "What is a governmental agency?",
    "How do governmental bodies work?", "I want to vote for governor", "Who is the president?",
    "Is the senator standing again?",
])
def test_everything_else_is_left_as_written(text):
    assert read_contest_names(text) == text
