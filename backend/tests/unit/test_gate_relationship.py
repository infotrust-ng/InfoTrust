"""Minimal pairs for the evidence gate's requested-relationship rules (agent GATE).

Every rule is tested with a negative case (topical overlap without the requested
relationship must not be sufficient) and a positive case (a passage that states
the relationship stays sufficient). All sentences, places, names and years are
invented for these tests; none is taken from or modelled on an evaluation item.
"""

import datetime
import uuid

import pytest

from app.modules.ai.qa_schemas import QAEvidence
from app.services.evidence_gate import select_evidence
from app.services.query_analysis import analyze_question

AS_OF = datetime.datetime(2026, 12, 9, 9, 0, tzinfo=datetime.timezone.utc)


def analysis(question):
    return analyze_question(question, original_text=question, language="en", asked_at=AS_OF)


def evidence(text, *, title="Official record"):
    when = datetime.datetime(2026, 11, 30, tzinfo=datetime.timezone.utc)
    return QAEvidence(
        evidence_id=uuid.uuid4(), kind="official_source", review_status="approved_source",
        publisher="INEC", url=f"https://inecnigeria.org/{uuid.uuid4()}", excerpt=text,
        title=title, language="en", published_at=when, retrieved_at=when, superseded=False,
        report_label=None, source_type="official",
        source_name="Independent National Electoral Commission", source_authority=None,
        content_hash=str(uuid.uuid4()),
    )


def gate(question, *texts, title="Official record"):
    return select_evidence([evidence(text, title=title) for text in texts], analysis(question))


def reasons_of(selection):
    return set(selection.reasons) | {r for d in selection.decisions for r in d.reasons}


# --- forecasts, advice and unattributed judgements abstain explicitly ----------

ONDO_SCHEDULE = "The commission has fixed 14 March 2031 for the Ondo governorship election."


def test_outcome_forecast_abstains_even_with_on_topic_official_evidence():
    selection = gate("Is the ruling party likely to win the Ondo governorship contest in 2031?",
                     ONDO_SCHEDULE)
    assert not selection.sufficient
    assert selection.selected == ()
    assert selection.reasons == ("non_factual_question", "prediction_not_answerable")


def test_scheduled_fact_about_the_same_election_is_still_answered():
    question = "On what date does Ondo choose its governor in 2031, at the governorship election?"
    assert analysis(question).non_factual is None
    assert gate(question, ONDO_SCHEDULE).sufficient


@pytest.mark.parametrize("question", [
    "Can you predict the Kogi governorship result?",
    "Will the ruling party lose Ondo in 2031?",
    "Who will be the next governor of Kogi?",
    "Which party go win for Ondo?",
    "Will the incumbent be re-elected in Kogi?",
    "Is the ruling party going to retain power in Ondo?",
])
def test_forecast_forms_are_non_factual(question):
    assert analysis(question).non_factual == "prediction"


@pytest.mark.parametrize("question", [
    "How many votes does a contestant need to win outright in round one?",
    "Will polling units open at 8 am on election day?",
    "When will the winner of the Ondo contest be announced?",
    "Who won the Ondo governorship contest in 2019?",
    "Will voting take place in every ward of Ondo?",
    "Will a contestant lose if they fall short of a quarter of the votes in most states?",
    "Does any party forfeit the seat if its candidate dies before polling?",
])
def test_rules_schedules_and_past_results_are_not_forecasts(question):
    assert analysis(question).non_factual is None


@pytest.mark.parametrize("question", [
    "Who should I vote for in the Ondo election?",
    "Which is the best party for young voters?",
    "Which candidate should Nigerians support in Kogi?",
    "Is the ruling party the right choice for Ondo?",
])
def test_requests_for_voting_advice_are_non_factual(question):
    assert analysis(question).non_factual == "opinion"


@pytest.mark.parametrize("question", [
    "Where should I vote on election day?",
    "Should I bring my voter card to the polling unit?",
    "Which candidates are on the Ondo ballot?",
])
def test_procedural_should_and_ballot_questions_are_not_advice(question):
    assert analysis(question).non_factual is None


CARD_REPORT = ("The commission described the voter card distribution in Ondo as successful after "
               "91 percent of cards were collected.")


