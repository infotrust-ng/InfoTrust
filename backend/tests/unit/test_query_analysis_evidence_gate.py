"""Phase 2 query-analysis and evidence-gate regression tests."""

import datetime
import uuid

import pytest

from app.modules.ai.qa_schemas import QAEvidence
from app.services.evidence_gate import select_evidence
from app.services.query_analysis import analyze_question

AS_OF = datetime.datetime(2026, 12, 9, 9, 0, tzinfo=datetime.timezone.utc)


def analysis(question, **changes):
    return analyze_question(
        question, original_text=question, language="en", asked_at=AS_OF, **changes
    )


def evidence(
    text,
    *,
    title="Official record",
    eid=None,
    kind="official_source",
    authority=None,
    source_type="official",
    superseded=False,
    published_at="2026-11-30T00:00:00Z",
):
    return QAEvidence(
        evidence_id=eid or uuid.uuid4(),
        kind=kind,
        review_status="approved_source" if kind == "official_source" else (
            "published" if kind == "published_report" else "unreviewed"
        ),
        publisher="INEC",
        url=f"https://inecnigeria.org/{uuid.uuid4()}",
        excerpt=text,
        title=title,
        language="en",
        published_at=datetime.datetime.fromisoformat(published_at.replace("Z", "+00:00")),
        retrieved_at=datetime.datetime.fromisoformat(published_at.replace("Z", "+00:00")),
        superseded=superseded,
        report_label="SUPPORTED" if kind == "published_report" else None,
        source_type=source_type,
        source_name="Independent National Electoral Commission",
        source_authority=authority,
        content_hash=str(uuid.uuid4()),
    )


def test_independence_group_is_not_counted_twice():
    value = analysis("What time do polling units open on election day?")
    first = evidence(
        "Polling units open at 8:30 AM on election day.",
        title="Polling hours",
        authority="reviewed_secondary",
        source_type="media",
    ).model_copy(update={"publisher": "Outlet A", "independence_group": "group-a"})
    second = evidence(
        "Polling units open at 8:30 AM on election day.",
        title="Polling hours",
        authority="reviewed_secondary",
        source_type="media",
    ).model_copy(update={"publisher": "Outlet B", "independence_group": "group-a"})

    selection = select_evidence([first, second], value, simple_max_selected=3)

    assert selection.sufficient
    assert len(selection.selected) == 1
    assert selection.to_dict()["independent_groups"] == ["group-a"]


def test_analysis_does_not_invent_entities_or_years():
    value = analysis("Can I vote without a Permanent Voter Card?")
    assert value.years == ()
    assert value.states == ()
    assert value.election_types == ()
    assert value.requested_facts and "procedure" in value.requested_facts


def test_boundary_year_is_not_required_evidence_year():
    value = analysis("When was the last presidential election in Nigeria before 2027?")
    assert 2027 in value.boundary_years
    assert value.upper_bound_year == 2027
    assert value.target_years == ()


def test_rescheduled_question_requires_history_and_two_requirements():
    value = analysis("What is the current Osun date, and was it rescheduled?")
    assert value.requires_history
    assert [requirement.id for requirement in value.requirements] == [
        "current", "historical"
    ]


def test_gate_rejects_logistics_document_for_result_question():
    value = analysis("Who won the 2027 presidential election?")
    logistics = evidence(
        "INEC held a logistics meeting for polling units in 2027. No result was announced.",
        title="2027 logistics notice",
    )
    selection = select_evidence([logistics], value)
    assert not selection.sufficient
    assert selection.selected == ()
    assert "requested_fact_missing" in selection.decisions[0].reasons


def test_gate_rejects_wrong_state_even_when_fact_is_present():
    value = analysis("How many votes did the APC candidate get in Ekiti 2026?")
    osun = evidence(
        "The APC candidate polled 99,445 votes in the Osun 2026 governorship election.",
        title="Osun 2026 result",
    )
    selection = select_evidence([osun], value)
    assert not selection.sufficient
    assert "jurisdiction_mismatch" in selection.decisions[0].reasons


