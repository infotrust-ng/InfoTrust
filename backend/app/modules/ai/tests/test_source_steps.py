"""Voting steps are shown in the source's own words."""

import pytest

from app.modules.ai.source_steps import asks_how_to_vote, asks_remote_voting, numbered_steps, use_source_steps
from app.services.qa_retrieval import _detected_english

# INEC's voter education page, as crawled (the page text has no line breaks).
PAGE = (
    "Home News Contact Us Voter Education & Guidelines Step-by-Step Election Day Voting Procedure 8:30 AM - 2:30 PM "
    "Polling units open nationwide at 8:30 AM . Accreditation and voting commence simultaneously and conclude at "
    "2:30 PM . However, every voter on the queue on or before 2:30 PM is entitled to vote. ⚠️ Strict Policy: NO PVC, "
    "NO VOTING! All voters must be physically present and verified through the BVAS device. 1 Arrival Join the Orderly "
    "Queue Arrive at your registered Polling Unit and join the orderly queue. Ensure you have your physical Permanent "
    "Voter Card (PVC) with you. 2 Verification Present Your PVC Present your Permanent Voter Card (PVC) to the Assistant "
    "Presiding Officer (APO II) who scans the card details on the BVAS reader. 3 Biometrics BVAS Biometric Accreditation "
    "The BVAS captures and verifies your fingerprint biometrics. If fingerprint capture fails, facial recognition "
    "authentication is instantly deployed. 4 Issuance Register Check & Ballot Paper The Assistant Presiding Officer "
    "(APO I) verifies your name on the register, marks the register, signs and stamps the official ballot paper, and "
    "hands it to you. 5 Secrecy Thumbprint in Secret Proceed to the private voting cubicle. Thumbprint cleanly inside "
    "the box corresponding to your chosen political party symbol using indelible ink. 6 & 7 Casting & Observation Cast "
    "Ballot & Observe Peacefully Fold your ballot vertically inward and drop it into the designated ballot box. You may "
    "leave or remain at least 300 meters away to observe open counting and results announcement. Download Full 2023-2027 "
    "Election Procedures PDF Get the official 8-page complete election procedure manual issued by INEC."
)
STEPS = (
    "Arrive at your registered Polling Unit and join the orderly queue. Ensure you have your physical Permanent Voter "
    "Card (PVC) with you.",
    "Present your Permanent Voter Card (PVC) to the Assistant Presiding Officer (APO II) who scans the card details on "
    "the BVAS reader.",
    "The BVAS captures and verifies your fingerprint biometrics. If fingerprint capture fails, facial recognition "
    "authentication is instantly deployed.",
    "The Assistant Presiding Officer (APO I) verifies your name on the register, marks the register, signs and stamps "
    "the official ballot paper, and hands it to you.",
    "Proceed to the private voting cubicle. Thumbprint cleanly inside the box corresponding to your chosen political "
    "party symbol using indelible ink.",
    "Fold your ballot vertically inward and drop it into the designated ballot box. You may leave or remain at least "
    "300 meters away to observe open counting and results announcement.",
)
# The live answer of 18 December 2026. Its last statement is wrong and the ballot is never cast.
LIVE = [
    "Polling units open at 8:30 AM and close at 2:30 PM.",
    "Arrive at your registered polling unit and join the orderly queue.",
    "Present your Permanent Voter Card (PVC) to the Assistant Presiding Officer (APO II) for scanning.",
    "The BVAS device captures your fingerprint; if it fails, facial recognition is used.",
    "The Assistant Presiding Officer (APO I) checks the register, marks it, signs and stamps the ballot paper, and "
    "gives it to you.",
    "Go to the private voting cubicle and place your thumbprint on the ballot box.",
]


def test_the_list_is_read_word_for_word():
    assert numbered_steps(PAGE) == STEPS
    assert all(step in PAGE for step in STEPS)


def test_the_wrong_live_answer_becomes_the_whole_source_list():
    shown = use_source_steps("What are the steps to vote at a polling unit?", LIVE, STEPS)
    assert shown == [LIVE[0], 0, 1, 2, 3, 4, 5]


