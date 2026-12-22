from datetime import datetime, timezone

from app.services.review_ranking import (
    COVERAGE_MAX, QUESTIONS, RankInput, answered_questions, rank_pending,
)

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
QUESTION = {q.text: i for i, q in enumerate(QUESTIONS)}


def page(id, text, source_type="official", **kw):
    return RankInput(id=id, text=text, source_type=source_type, **kw)


def asks(text):
    return {QUESTIONS[i].text for i in answered_questions(text)}


def test_a_question_needs_every_group_inside_one_passage():
    assert "Who can vote?" in asks("Any Nigerian citizen who is 18 years of age or older can vote.")
    assert "Who can vote?" not in asks("You must be 18 years of age.")
    far = "Any citizen who is 18 years of age or older. " + "Filler words here. " * 80 + "You can vote."
    assert "Who can vote?" not in asks(far)


def test_contact_inec_needs_inec_named_beside_the_details():
    assert "How do I contact INEC?" in asks(
        "INEC Citizens Contact Centre (ICCC). Call 0700-2255-4632 or e-mail support@inecnigeria.org.")
    assert "How do I contact INEC?" in asks(
        "Contact the Independent National Electoral Commission on +234 9 461 9000.")
    # Live case: the Lagos commission's FAQ lists its own numbers.
    assert "How do I contact INEC?" not in asks(
        "Contact Us: Lagos State Independent Electoral Commission, Yaba. Phone: +234 802 000 0000. "
        "E-mail: info@lasiec.gov.ng")


def test_questions_in_the_text_answer_nothing():
    faq = ("Can I vote with an expired or temporary voter card? + What is the penalty for vote buying "
           "or selling? + Who is eligible to register and vote in Nigerian elections? − Registration & PVC "
           "Any Nigerian citizen who is 18 years of age or older and has completed voter registration.")
    assert asks(faq) == {"Who can vote?"}


def test_site_menus_and_footers_shared_by_three_pages_are_ignored():
    footer = "Voter Services Portal Register to vote, transfer your polling unit, or check your polling unit online."
    approved = [page(f"p{i}", f"Notice number {i} about staff training. {footer}", source_id="inec", url=f"u{i}")
                for i in range(3)]
    (r,) = rank_pending([page("new", f"List of observers. {footer}", source_id="inec", url="new")],
                        approved, now=NOW)
    assert r.covers == []
    # The same text on another source's page is that page's content.
    (other,) = rank_pending([page("x", f"List of observers. {footer}", source_id="other", url="x")],
                            approved, now=NOW)
    assert {"question": "How do I find my polling unit?", "new": True} in other.covers


def test_live_cases_from_the_inec_pages():
    assert "What is an election?" in asks(
        "It is your civic responsibility as a citizen of Nigeria to be involved in electing our leaders. "
        "This is what election is all about.")
    assert "Who conducts local government elections?" in asks(
        "State Independent Electoral Commissions (SIECs) conduct local government elections in the 36 States.")
    assert "Who conducts local government elections?" not in asks(
        "NECON organized nationwide local government council elections under military rule in 1996.")
    states = " ".join(f"Final List - {s} Download" for s in ("Abia", "Kano", "Lagos", "Oyo", "Rivers", "Akwa-Ibom"))
    assert "Which states hold a governorship election?" in asks(
        "UPDATED FINAL LIST OF CANDIDATES FOR 2027 GOVERNORSHIP ELECTION " + states)
    assert "Which states hold a governorship election?" not in asks("Governorship election in Lagos and Kano.")
    assert "What time do polling units open?" in asks("Polling units open nationwide at 8:30 AM.")


def test_new_answers_outrank_ones_already_in_use_and_rank_follows_score():
    approved = [page("old", "Any Nigerian citizen who is 18 years of age or older can vote in 2027.")]
    pending = [
        page("same-question", "Every citizen 18 years or older is eligible to register and vote in 2027."),
        page("new-question", "BVAS is the Bimodal Voter Accreditation System used in 2027."),
    ]
    ranked = {r.id: r for r in rank_pending(pending, approved, now=NOW)}
    assert ranked["new-question"].covers == [{"question": "What is BVAS?", "new": True}]
    assert ranked["same-question"].covers == [{"question": "Who can vote?", "new": False}]
    assert ranked["new-question"].score > ranked["same-question"].score
    assert [ranked["new-question"].rank, ranked["same-question"].rank] == [1, 2]


def test_quality_checks_and_warnings():
    old = page("old", "Presidential election - 25th February, 2023. Polling units open at 8:30am.",
               may_list_people=True)
    news = page("news", "The presidential election is on 16 January 2027.", source_type="media")
    countdown = page("cd", "Election in 11 Months 29 Days 23 Hours 59 Mins. Presidential election on 16 January 2027.")
    ranked = {r.id: r for r in rank_pending([old, news, countdown], [], now=NOW)}
    assert any("Only mentions past years (newest 2023)" in f for f in ranked["old"].flags)
    assert any("list of people" in f for f in ranked["old"].flags)
    assert ranked["old"].checks[2]["points"] == 0
    assert ranked["news"].checks[0] == {"label": "News publisher", "points": 8, "max": 20}
    assert ranked["cd"].flags == ["Has a live countdown. Its numbers are ignored when answering."]
    for r in ranked.values():
        assert r.score == r.coverage_points + r.quality_points <= 100


def test_duplicates_and_new_versions_are_flagged():
    text = "Any Nigerian citizen who is 18 years of age or older can vote in 2027."
    approved = [page("a", text, series_key="faq", version_number=1)]
    pending = [page("dup", text), page("v2", text + " Updated.", series_key="faq", version_number=2)]
    ranked = {r.id: r for r in rank_pending(pending, approved, now=NOW)}
    assert "Same text as a page already in use." in ranked["dup"].flags
    assert ranked["dup"].covers == [{"question": "Who can vote?", "new": False}]
    assert "Newer version of a page already in use (v1 → v2)." in ranked["v2"].flags


def test_coverage_is_capped_and_ties_keep_the_oldest_first():
    many = ("Any citizen 18 years or older can vote. BVAS is the Bimodal Voter Accreditation System. "
            "Results are collated and declared at the collation centre. Your vote is secret inside the cubicle. "
            "Vote buying is an offence with a fine.")
    ranked = rank_pending([page("x", many)], [], now=NOW)
    assert ranked[0].coverage_points == COVERAGE_MAX
    known = rank_pending([page("y", many)], [page("z", many + " More.")], now=NOW)
    assert known[0].coverage_points == 15  # already-answered questions add 15 at most
    early, late = datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2026, 6, 1, tzinfo=timezone.utc)
    tie = rank_pending([page("late", "Menu", created_at=late), page("early", "Menu", created_at=early)], [], now=NOW)
    assert [r.id for r in tie] == ["early", "late"]


def test_empty_text_scores_without_error():
    (r,) = rank_pending([page("e", None, source_type=None)], [], now=NOW)
    assert r.covers == [] and r.checks[0]["label"] == "Unknown publisher type"