def test_unattributed_judgement_abstains():
    selection = gate("Was the voter card distribution in Ondo successful?", CARD_REPORT)
    assert not selection.sufficient
    assert "evaluative_not_answerable" in selection.reasons
    assert analysis("Did the collation in Kogi go smoothly?").non_factual == "evaluative"


def test_attributed_judgement_is_a_factual_question_about_a_statement():
    question = "Did the commission describe the voter card distribution in Ondo as successful?"
    assert analysis(question).non_factual is None
    assert gate(question, CARD_REPORT).sufficient


@pytest.mark.parametrize("question", [
    "Which conditions make a poll free and fair under the 2022 statute?",
    "What makes a count free and fair according to the observers' charter?",
    "Is the card reader reliable for accreditation?",
])
def test_questions_about_criteria_or_devices_are_not_judgements(question):
    assert analysis(question).non_factual is None


# --- the requested attribute must be stated --------------------------------------

def test_attribute_question_needs_the_attribute_not_just_the_election():
    question = "What was the participation rate among women in the 2019 Ondo poll?"
    without = gate(question, "The 2019 Ondo poll had 1,822,346 registered voters, many of them women.")
    assert not without.sufficient
    assert "focus_missing" in reasons_of(without)
    stated = gate(question, "The participation rate among women in the 2019 Ondo poll was 41 percent.")
    assert stated.sufficient


def test_slot_head_uses_its_modifier():
    question = "What is the INEC helpdesk phone number?"
    assert gate(question, "Call the INEC helpdesk on 0800-000-1111 for enquiries.").sufficient
    assert not gate(question, "INEC publishes election notices and contact guides on its website.").sufficient


# --- content questions need the content, not a headline ----------------------------

LISTING = ("Press releases. NOTICE ON DUPLICATE VOTER CARDS IN KOGI Read more. "
           "Voter cards are collected at ward offices. Cookie policy.")


def test_headline_in_a_listing_does_not_answer_what_was_announced():
    question = "What did the commission announce regarding duplicate voter cards in Kogi?"
    selection = gate(question, LISTING)
    assert not selection.sufficient
    assert "headline_only" in reasons_of(selection)


def test_statement_prose_answers_what_was_announced():
    question = "What did the commission announce regarding duplicate voter cards in Kogi?"
    selection = gate(question, "The commission announced that duplicate voter cards found in Kogi "
                               "have been cancelled and replacements printed.")
    assert selection.sufficient


def test_named_framework_must_be_described_in_prose():
    question = "Explain what the ZETRA storage framework is about."
    headline = gate(question, "Latest: GUIDANCE ON THE ZETRA STORAGE FRAMEWORK FOR DEVICES Read more. "
                              "Our framework pages use cookies and storage.")
    assert not headline.sufficient
    prose = gate(question, "The ZETRA storage framework sets rules for keeping election devices cool.")
    assert prose.sufficient


# --- a named instrument includes its year ------------------------------------------

def test_instrument_with_a_different_year_is_a_different_entity():
    question = "Under the Collation Code 2030, how must officers announce totals?"
    other_year = gate(question, "The Collation Code 2022 requires presiding officers at each polling "
                                "unit to announce totals aloud, and it still applied in 2030.")
    assert not other_year.sufficient
    assert "instrument_mismatch" in reasons_of(other_year)
    same = gate(question, "Section 9 of the Collation Code 2030 requires presiding officers at each "
                          "polling unit to announce totals aloud.")
    assert same.sufficient


# --- a count must count the requested thing ---------------------------------------

def test_count_needs_a_number_of_the_counted_thing():
    question = "How many ballot boxes will INEC send to Kogi?"
    per_box = gate(question, "Each ballot box sent to Kogi by INEC serves up to 750 voters.")
    assert not per_box.sufficient
    assert "count_relationship_missing" in reasons_of(per_box)
    stated = gate(question, "INEC will send 4,100 ballot boxes to Kogi.")
    assert stated.sufficient


def test_number_of_statement_counts_its_noun():
    question = "How many voters can one polling unit in Kogi have?"
    assert gate(question, "In Kogi the number of voters per polling unit is capped at 750.").sufficient
    assert not gate(question, "INEC runs voter help lines in Kogi 24/7 for polling unit queries.").sufficient


