"""Other wordings are recognised, and similar ones that mean something else are not."""

import pytest

from app.services.query_analysis import analyze_question
from app.services.question_wording import about_somebody_else, usual_words


def date_wanted(text):
    return [r.predicate for r in analyze_question(text, intent="election_schedule").fact_requests] == ["election.date"]


@pytest.mark.parametrize("text", [
    "what day will we elect a new president", "On what date are Nigerians voting for governors?",
    "which month is the governorship election", "Has INEC announced a date for the presidential election?",
    "when will people vote in the governorship election", "in which month will governors be elected"])
def test_asking_for_the_date_of_an_election(text):
    assert date_wanted(text)


@pytest.mark.parametrize("text", [
    "How do we elect a president?", "Who will choose the president?", "When will INEC announce the result of the election?",
    "Has INEC changed the date of the campaign?", "Did INEC announce the election result on that date?",
    "Has INEC announced a date for the election primaries?", "When does registration for the election close?",
    "Has INEC published the date of the candidates list for the election?", "When will the governor be picked as minister?",
    "Which day will the president be chosen by the party?", "When will the party choose a president?",
    "When do senators elect the president of the Senate?", "When will delegates vote for a governor?",
    "When will the court choose the governor?", "Has INEC announced a new date for the presidential election?",
    "Did INEC pick Saturday as the day of the governorship election?", "Has INEC announced that the election date is 6 March?",
    "Are the elections scheduled on the same day?"])
def test_other_questions_are_not_taken_for_it(text):
    assert not date_wanted(text)


@pytest.mark.parametrize("text", [
    "Has INEC changed the date of the presidential election?", "Was the election postponed to a new date?",
    "Has the election date been moved?", "Has the tribunal set a date for the election petition?",
    "Has INEC fixed 20 February 2027 as the date for the presidential election?",
    "Is the governorship election date set for next month?", "How do we elect a president?", "I voted for a president."])
def test_a_question_about_a_change_keeps_its_words(text):
    assert usual_words(text) == text


@pytest.mark.parametrize("text", [
    "can someone else vote in my name", "voting on behalf of another person", "Can I vote for my sick mother?",
    "can I send my brother to vote", "is proxy voting allowed", "A voter cannot vote for another person.",
    "is it a crime to vote with my sister's card", "nobody else can vote for me"])
def test_voting_for_somebody_else(text):
    assert about_somebody_else(text)


@pytest.mark.parametrize("text", [
    "Can I vote for a candidate from another party?", "Can I vote for the president?", "Who can vote?",
    "What is the name of my governor?", "Where can I vote with my card?", "Should I vote for him?",
    "In what place do I vote?", "Can I vote without a card?", "Which candidate can I vote for?"])
def test_voting_for_oneself_or_for_a_candidate(text):
    assert not about_somebody_else(text)


def test_who_is_and_the_month_of_may():
    facts = lambda text: analyze_question(text).core_facts  # noqa: E731
    assert "identity" in facts("Who is the INEC chairman?") and "identity" in facts("Tell me who is the chairman of INEC")
    assert "identity" not in facts("can I vote for my brother who is abroad")
    assert "date" not in facts("May I vote for my father?")
    assert "date" in facts("Is the election in May 2027?") and "date" in facts("Is it on 5 May?")
