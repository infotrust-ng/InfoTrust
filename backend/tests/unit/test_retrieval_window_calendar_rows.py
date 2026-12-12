"""Excerpt window and calendar-row binding: minimal positive/negative pairs.

Passages are copied from public pages (an election calendar table and a press
release) and edited one variable at a time.
"""

import pytest

from app.services.evidence_gate import select_evidence
from app.services.qa_retrieval import _excerpt
from tests.unit.test_query_analysis_evidence_gate import analysis, evidence

PRESIDENTIAL = "When is the 2027 presidential election?"
GOVERNORSHIP = "When is the 2027 governorship election?"

HEADER = (
    "Full Election Calendar & Timetable Official schedule and approved timetable for upcoming "
    "federal & state constituency Bye-Elections, Presidential, and Governorship Elections in Nigeria. "
    "Filter: All S/N Election Title Category Scheduled Date Status Actions "
)
ROW_BYE = ("4 KANO (Dawakin Kudu State Constituency) Bye-Election State Constituency, Kano State "
           "Bye-Election September 19, 2026 Concluded Actions ")
ROW_PRES = ("5 Presidential / National Assembly Election Nationwide (36 States & FCT) General Election "
            "January 16, 2027 Upcoming Actions ")
ROW_GOV = ("6 Governorship / State House Of Assembly Election Participating States & State "
           "Constituencies Governorship February 6, 2027 Upcoming Actions ")
FOOTER = "Election Day Directives & Polling Information."


def _calendar(*rows):
    return HEADER + "".join(rows) + FOOTER


def _bind(question, text, title="Full Election Calendar"):
    result = select_evidence([evidence(text, title=title)], analysis(question))
    return result.sufficient, result.decisions[0].fact_bindings


# --- calendar rows -----------------------------------------------------------

def test_row_binds_type_and_date_from_the_same_row():
    assert _bind(PRESIDENTIAL, _calendar(ROW_BYE, ROW_PRES, ROW_GOV)) == (
        True, (("election.date", "", "2027-01-16"),))
    assert _bind(GOVERNORSHIP, _calendar(ROW_BYE, ROW_PRES, ROW_GOV)) == (
        True, (("election.date", "", "2027-02-06"),))


def test_governorship_row_never_answers_presidential_question():
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, ROW_GOV))[0]
    assert not _bind(GOVERNORSHIP, _calendar(ROW_BYE, ROW_PRES))[0]


@pytest.mark.parametrize("rows", [
    # Row 5 lost its date/status: the next row's date must not leak into it.
    (ROW_PRES.replace("January 16, 2027 Upcoming Actions ", ""), ROW_GOV),
    # Next row has no election type of its own: still two rows, not one.
    (ROW_PRES.replace("January 16, 2027 Upcoming Actions ", ""),
     "6 Participating States February 6, 2027 Upcoming Actions "),
])
def test_adjacent_row_date_never_leaks(rows):
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, *rows))[0]


@pytest.mark.parametrize("status", ["Concluded", "Postponed", "Cancelled", "Suspended"])
def test_row_status_must_be_in_force(status):
    row = ROW_PRES.replace("Upcoming", status)
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, row, ROW_GOV))[0]


def test_postponement_inside_the_row_title_blocks_binding():
    row = ROW_PRES.replace("General Election January", "General Election (Postponed) January")
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, row, ROW_GOV))[0]


def test_row_without_election_type_does_not_bind():
    row = "5 Nationwide (36 States & FCT) January 16, 2027 Upcoming Actions "
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, row, ROW_GOV))[0]


def test_row_naming_two_contests_is_ambiguous():
    row = "5 Presidential and Governorship Elections Nationwide January 16, 2027 Upcoming Actions "
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, row))[0]
    assert not _bind(GOVERNORSHIP, _calendar(ROW_BYE, row))[0]