def test_gate_prefers_primary_official_for_procedure_question():
    value = analysis("What time do polling units open on election day?")
    official = evidence(
        "Polling units open at 8:30 AM on election day.",
        title="Polling hours",
        authority="primary_official",
    )
    fact_check = evidence(
        "A viral claim about polling hours is fake; polls open at 8:30 AM.",
        title="Fact check: polling hours",
        kind="published_report",
        authority="reviewed_fact_check",
        source_type="reviewed_report",
    )
    selection = select_evidence([fact_check, official], value)
    assert selection.sufficient
    assert [item.evidence_id for item in selection.selected] == [official.evidence_id]


def test_superseded_official_is_rejected_for_current_but_allowed_for_historical():
    current = analysis("What are the polling hours on election day?")
    old = evidence(
        "Polling stations open from 8:00am to 2:00pm on election day.",
        title="Polling hours on election day",
        published_at="2023-02-01T00:00:00Z",
        superseded=True,
    )
    current_selection = select_evidence([old], current)
    assert not current_selection.sufficient
    assert "superseded_evidence" in current_selection.decisions[0].reasons

    historical = analysis("What were the polling hours in the 2023 election?")
    historical_selection = select_evidence([old], historical)
    assert historical_selection.sufficient


def test_unreviewed_and_synthetic_sources_are_never_eligible():
    value = analysis("Did INEC cancel the 2027 election?")
    unreviewed = evidence(
        "Claim under review; content withheld.", kind="unreviewed_assessment",
        source_type="unreviewed", authority="unreviewed",
    )
    synthetic = evidence(
        "Synthetic fixture: INEC cancelled the election.", source_type="other",
        authority="synthetic",
    )
    selection = select_evidence([unreviewed, synthetic], value)
    assert not selection.sufficient
    assert selection.selected == ()
    reasons = {reason for decision in selection.decisions for reason in decision.reasons}
    assert "unreviewed_source" in reasons
    assert "synthetic_source" in reasons


def test_correction_gate_selects_old_and_current_complementary_passages():
    value = analysis(
        "What is the current 2027 presidential election date, and was it changed?"
    )
    current = evidence(
        "Presidential and National Assembly elections will now be held on "
        "16 January 2027.",
        title="Revised timetable",
        authority="official_correction",
        published_at="2026-02-27T00:00:00Z",
    )
    historical = evidence(
        "INEC earlier scheduled the presidential election for 20 February 2027.",
        title="Original timetable report",
        authority="reviewed_secondary",
        source_type="media",
        published_at="2026-02-13T00:00:00Z",
    )
    selection = select_evidence([current, historical], value)
    assert selection.sufficient
    assert selection.coverage == "complete"
    assert {item.evidence_id for item in selection.selected} == {
        current.evidence_id, historical.evidence_id
    }


def test_similar_state_name_is_not_a_jurisdiction_match():
    value = analysis("When is the Niger State governorship election in 2027?")
    national = evidence(
        "Nigeria will hold a presidential election in 2027.",
        title="Nigeria 2027 election",
    )
    selection = select_evidence([national], value)
    assert not selection.sufficient
    assert "jurisdiction_mismatch" in selection.decisions[0].reasons


def test_false_cancel_premise_requires_veracity_evidence():
    value = analysis("Did INEC cancel the 2027 presidential election?")
    schedule = evidence(
        "The 2027 presidential election is scheduled for 16 January 2027.",
        title="Election calendar",
    )
    selection = select_evidence([schedule], value)
    assert not selection.sufficient
    assert "requested_fact_missing" in selection.decisions[0].reasons


