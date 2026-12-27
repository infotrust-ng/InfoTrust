"""Other wordings are recognised, and similar ones that mean something else are not."""

import pytest

from app.services.query_analysis import analyze_question
from app.services.question_wording import about_somebody_else, asks_to_vote_for_another, settles_voting_for_another, usual_words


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


@pytest.mark.parametrize("text", [
    "Are proxies accepted at polling units?", "if I do not go can my friend vote for me", "is it illegal to vote for another voter",
    "why can I not vote for my husband", "can anyone vote in my name", "Can I vote in place of my husband?"])
def test_a_question_that_only_a_page_about_voting_for_others_can_answer(text):
    assert asks_to_vote_for_another(text)


@pytest.mark.parametrize("text", [
    "Can someone else see who I vote for?", "Can I vote with my name misspelled on the register?", "Can I vote in my place of residence?",
    "What happens if another voter photographs my ballot?", "Can someone else collect my PVC?", "Can I vote in another state?",
    "Can another person be with me when I vote?", "Can I vote for my father's party?", "Can my mother vote for the president?"])
def test_other_questions_about_people_who_vote_keep_their_pages(text):
    assert not asks_to_vote_for_another(text)


@pytest.mark.parametrize(("text", "settles"), [
    ("A voter cannot vote for another person.", True), ("Every voter must vote in person.", True),
    ("A blind voter may be accompanied by a person of their choice.", True),
    ("Polling units open at 8:30 am and close at 2:30 pm.", False), ("INEC has 176,846 polling units.", False)])
def test_sharing_the_word_vote_does_not_settle_it(text, settles):
    assert settles_voting_for_another(text) is settles


def test_who_is_and_the_month_of_may():
    facts = lambda text: analyze_question(text).core_facts  # noqa: E731
    assert "identity" in facts("Who is the INEC chairman?") and "identity" in facts("Tell me who is the chairman of INEC")
    assert "identity" not in facts("can I vote for my brother who is abroad")
    assert "date" not in facts("May I vote for my father?")
    assert "date" in facts("Is the election in May 2027?") and "date" in facts("Is it on 5 May?")