def test_bye_election_rows():
    upcoming_bye = ROW_BYE.replace("September 19, 2026 Concluded", "March 13, 2027 Upcoming")
    # Concluded bye-election row: no answer.
    assert not _bind("When is the 2027 bye-election?", _calendar(ROW_BYE, ROW_GOV))[0]
    # The same row in force binds only to a bye-election question.
    assert _bind("When is the 2027 bye-election?", _calendar(upcoming_bye, ROW_GOV)) == (
        True, (("election.date", "", "2027-03-13"),))
    assert not _bind(PRESIDENTIAL, _calendar(upcoming_bye, ROW_GOV))[0]


def test_unnumbered_or_general_questions_stay_withheld():
    assert not _bind("When is the general election?", _calendar(ROW_BYE, ROW_PRES, ROW_GOV))[0]
    unnumbered = ROW_PRES.replace("5 Presidential", "Presidential")
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, unnumbered, ROW_GOV))[0]


@pytest.mark.parametrize("before, after", [
    # Independent-review cases (a)-(d), then variants.
    ("", " NOTICE: The 2027 Presidential Election has been postponed to a date to be announced."),
    ("NOTICE: The Commission has postponed the 2027 Presidential Election. ", ""),
    ("", " This timetable has been superseded by a revised timetable."),
    ("DRAFT timetable for consultation. ", ""),
    ("", " The 2027 Presidential Election has been rescheduled."),
    ("Revised timetable. ", ""),
    ("", " NOTICE: The 2027 Governorship Election has been postponed."),  # other contest: still blocks
    ("", " The governorship election was cancelled in two states."),
    ("Proposed timetable. ", ""),
    ("", " This timetable is under review and was amended on 1 December 2026."),
    ("Archived. ", ""),
])
def test_document_change_markers_outside_the_row_block_row_binding(before, after):
    text = before + _calendar(ROW_BYE, ROW_PRES, ROW_GOV) + after
    assert not _bind(PRESIDENTIAL, text)[0]
    assert not _bind(GOVERNORSHIP, text)[0]


@pytest.mark.parametrize("title", ["Draft Election Calendar", "Revised Election Calendar (superseded)",
                                   "Proposed Election Timetable"])
def test_title_change_markers_block_row_binding(title):
    assert not _bind(PRESIDENTIAL, _calendar(ROW_BYE, ROW_PRES, ROW_GOV), title=title)[0]


def test_other_rows_status_words_do_not_count_as_document_markers():
    # Row 4 is "Concluded": a row status, not a notice about the document.
    assert _bind(PRESIDENTIAL, _calendar(ROW_BYE, ROW_PRES, ROW_GOV))[0]
    assert not _bind("When is the 2027 senatorial election?", _calendar(ROW_BYE, ROW_PRES, ROW_GOV))[0]
    assert not _bind("When is the 2031 presidential election?", _calendar(ROW_BYE, ROW_PRES, ROW_GOV))[0]


# --- excerpt window ----------------------------------------------------------

LEAD = (
    "INEC SETS 28TH NOVEMBER, 2026 FOR NATIONWIDE MOCK ACCREDITATION EXERCISE The Chairman of the "
    "Commission has urged Nigerians to trust his leadership to deliver free, fair and credible general "
    "elections in 2027. Addressing the trust deficit left by the 2023 presidential election, the "
    "Chairman acknowledged that the controversies severely dented public confidence. "
)
FILLER = ("He said the Commission has procured extra devices and is constructing climate-controlled "
          "storage facilities in all states. ") * 40
ANSWER = ("The 2027 Presidential and National Assembly elections are scheduled for January 16, 2027, "
          "while the Governorship and State Houses of Assembly elections will hold on February 6, 2027.")
TAIL = " Return to Home Recent Press Releases Voter Services Portal."


def _gate_long(question, late_sentence):
    text = LEAD + FILLER + late_sentence + TAIL
    assert len(text) > 1600 * 2
    excerpt = _excerpt(text, list(analysis(question).content_terms), 1600)
    assert len(excerpt) <= 1600
    result = select_evidence([evidence(excerpt, title="Press release")], analysis(question))
    return excerpt, result