def test_conflicting_official_records_are_not_accepted():
    value = analysis("Did INEC cancel the 2027 presidential election?")
    cancelled = evidence(
        "The 2027 presidential election has been cancelled by the commission.",
        title="INEC notice A",
    )
    denial = evidence(
        "INEC has not cancelled the 2027 presidential election; it is scheduled "
        "for 16 January 2027.",
        title="INEC notice B",
    )
    selection = select_evidence([cancelled, denial], value)
    assert not selection.sufficient
    assert selection.selected == ()


def test_same_state_different_election_type_is_rejected():
    value = analysis("When is the Ekiti governorship election in 2026?")
    senatorial = evidence(
        "The Ekiti senatorial election was held on 20 June 2026.",
        title="Ekiti senatorial election",
    )
    selection = select_evidence([senatorial], value)
    assert not selection.sufficient
    assert "entity_mismatch" in selection.decisions[0].reasons


def test_different_election_year_is_rejected():
    value = analysis("Who won the Anambra governorship election in 2025?")
    future = evidence(
        "The Anambra governorship election in 2029 was won with 1,000 votes.",
        title="Anambra 2029 result",
    )
    selection = select_evidence([future], value)
    assert not selection.sufficient
    assert "temporal_mismatch" in selection.decisions[0].reasons


def test_missing_metadata_does_not_crash_the_gate():
    value = analysis("When is the 2027 presidential election?")
    bare = QAEvidence(
        evidence_id=uuid.uuid4(),
        kind="official_source",
        review_status="approved_source",
        publisher="INEC",
        url="https://inecnigeria.org/bare",
        excerpt="The 2027 presidential election will hold on 16 January 2027.",
        language="en",
        retrieved_at=AS_OF,
    )
    selection = select_evidence([bare], value)
    assert len(selection.decisions) == 1
    assert isinstance(selection.sufficient, bool)


def test_conflicting_current_reports_trigger_contradictory_evidence():
    value = analysis("Did INEC cancel the 2027 presidential election?")
    claim = "INEC has cancelled the 2027 presidential election."
    supported = evidence(
        "One reviewed report says the election has been cancelled.",
        title=claim,
        kind="published_report",
        authority="reviewed_fact_check",
        source_type="reviewed_report",
    )
    contradicted = supported.model_copy(update={
        "evidence_id": uuid.uuid4(),
        "report_label": "CONTRADICTED",
        "excerpt": "Another reviewed report says INEC has not cancelled the election.",
    })
    selection = select_evidence([supported, contradicted], value)
    assert not selection.sufficient
    assert selection.selected == ()
    assert "contradictory_evidence" in selection.reasons


def test_superseded_report_version_is_not_a_contradiction():
    value = analysis("Did INEC cancel the 2027 presidential election?")
    claim = "INEC has cancelled the 2027 presidential election."
    older = evidence(
        "An earlier reviewed report said the election had been cancelled.",
        title=claim,
        kind="published_report",
        authority="reviewed_fact_check",
        source_type="reviewed_report",
        superseded=True,
    )
    current = older.model_copy(update={
        "evidence_id": uuid.uuid4(),
        "report_label": "CONTRADICTED",
        "superseded": False,
        "excerpt": "A reviewed report says INEC has not cancelled the election.",
    })
    selection = select_evidence([older, current], value)
    assert "contradictory_evidence" not in selection.reasons


def test_conflicting_official_counts_without_annotations_abstain():
    query = analysis("How many ballots were counted in the Kano election?")
    first = evidence("The Kano election recorded 4,100 ballots.", title="Kano election ballot total")
    second = first.model_copy(update={"evidence_id":uuid.uuid4(),
        "excerpt":"The Kano election recorded 4,200 ballots."})
    result=select_evidence([first,second],query)
    assert not result.sufficient and "contradictory_evidence" in result.reasons
    equal=second.model_copy(update={"excerpt":"The Kano election recorded 4100 ballots."})
    assert "contradictory_evidence" not in select_evidence([first,equal],query).reasons