# --- list questions need values of the requested kind bound to the scope -----------

STATE_QUESTION = "In which states will the 2031 governorship elections take place?"
STATE_LIST = "Governorship elections in 2031 will be conducted in Ondo, Kogi and Bayelsa."


def test_state_list_question_is_not_answered_by_a_date_or_an_incidental_state():
    date_only = gate(STATE_QUESTION, "Governorship elections will be conducted on 14 March 2031 "
                                     "in the participating states.")
    assert not date_only.sufficient
    incidental = gate(STATE_QUESTION, "Looking to 2031, the chairman praised the Ondo and Kogi "
                                      "governorship polls held last year.")
    assert not incidental.sufficient


def test_state_list_bound_to_the_election_is_answered():
    assert gate(STATE_QUESTION, STATE_LIST).sufficient


def test_candidate_list_needs_named_candidates_not_one_official():
    question = "Which candidates are standing in the 2031 Ondo governorship race?"
    announcement = gate(question, "The roll of 2031 governorship candidates in Ondo will follow next "
                                  "month, said Prof. Musa Lawal.")
    assert not announcement.sufficient
    listed = gate(question, "Candidates in the 2031 Ondo governorship race are Dr. Ada Bello (APC) "
                            "and Mr. Tunde Okafor (PDP).")
    assert listed.sufficient


# --- a list on a page that withdraws or qualifies it is not an answer ---------------

NOTICES = [
    " This timetable has been postponed.",
    " The list above is superseded by a revised list.",
    " This draft has been withdrawn.",
    " These arrangements are proposed and unconfirmed.",
    " The list above was used for a mock exercise.",
]
PARTY_QUESTION = "Which parties are contesting the 2031 Ondo governorship election?"
PARTY_LIST = ("Parties on the ballot for the 2031 Ondo governorship election are the "
              "All Progressives Congress (APC), the Labour Party (LP) and the PDP.")
CANDIDATE_QUESTION = "Which candidates are standing in the 2031 Ondo governorship race?"
CANDIDATE_LIST = ("Candidates in the 2031 Ondo governorship race are Dr. Ada Bello (APC) "
                  "and Mr. Tunde Okafor (PDP).")


@pytest.mark.parametrize("notice", NOTICES)
@pytest.mark.parametrize("question,listing", [
    (STATE_QUESTION, STATE_LIST),
    (PARTY_QUESTION, PARTY_LIST),
    (CANDIDATE_QUESTION, CANDIDATE_LIST),
])
def test_change_notice_on_the_page_blocks_a_list(question, listing, notice):
    selection = gate(question, listing + notice)
    assert not selection.sufficient
    assert "change_notice" in reasons_of(selection)


@pytest.mark.parametrize("question,listing", [
    (STATE_QUESTION, STATE_LIST),
    (PARTY_QUESTION, PARTY_LIST),
    (CANDIDATE_QUESTION, CANDIDATE_LIST),
])
def test_same_list_without_a_notice_is_answered(question, listing):
    assert gate(question, listing).sufficient


def test_party_names_containing_congress_are_not_a_notice():
    # "Congress" is a context noun in rule scoping; inside a party name it is not
    # a change to the list.
    assert gate(PARTY_QUESTION, PARTY_LIST).sufficient


def test_updated_list_label_names_the_current_version():
    labelled = "UPDATED FINAL LIST. " + CANDIDATE_LIST
    assert gate(CANDIDATE_QUESTION, labelled).sufficient
    revised = CANDIDATE_LIST + " This list has since been revised."
    assert not gate(CANDIDATE_QUESTION, revised).sufficient


def test_uncertain_list_sentence_is_not_an_answer():
    hedged = "Governorship elections in 2031 could be conducted in Ondo, Kogi and Bayelsa."
    selection = gate(STATE_QUESTION, hedged)
    assert not selection.sufficient
    assert "uncertain_list" in reasons_of(selection)


# --- a voter-credential rule on a page that withdraws or limits it ------------------

from app.services.evidence_gate import _credential_notice_reasons  # noqa: E402

