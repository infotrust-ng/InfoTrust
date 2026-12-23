import pytest

from app.services.review_scope import suggest_scope


@pytest.mark.parametrize(("title", "publisher", "source", "expected"), [
    # Pages waiting in the live queue, and pages already approved as nigeria/general.
    ("UPDATED FINAL LIST OF CANDIDATES FOR 2027 GOVERNORSHIP ELECTION - INEC Nigeria Press", "INEC", "INEC",
     ("nigeria", "governorship")),
    ("UPDATED LIST OF CANDIDATES FOR 2027 PRESIDENTIAL ELECTION - INEC", "INEC", "INEC", ("nigeria", "presidential")),
    ("UPDATED LIST OF CANDIDATES FOR 2027 SENATORIAL DISTRICT ELECTION", "INEC", "INEC", ("nigeria", "senatorial")),
    ("UPDATED LIST OF CANDIDATES FOR JAN, 2027 NATIONAL ASSEMBLY ELECTION", "INEC", "INEC", ("nigeria", "general")),
    ("About Us - Independent National Electoral Commission", "INEC", "INEC", ("nigeria", "general")),
    ("2023 Election Procedure", "INEC", "INEC", ("nigeria", "general")),
    ("Voter Education & Guidelines | INEC Nigeria", "INEC", "INEC", ("nigeria", "general")),
    ("Full Election Calendar - Independent National Electoral Commission", "INEC", "INEC", ("nigeria", "general")),
    ("Faq – Lagos State Independent Electoral Commission, LASIEC", None, "LASIEC", ("lagos", "local_government")),
    ("Timetable for the Kano bye-election", "INEC", "INEC", ("nigeria", "bye_election")),
    ("FCT Area Council Elections 2026", "INEC", "INEC", ("nigeria", "local_government")),
    ("Presidential and governorship elections: what to bring", "INEC", "INEC", ("nigeria", "general")),
])
def test_scope_is_suggested_from_the_title_and_publisher(title, publisher, source, expected):
    got = suggest_scope(title=title, publisher=publisher, source_name=source)
    assert (got.jurisdiction, got.election_type) == expected
    assert got.reason


def test_the_body_is_never_read_and_a_missing_title_is_general():
    assert (suggest_scope(title=None, publisher=None, source_name=None).election_type) == "general"


def test_a_state_named_on_an_inec_page_does_not_narrow_it_to_that_state():
    got = suggest_scope(title="Lagos governorship election update", publisher="INEC", source_name="INEC")
    assert (got.jurisdiction, got.election_type) == ("nigeria", "governorship")


def test_a_commission_whose_state_cannot_be_told_falls_back_to_the_title():
    got = suggest_scope(title="Faq", publisher=None, source_name="State Independent Electoral Commission")
    assert (got.jurisdiction, got.election_type) == ("nigeria", "general")