def test_reference_to_prior_year_cannot_make_obsolete_rules_current():
    item=evidence("Polling opens at 8:00 AM under 2023 election guidance.", title="Polling hours 2023",superseded=True)
    for question in ("Are the 2023 polling hours still applicable?", "What are the current polling hours from the commission?"):
        selection=select_evidence([item],analysis(question))
        assert not selection.sufficient and "superseded_evidence" in selection.decisions[0].reasons


CALENDAR = ("Presidential / National Assembly Election Nationwide (36 States & FCT) General Election "
            "January 16, 2027 Upcoming. Governorship / State House Of Assembly Election February 6, 2027.")


def _scoped(text, election_type, title="Full Election Calendar"):
    return evidence(text, title=title).model_copy(update={"election_type": election_type})


def test_general_scope_covers_component_elections():
    value = analysis("When is the 2027 presidential election?")
    decision = select_evidence([_scoped(CALENDAR, "general")], value).decisions[0]
    assert "entity_mismatch" not in decision.reasons


def test_general_scope_does_not_cover_bye_or_local_elections():
    for question in ("When is the Kano bye-election?", "When is the Lagos local government election?"):
        decision = select_evidence([_scoped(CALENDAR, "general")], analysis(question)).decisions[0]
        assert "entity_mismatch" in decision.reasons


def test_specific_scope_still_rejects_other_specific_type():
    value = analysis("When is the 2027 presidential election?")
    decision = select_evidence([_scoped(CALENDAR, "governorship")], value).decisions[0]
    assert "entity_mismatch" in decision.reasons


# Credential binding: minimal pairs. Each row changes one variable of the same
# rule and question. Names are invented; acronyms appear only where the evidence
# itself defines them.
CREDENTIAL_QUESTION = "Can I vote without a Resident Poll Card?"
MUST = "Voters must present their Resident Poll Card to vote."
ONLY = "Only voters who present their Resident Poll Card are permitted to vote."


def _credential_outcome(text, question=CREDENTIAL_QUESTION, title="Voting requirements", **kw):
    return select_evidence([evidence(text, title=title, **kw)], analysis(question))


@pytest.mark.parametrize("text", [
    MUST,
    ONLY,
    "All voters must present their Resident Poll Card for accreditation.",
    "Only voters who physically present their valid Resident Poll Card and are verified are permitted to vote.",
])
def test_credential_requirement_supports_the_same_named_credential(text):
    assert _credential_outcome(text).sufficient


@pytest.mark.parametrize("text, title", [
    ("Voters must present their Staff Card to vote.", "Voting requirements"),          # other credential
    ("Only voters who present their Staff Card are permitted to vote.", "Voting requirements"),
    ("Voters must present their temporary Resident Poll Card to vote.", "Voting requirements"),
    ("Voters must present their Staff Card or Resident Poll Card to vote.", "Voting requirements"),
    ("Voters need not present their Resident Poll Card to vote.", "Voting requirements"),  # negated
    ("Voters must not present their Resident Poll Card to vote.", "Voting requirements"),
    ("Voters may present their Resident Poll Card to vote.", "Voting requirements"),     # permissive
    ("If voters must present their Resident Poll Card to vote, queues grow.", "Voting requirements"),
    ("Draft: voters must present their Resident Poll Card to vote.", "Voting requirements"),
    (MUST, "Draft rules for next year"),                                               # draft title
    (MUST + " This requirement has expired.", "Voting requirements"),
    ("In this fictional election. " + MUST, "Voting requirements"),
    ("For the student council only. " + MUST, "Voting requirements"),
    ("Draft for consultation. " + ONLY, "Voting requirements"),
    ("For the student council only. " + ONLY, "Voting requirements"),
    ("In this fictional election. " + ONLY, "Voting requirements"),
    (ONLY + " This requirement has expired.", "Voting requirements"),
    (ONLY, "Draft rules for next year"),
    ("Polling staff must present their Resident Poll Card to vote.", "Voting requirements"),  # subject
    ("Voters must present their Resident Poll Card to collect a replacement.", "Voting requirements"),  # action
    ("From 2031, voters must present their Resident Poll Card to vote.", "Voting requirements"),  # not yet valid
    ("Until 2019, voters must present their Resident Poll Card to vote.", "Voting requirements"),  # lapsed
    ("With effect from next year, voters must present their Resident Poll Card to vote.", "Voting requirements"),
])
def test_credential_requirement_rejects_changed_variable(text, title):
    assert not _credential_outcome(text, title=title).sufficient


