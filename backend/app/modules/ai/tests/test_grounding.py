"""Shared grounding rules: QA and voice must enforce exactly the same literal checks."""

import pytest

from app.modules.ai import grounding, qa_validation, voice_policy
from app.modules.ai.grounding import has_token, protected_spans, statement_issues

EXCERPT = "INEC says polling units in Kano open at 8:30 on 14 March. See https://inec.gov.ng/a"
URLS = {"https://inec.gov.ng/a"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Polling units in Kano open at 8:30.", []),
        ("Polling units in Kano open at 9:30.", ["UNGROUNDED_NUMBER"]),
        ("Polling units in Lagos open at 8:30.", ["UNGROUNDED_NAME"]),
        ("Read https://evil.example/x for details.", ["FABRICATED_SOURCE_REFERENCE"]),
        ("Read https://inec.gov.ng/a for details.", []),
        ("<b>Polling</b> opens at 8:30.", ["UNSAFE_TEXT"]),
        ("Polling\x00 opens at 8:30.", ["UNSAFE_TEXT"]),
        ("Polling units in Lagos open at 4.", ["UNGROUNDED_NUMBER", "UNGROUNDED_NAME"]),
    ],
)
def test_statement_issues(text, expected):
    assert statement_issues(text, EXCERPT, URLS) == expected


def test_whole_token_matching():
    assert has_token(EXCERPT, "14") and not has_token(EXCERPT, "4")
    assert has_token(EXCERPT, "Kano") and not has_token("Kanoa", "Kano")


def test_protected_spans_keep_numbers_and_names():
    assert protected_spans("Polling units in Kano open at 8:30 on 14 March.") == [
        "8:30", "14", "Kano", "March",
    ]


def test_qa_and_voice_use_the_same_rules():
    assert qa_validation.statement_issues is grounding.statement_issues
    assert voice_policy.statement_issues is grounding.statement_issues
    for name in ("NUMBER", "URL", "PROPER", "UNSAFE_TEXT", "has_token", "protected_spans"):
        assert getattr(qa_validation, name) is getattr(grounding, name)


def test_days_and_times_match_however_they_are_written():
    from app.modules.ai.grounding import statement_issues

    notice = ("PVC collection will take place from Monday, 7th to Sunday, 13th December, 2026, between 9.00am and "
              "3.00pm daily, then from Monday, 14th to Thursday, 31st December, 2026.")
    for text in ("Collection runs from Monday, 14th to Thursday, 31st December, 2026.",
                 "Collection runs from 14 December to 31 December 2026.",
                 "It is open between 9:00 AM and 3:00 PM daily.", "It is open between 9.00am and 3.00pm daily.", "It closes at 3 p.m. daily."):
        assert statement_issues(text, notice, []) == [], text
    for text in ("Collection runs from 15 December 2026.", "Collection ends on the 30th.", "It opens at 8:00 AM.",
                 "It closes at 3:30 PM.", "It opens at 9:00 PM.", "It closes at 3:00 AM."):
        assert statement_issues(text, notice, []) == ["UNGROUNDED_NUMBER"], text


def test_round_numbers_match_however_they_are_written():
    from app.modules.ai.grounding import statement_issues

    page = "100M+ Registered Voters 177K+ Polling Units 22 Political Parties"
    for text in ("There are 177K+ polling units.", "There are over 177,000 polling units.", "INEC has 100M+ voters.",
                 "There are more than 100,000,000 registered voters."):
        assert "UNGROUNDED_NUMBER" not in statement_issues(text, page, []), text
    for text in ("There are 177 polling units.", "There are 177M polling units.", "There are 178K polling units.",
                 "There are 100K voters.", "There are 22K parties."):
        assert "UNGROUNDED_NUMBER" in statement_issues(text, page, []), text
