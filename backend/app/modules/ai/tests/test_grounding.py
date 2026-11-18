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
