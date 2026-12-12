"""Structure-aware passage selection for long documents: minimal pairs.

Every document below is invented for these tests (fictional people, groups and
addresses). Each pair changes one thing and checks that the record that answers
the question reaches the excerpt, and that nothing else is pulled in instead.
"""

import pytest

from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import _excerpt, _units
from tests.unit.test_query_analysis_evidence_gate import analysis, evidence

HEAD = ("Registered Associations Home / Associations 20 Listed Groups Official Register Showing 20 "
        "groups. Click on any card to view the full profile. ")
FILLER_GROUPS = [
    ("KLM", "Kindred League Movement"), ("RST", "Rising Star Trust"), ("BVN", "Bold Voices Network"),
    ("CQA", "Common Quest Alliance"), ("DWF", "Dawn Watch Forum"), ("EHG", "Eastern Hope Guild"),
    ("FMC", "Fair Morning Circle"), ("GRX", "Green Ridge Exchange"), ("HPL", "Harbour Path League"),
    ("JTS", "Just Tide Society"), ("KWO", "Keen Wave Order"), ("LUM", "Lamp Union Movement"),
    ("MVQ", "Meadow Vale Quorum"), ("NXA", "North Axis Assembly"), ("OBR", "Open Bridge Rally"),
    ("PZD", "Pine Zone Dialogue"),
]


def _card(acronym, name, chair, n):
    return (f"View Full Details → {acronym} {name} National Chairman Hon. {chair} National Secretary "
            f"Dr. Funmi E. Adeyemi No. {n} Palm Close, Area {n}, Abuja. ")


def _register(target=None, *, at_end=True):
    cards = [_card(a, nm, f"Tunde K. Bakare{i}", i + 3) for i, (a, nm) in enumerate(FILLER_GROUPS)]
    if target:
        cards.insert(len(cards) if at_end else 1, target)
    return HEAD + "".join(cards) + "Return to Home Cookie Policy."


TARGET = _card("YPP", "Young Progressives Party", "Ngozi B. Okafor", 41)
TARGET_RECORD = "YPP Young Progressives Party National Chairman Hon. Ngozi B. Okafor National Secretary"
QUESTION = "Who is the YPP national chairman on the register?"


def _excerpt_for(question, text):
    a = analysis(question)
    terms = list(a.content_terms)
    entities = (*a.parties, *a.states, *a.person_names)
    return _excerpt(text, terms, 1600, entities), a


# --- sentence units ------------------------------------------------------------

def test_titles_initials_and_decimals_do_not_end_a_sentence():
    text = "The chairman is Hon. Ngozi B. Okafor of Area 3. Polls run 8.30am to 2.30pm daily."
    spans = [text[a:b].strip() for a, b in _units(text)]
    assert spans == ["The chairman is Hon. Ngozi B. Okafor of Area 3.", "Polls run 8.30am to 2.30pm daily."]


def test_real_sentence_ends_still_split_including_after_quotes():
    text = 'He said "we are ready." The count starts at noon. Is it final? Yes!'
    spans = [text[a:b].strip() for a, b in _units(text)]
    assert spans == ['He said "we are ready."', "The count starts at noon.", "Is it final?", "Yes!"]


# --- a record far down a long card list ------------------------------------------

def _gate(excerpt, a):
    return select_evidence([evidence(excerpt, title="Registered Associations")], a).decisions[0].reasons


def test_far_record_is_shown_whole_with_its_acronym_and_value():
    text = _register(TARGET)
    assert text.find(TARGET_RECORD) > 1600 * 1.5
    excerpt, a = _excerpt_for(QUESTION, text)
    assert len(excerpt) <= 1600
    assert TARGET_RECORD in excerpt
    assert "entity_mismatch" not in _gate(excerpt, a)


def test_gate_sees_the_same_record_wherever_it_sits_in_the_list():
    far, a = _excerpt_for(QUESTION, _register(TARGET))
    near, _ = _excerpt_for(QUESTION, _register(TARGET, at_end=False))
    assert TARGET_RECORD in near
    assert _gate(far, a) == _gate(near, a)


def test_group_missing_from_the_list_pulls_no_other_record_and_is_rejected():
    excerpt, a = _excerpt_for(QUESTION, _register())
    assert "YPP" not in excerpt
    assert "entity_mismatch" in _gate(excerpt, a)


def test_name_split_by_a_title_is_not_pulled_without_its_record():
    # The person asked about appears far down; the excerpt must carry the group
    # the person belongs to, never the bare name fragment after "Hon.".
    excerpt, _ = _excerpt_for("Is Ngozi B. Okafor the YPP national chairman?", _register(TARGET))
    assert TARGET_RECORD in excerpt
    assert "\nNgozi" not in excerpt


# --- term matching -----------------------------------------------------------------