CARD_QUESTION = "Am I allowed to cast a ballot without my voter card?"
CARD_RULE = "Each voter must present their voter card to the polling officials before being accredited."
ORG_NAMES = " The notice was co-signed by the Riverside Traders Union and the Northern Youth Congress."


@pytest.mark.parametrize("notice", [
    " These instructions have since been superseded.",
    " The instructions above are postponed until further notice.",
    " This instruction is being revised.",
    " The instruction was withdrawn last week.",
    " Draft instructions for comment.",
    " This instruction does not apply to voters abroad.",
    " These instructions are for observers only.",
])
def test_credential_rule_with_a_notice_is_not_in_force(notice):
    selection = gate(CARD_QUESTION, CARD_RULE + notice)
    assert not selection.sufficient
    assert "rule_not_in_force" in reasons_of(selection)


def test_credential_notice_in_the_title_counts():
    selection = gate(CARD_QUESTION, CARD_RULE, title="Superseded polling instructions")
    assert not selection.sufficient


def test_plain_credential_rule_is_answered():
    assert gate(CARD_QUESTION, CARD_RULE).sufficient


def test_gate_notice_check_ignores_organisation_names():
    # "Union" and "Congress" closing a capitalised name are not notices.
    assert _credential_notice_reasons(analysis(CARD_QUESTION), evidence(CARD_RULE + ORG_NAMES)) == []


def test_credential_rule_with_organisation_names_is_answered():
    assert gate(CARD_QUESTION, CARD_RULE + ORG_NAMES).sufficient


# --- list notices in the title; annulment notices ---------------------------------

@pytest.mark.parametrize("title", [
    "DRAFT ROLL OF ONDO GOVERNORSHIP CONTESTANTS",
    "Provisional roll of contestants (superseded)",
    "UPDATED FINAL LIST - WITHDRAWN",
])
def test_list_notice_in_the_title_blocks_the_list(title):
    selection = gate(CANDIDATE_QUESTION, CANDIDATE_LIST, title=title)
    assert not selection.sufficient
    assert "change_notice" in reasons_of(selection)


@pytest.mark.parametrize("title", ["Roll of Ondo governorship contestants", "UPDATED FINAL LIST OF CONTESTANTS"])
def test_neutral_or_current_version_title_keeps_the_list(title):
    assert gate(CANDIDATE_QUESTION, CANDIDATE_LIST, title=title).sufficient


def test_current_version_title_does_not_hide_a_body_notice():
    selection = gate(CANDIDATE_QUESTION, CANDIDATE_LIST + " The list above is postponed.",
                     title="UPDATED LIST OF CONTESTANTS")
    assert not selection.sufficient


@pytest.mark.parametrize("notice", [
    " The tribunal has annulled these results.",
    " The court nullified the list above.",
    " This list is void.",
    " The list above was declared null and void.",
    " These polls are invalid.",
])
def test_annulment_blocks_a_list(notice):
    assert not gate(STATE_QUESTION, STATE_LIST + notice).sufficient


def test_annulled_credential_rule_is_not_in_force():
    selection = gate(CARD_QUESTION, CARD_RULE + " This instruction was annulled by the court.")
    assert not selection.sufficient
    assert "rule_not_in_force" in reasons_of(selection)


def test_invalid_ballot_wording_inside_a_rule_is_not_an_annulment():
    rule = CARD_RULE + " A ballot paper without the official stamp is invalid."
    assert gate(CARD_QUESTION, rule).sufficient


def test_inec_calendar_wording_answers_whether_a_pvc_is_needed():
    rule = ("Accreditation and voting proceed simultaneously from 8:30 AM to 2:30 PM on scheduled election days. "
            "All voters must present their Permanent Voter Card (PVC) for verification via the Bimodal Voter "
            "Accreditation System (BVAS).")
    for question in ("Can I vote without a PVC?", "What do I need to bring to vote?"):
        assert select_evidence([evidence(rule)], analysis(question)).sufficient, question
        assert not select_evidence([evidence("Here you can view PVC Statistics across states and wards.")],
                                   analysis(question)).sufficient
        assert not select_evidence([evidence("DRAFT. " + rule)], analysis(question)).sufficient