def test_one_credential_never_satisfies_a_question_about_another():
    result = _credential_outcome("Voters must present their Staff Card to vote.")
    assert "wrong_fact_value" in result.decisions[0].reasons
    reverse = _credential_outcome(MUST, question="Can I vote without a Staff Card?")
    assert not reverse.sufficient and "wrong_fact_value" in reverse.decisions[0].reasons


def test_acronym_binds_only_when_the_evidence_defines_it():
    defined = "Voters must present their Resident Poll Card (RPC) to vote."
    assert _credential_outcome(defined, question="Can I vote without my RPC?").sufficient
    assert _credential_outcome(defined, question="Can I vote without a Resident Poll Card (RPC)?").sufficient
    assert not _credential_outcome(MUST, question="Can I vote without my RPC?").sufficient
    # An alias the evidence defines for a different card does not transfer.
    other = "Voters must present their Staff Card to vote. Resident Poll Card (RPC) collection continues."
    assert not _credential_outcome(other, question="Can I vote without my RPC?").sufficient
    # Initials that do not spell the alias define nothing.
    assert not _credential_outcome(MUST, question="Can I vote without a Staff Card (RPC)?").sufficient


def test_credential_question_with_alternatives_or_unknown_card_abstains():
    for named in ("Staff Card or Resident Poll Card", "temporary Resident Poll Card", "RPC"):
        assert not _credential_outcome(MUST, question=f"Can I vote without my {named}?").sufficient


def test_bring_question_binds_the_named_credential():
    assert _credential_outcome(MUST, question="Do I have to bring my Resident Poll Card to vote?").sufficient
    assert not _credential_outcome(MUST, question="Do I have to bring my Staff Card to vote?").sufficient


def test_named_credential_cannot_admit_unreviewed_or_stale_rules():
    for kw in ({"superseded": True}, {"kind": "unreviewed_assessment"}):
        assert not _credential_outcome(MUST, **kw).sufficient


def test_q05_style_rule_with_stated_alias_supports_the_named_card():
    text = ("No Card, No Voting. Only voters who physically present their valid Permanent Voter "
            "Card (PVC) and are verified by BVAS are permitted to vote.")
    for question in ("Can I vote without a Permanent Voter Card (PVC)?",
                     "Can I vote without a Permanent Voter Card?", "Can I vote without my PVC?"):
        assert _credential_outcome(text, question=question).sufficient
    assert not _credential_outcome(text.replace("(PVC) ", ""), question="Can I vote without my PVC?").sufficient
    assert not _credential_outcome(text, question="Can I vote without a Staff Card?").sufficient


@pytest.mark.parametrize("question", [
    "How can I contact INEC?", "How do I reach INEC?", "How can citizens email INEC?",
])
def test_contact_question_selects_the_page_with_contact_details(question):
    contact = evidence("INEC Citizens Contact Centre. Call Hotlines +234 800 000 0000. Email info@inec.example.",
                       title="Contact Us")
    other = evidence("Contact Us. INEC voter registration and polling unit links.", title="INEC home")
    selection = select_evidence([contact, other], analysis(question), simple_max_selected=3)
    assert [item.evidence_id for item in selection.selected] == [contact.evidence_id]


def test_contact_wording_keeps_a_real_procedure_question():
    assert {"procedure", "contact"} <= analysis("How can I contact INEC to register to vote?").core_facts
    assert "contact" not in analysis("How can I register to vote?").core_facts