@pytest.mark.parametrize("question", ["How do I vote?", "What is the voting procedure?", "how i go take vote"])
def test_one_reworded_step_is_enough_when_steps_are_asked_for(question):
    assert use_source_steps(question, [LIVE[-1]], STEPS) == list(range(6))


def test_a_quoted_part_of_a_step_is_completed():
    part = "If fingerprint capture fails, facial recognition authentication is instantly deployed."
    shown = use_source_steps("Which machine checks my face before I cast my ballot?", [part], STEPS)
    assert shown == [2] and "BVAS" in STEPS[2]


def test_an_answer_about_something_else_is_left_alone():
    answer = ["All voters must present their Permanent Voter Card for verification via the BVAS."]
    assert use_source_steps("Can I vote without a PVC?", answer, STEPS) == answer
    assert use_source_steps("How do I vote?", answer, ()) == answer


@pytest.mark.parametrize("text", [
    None, "", "No list here. Only sentences.", "Use 2 cards. 3 Officers stand there.",
    "See below. 1 Arrive early. 2 Bring your card.",
    "The list starts late. 2 Bring a card. 3 Join the queue. 4 Vote.",
])
def test_text_without_a_complete_list_has_no_steps(text):
    assert numbered_steps(text) == ()


def test_steps_without_headings_keep_every_word():
    text = "Do this. 1. INEC staff check your name. 2. You join the queue. 3. Officials hand you a ballot paper."
    assert numbered_steps(text) == (
        "INEC staff check your name.", "You join the queue.", "Officials hand you a ballot paper.")


def test_an_english_page_without_a_recorded_language_is_detected():
    assert _detected_english(PAGE) == "en"
    assert _detected_english("Hukumar zaɓe ta ƙasa za ta gudanar da zaɓen shugaban ƙasa a watan Janairu.") is None
    assert _detected_english("Wetin you go carry go polling unit na your PVC. Dem go check am with BVAS.") is None
    assert _detected_english(None) is None


@pytest.mark.parametrize("question,bare", [
    ("What are the steps to vote at a polling unit?", True), ("How do I vote on election day?", True),
    ("how to vote", True), ("What is the voting process?", True), ("How can I cast my ballot in the 2027 election?", True),
    ("How do I vote if I lost my PVC?", False), ("How do I vote from abroad?", False),
    ("What are the steps to transfer my voting unit?", False), ("How many people will vote?", False),
])
def test_only_the_bare_question_counts_as_asking_how_to_vote(question, bare):
    assert asks_how_to_vote(question) is bare


def test_steps_copied_with_their_number_and_heading_are_not_shown_twice():
    copied = [  # live, 18 December 2026
        "1 Arrival Join the Orderly Queue Arrive at your registered Polling Unit and join the orderly queue.",
        "Ensure you have your physical Permanent Voter Card (PVC) with you.",
        "2 Verification Present Your PVC Present your Permanent Voter Card (PVC) to the Assistant Presiding Officer "
        "(APO II) who scans the card details on the BVAS reader.",
        "3 Biometrics BVAS Biometric Accreditation The BVAS captures and verifies your fingerprint biometrics.",
        "6 & 7 Casting & Observation Cast Ballot & Observe Peacefully Fold your ballot vertically inward and drop it "
        "into the designated ballot box.",
    ]
    assert use_source_steps("What are the steps to vote at a polling unit?", copied, STEPS) == list(range(6))


@pytest.mark.parametrize("question,remote", [
    ("Can I vote online?", True), ("Can we vote from home in the 2027 elections?", True),
    ("Is online voting allowed in Nigeria?", True), ("Is it possible to vote on my phone?", True),
    ("Can I register online?", False), ("Can I vote online and what did INEC say about it?", False),
    ("Can I vote without a PVC?", False), ("How do I vote?", False),
])
def test_remote_voting_is_recognised_only_in_a_plain_question(question, remote):
    assert asks_remote_voting(question) is remote