LEAD = ("Commission update. The Commission met stakeholders in Abuja on Monday and reviewed the "
        "preparations for the next cycle in detail. ") * 20


def test_term_matches_at_word_start_only():
    # Under substring matching both late sentences match "stand" and "budget".
    late_wrong = "The outstanding budget lines were reviewed again."
    late_right = "We stand by this budget."
    text = "Budget notes. " + LEAD + late_wrong + " " + late_right
    excerpt, _ = _excerpt_for("Do they stand by the budget?", text)
    assert late_right in excerpt
    assert late_wrong not in excerpt


def test_plural_of_a_term_still_matches():
    late = "PVCs are collected at the ward offices between 9.00am and 3.00pm daily."
    excerpt, _ = _excerpt_for("Where are PVC collected each day?", LEAD + late + " Return to Home.")
    assert late in excerpt


# --- long run-on directories (no sentence ends) ------------------------------------

def _directory(rows):
    return ("State Offices Directory Showing 30 offices " + " ".join(rows)
            + " Return to Home Cookie Policy.")


STATES = ["abia", "adamawa", "bauchi", "benue", "borno", "cross river", "delta", "edo", "ekiti", "enugu",
          "gombe", "imo", "jigawa", "kaduna", "katsina", "kebbi", "kogi", "kwara", "nasarawa", "niger"]


def _row(state, rec, lgas):
    title = state.title()
    return (f"{title} State Capital: Town{lgas} INEC State Headquarters, Main Road, {title} State "
            f"Resident Electoral Commissioner Prof. {rec} View Profile Summary {lgas} LGAs LGA Directory (PDF)")


def test_far_row_in_a_run_on_directory_keeps_label_and_value_together():
    rows = [_row(s, f"Fictional Person{i}", 10 + i) for i, s in enumerate(STATES)]
    rows.append(_row("zamfara", "Amina Q. Lawal", 14))
    text = _directory(rows)
    assert len(_units(text)) <= 2  # effectively one unit: no sentence ends inside
    excerpt, _ = _excerpt_for("How many LGAs does Zamfara State have?", text)
    assert "Zamfara State Resident Electoral Commissioner Prof. Amina Q. Lawal View Profile Summary 14 LGAs" in excerpt


def test_state_absent_from_directory_pulls_no_row():
    rows = [_row(s, f"Fictional Person{i}", 10 + i) for i, s in enumerate(STATES)]
    text = _directory(rows)
    excerpt, _ = _excerpt_for("How many LGAs does Zamfara State have?", text)
    assert "zamfara" not in excerpt.casefold()
    assert "\n…\n" not in excerpt or "Zamfara" not in excerpt


# --- document change notices still attach --------------------------------------------

def test_far_change_notice_still_attaches_to_a_far_record():
    text = _register(TARGET) + " NOTICE: This register has been superseded by a revised register."
    excerpt, _ = _excerpt_for(QUESTION, text)
    assert "superseded" in excerpt
    assert "YPP" in excerpt
    assert len(excerpt) <= 1600


def test_no_notice_is_invented_when_the_document_has_none():
    excerpt, _ = _excerpt_for(QUESTION, _register(TARGET))
    assert "superseded" not in excerpt and "NOTICE" not in excerpt


def test_a_group_name_is_not_attached_as_a_change_notice():
    # "Just Tide Society" contains a context noun the rule parser watches for; it
    # says nothing about the register changing and must not take the notice slot.
    excerpt, _ = _excerpt_for(QUESTION, _register(TARGET))
    assert "Just Tide Society" not in excerpt
    assert TARGET_RECORD in excerpt


# --- review fixes: scope notices and uncertainty cues ---------------------------------

CREDENTIAL_Q = "What must voters present at the polling unit?"
CREDENTIAL_RULE = "Voters must present their PVC at the polling unit before accreditation. "
PADDING = "The Commission continues voter education across all wards and local government areas. " * 34


def _credential(text):
    a = analysis(CREDENTIAL_Q)
    excerpt = _excerpt(text, list(a.content_terms), 1600, (*a.parties, *a.states))
    return excerpt, select_evidence([evidence(excerpt, title="Voter guide")], a)


def test_credential_rule_without_scope_notice_is_accepted():
    excerpt, result = _credential(CREDENTIAL_RULE + PADDING + "Thank you for reading.")
    assert result.sufficient


@pytest.mark.parametrize("notice", [
    "These rules apply only to the students union election at the university.",
    "This guidance is for the party convention delegates only.",
    "These rules apply only to the Students Union election.",
    "The council members alone are bound by this procedure.",
])
def test_far_scope_notice_reaches_the_gate_and_is_rejected(notice):
    excerpt, result = _credential(CREDENTIAL_RULE + PADDING + notice)
    assert notice.rstrip(".")[:30] in excerpt
    assert not result.sufficient