def test_late_answer_sentence_reaches_the_gate():
    excerpt, result = _gate_long(PRESIDENTIAL, ANSWER)
    assert ANSWER in excerpt and "2023 presidential election" in excerpt  # lead kept
    assert result.sufficient
    assert result.decisions[0].fact_bindings == (("election.date", "", "2027-01-16"),)
    _, governorship = _gate_long(GOVERNORSHIP, ANSWER)
    assert governorship.sufficient
    assert governorship.decisions[0].fact_bindings == (("election.date", "", "2027-02-06"),)


@pytest.mark.parametrize("decoy", [
    "The 2023 presidential election was held on February 25, 2023.",             # other cycle
    "The 2027 presidential election rehearsal is scheduled for November 28, 2026.",  # rehearsal
    "Unconfirmed posts claim the 2027 presidential election is scheduled for March 3, 2027.",
])
def test_late_decoy_reaches_the_gate_but_is_rejected(decoy):
    excerpt, result = _gate_long(PRESIDENTIAL, decoy)
    assert decoy in excerpt
    assert not result.sufficient


def test_short_text_excerpt_is_unchanged():
    text = LEAD + ANSWER
    terms = list(analysis(PRESIDENTIAL).content_terms)
    lowered = text.casefold()
    start = max(0, min(lowered.find(t) for t in terms if lowered.find(t) >= 0) - 100)
    assert _excerpt(text, terms, 1600) == text[start:start + 1600].strip()


def test_lead_is_kept_when_late_text_is_no_more_relevant():
    text = LEAD.replace("MOCK ", "") + FILLER + "Storage facilities were inspected." + TAIL
    terms = list(analysis(PRESIDENTIAL).content_terms)
    excerpt = _excerpt(text, terms, 1600)
    lowered = text.casefold()
    start = max(0, min(lowered.find(t) for t in terms if lowered.find(t) >= 0) - 100)
    assert excerpt == text[start:start + 1600].strip()


# --- far-away document notices (independent re-review) -----------------------

ROWS_PAGE = _calendar(ROW_PRES, ROW_GOV) + " "
WARDS = "The Commission continues voter education across all wards and local government areas. " * 40


def _gate_page(text, question=PRESIDENTIAL):
    excerpt = _excerpt(text, list(analysis(question).content_terms), 1600)
    assert len(excerpt) <= 1600
    return excerpt, select_evidence([evidence(excerpt, title="Full Election Calendar")], analysis(question))


def test_clean_long_calendar_page_still_answers():
    excerpt, result = _gate_page(ROWS_PAGE + WARDS)
    assert result.sufficient and result.decisions[0].fact_bindings == (("election.date", "", "2027-01-16"),)
    _, governorship = _gate_page(ROWS_PAGE + WARDS, GOVERNORSHIP)
    assert governorship.sufficient


@pytest.mark.parametrize("notice", [
    "NOTICE: All polls are rescheduled.",                                    # no shared query terms
    "NOTICE: The 2027 Presidential Election has been postponed.",            # shares query terms
    "This timetable has been superseded.",
    "Draft for consultation.",
    "NOTICE: The governorship poll is cancelled in Kano.",                  # other contest
])
def test_far_notice_reaches_the_gate_and_blocks_rows(notice):
    excerpt, result = _gate_page(ROWS_PAGE + WARDS + notice)
    assert notice.rstrip(".") in excerpt
    assert not result.sufficient
    _, governorship = _gate_page(ROWS_PAGE + WARDS + notice, GOVERNORSHIP)
    assert not governorship.sufficient


def test_notice_in_a_long_sentence_keeps_the_marker():
    notice = "NOTICE: " + "the commission thanks all stakeholders and partners " * 12 + "all polls are rescheduled."
    excerpt, result = _gate_page(ROWS_PAGE + WARDS + notice)
    assert "rescheduled" in excerpt and not result.sufficient


def test_short_text_with_notice_is_unchanged():
    text = ROWS_PAGE + "NOTICE: All polls are rescheduled."
    terms = list(analysis(PRESIDENTIAL).content_terms)
    lowered = text.casefold()
    start = max(0, min(lowered.find(t) for t in terms if lowered.find(t) >= 0) - 100)
    assert _excerpt(text, terms, 1600) == text[start:start + 1600].strip()