def test_organisation_name_far_away_is_not_a_scope_notice():
    text = CREDENTIAL_RULE + PADDING + "Contact the Nigerian Bar Association or the African Action Congress office."
    excerpt, result = _credential(text)
    assert "Association" not in excerpt and "Congress" not in excerpt
    assert result.sufficient


UNCERTAIN_CUES = [
    "Do not bring phones into the voting cubicle. ",
    "Lost your card? Visit the local office. ",
    "Ask an official if you need help. ",
]


@pytest.mark.parametrize("cue", UNCERTAIN_CUES)
def test_uncertainty_cue_in_body_does_not_hide_a_far_withdrawal_notice(cue):
    notice = "This voter guide was withdrawn and replaced by a revised guide."
    excerpt, result = _credential(CREDENTIAL_RULE + cue + PADDING + notice)
    assert "withdrawn" in excerpt
    assert not result.sufficient


@pytest.mark.parametrize("cue", UNCERTAIN_CUES)
def test_uncertainty_cue_in_body_does_not_hide_a_far_supersession_notice(cue):
    notice = "This voter guide has been superseded by a revised guide."
    excerpt, _ = _credential(CREDENTIAL_RULE + cue + PADDING + notice)
    assert "superseded" in excerpt


@pytest.mark.parametrize("cue", UNCERTAIN_CUES)
def test_uncertainty_cue_in_body_without_notice_still_answers(cue):
    excerpt, result = _credential(CREDENTIAL_RULE + cue + PADDING + "Thank you for reading.")
    assert "Thank you" not in excerpt
    assert result.sufficient


def test_notice_already_in_title_is_not_repeated_but_far_notice_attaches_without_one():
    text = CREDENTIAL_RULE + "Lost your card? Visit the local office. " + PADDING + "This voter guide was withdrawn."
    terms = list(analysis(CREDENTIAL_Q).content_terms)
    assert "withdrawn" not in _excerpt(text, terms, 1600, (), "Withdrawn voter guide")
    assert "withdrawn" in _excerpt(text, terms, 1600, (), "Voter guide")


# --- re-review R1: a title notice covers only a body notice of the same kind -----------

LIST_Q = "Which states will hold governorship elections in 2031?"
LIST_BODY = "Governorship elections in 2031 will hold in Ondo, Kogi and Bayelsa. "


def _list_excerpt(title, notice):
    a = analysis(LIST_Q)
    text = LIST_BODY + PADDING + notice
    return _excerpt(text, list(a.content_terms), 1600, (*a.parties, *a.states), title)


@pytest.mark.parametrize("title", [
    "UPDATED TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
    "FINAL TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
    "REVISED TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
    "UPDATED FINAL LIST OF STATES FOR 2031 GOVERNORSHIP ELECTIONS",
    "TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
])
@pytest.mark.parametrize("notice", [
    "This timetable has been postponed indefinitely.",
    "This timetable was superseded by a later notice.",
    "This timetable was withdrawn by the Commission.",
    "These dates apply only to the students union polls.",
])
def test_title_of_another_kind_never_hides_a_body_notice(title, notice):
    excerpt = _list_excerpt(title, notice)
    assert notice.rstrip(".") in excerpt
    gate = select_evidence([evidence(excerpt, title=title)], analysis(LIST_Q))
    assert not gate.sufficient


@pytest.mark.parametrize("title, notice", [
    ("POSTPONED: TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS", "This timetable has been postponed indefinitely."),
    ("MOCK TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS", "This is a mock timetable for training."),
])
def test_title_notice_of_the_same_kind_is_not_repeated(title, notice):
    assert notice.rstrip(".") not in _list_excerpt(title, notice)


@pytest.mark.parametrize("title", [
    "DRAFT TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
    "WITHDRAWN: TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
    "MOCK TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS",
])
@pytest.mark.parametrize("notice", [
    "This timetable has been postponed indefinitely.",
    "These dates apply only to the students union polls.",
    "Thank you for reading.",
])
def test_a_title_notice_that_rejects_alone_keeps_the_page_rejected(title, notice):
    excerpt = _list_excerpt(title, notice)
    assert not select_evidence([evidence(excerpt, title=title)], analysis(LIST_Q)).sufficient


def test_edition_label_in_body_does_not_hide_a_far_postponement():
    a = analysis(LIST_Q)
    text = LIST_BODY + "This page was updated by the Commission. " + PADDING + "This timetable has been postponed indefinitely."
    excerpt = _excerpt(text, list(a.content_terms), 1600, (), "TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS")
    assert "postponed indefinitely" in excerpt


def test_list_page_without_notice_gets_none():
    excerpt = _list_excerpt("TIMETABLE FOR 2031 GOVERNORSHIP ELECTIONS", "Thank you for reading.")
    assert "Thank you" not in excerpt
