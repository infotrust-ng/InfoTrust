"""Phone numbers, e-mail addresses and exceptions stay as the source prints them."""

import pytest

from app.modules.ai.contact_details import garbled_number, number_list, phone_numbers, unknown_email, with_exception
from app.modules.ai.plain_english import is_plain_english

CONTACT = (
    "Call Hotlines Toll-Free & Direct Lines Dial 4632 0700-CALL-INEC +234 908 444 4333 +234 905 085 8629 Email Support "
    "Written Inquiries & Reports iccc@inec.gov.ng Headquarters Plot 436 Zambezi Crescent, Maitama District, Abuja")
# INEC's notice of December 2026, word for word. INEC later extended the last day to 7 January 2027.
COLLECTION = (
    "PVC collection will take place in all Wards from Monday, 7th to Sunday, 13th December, 2026, between 9.00am and "
    "3.00pm daily. After this period, PVC collection will return to the Commission's LGA offices from Monday, 14th to "
    "Thursday, 31st December, 2026, excluding public holidays. Return to Home")
LIST = "You can call 4632, 0700-CALL-INEC, +234 908 444 4333 or +234 905 085 8629."


def test_each_number_is_read_whole():
    assert phone_numbers(CONTACT) == ["4632", "0700-CALL-INEC", "+234 908 444 4333", "+234 905 085 8629"]
    assert number_list(CONTACT) == LIST and not garbled_number(LIST, CONTACT)
    assert phone_numbers(COLLECTION) == [] and number_list(COLLECTION) is None


@pytest.mark.parametrize("text,garbled", [
    ("You can also dial 4632 0700 (CALL-INEC).", True),  # live, 19 December 2026
    ("Call +234 908 085 8629.", True),  # halves of two numbers
    ("Dial 0700.", True), ("Call +234 908 444.", True), ("Call 46320700.", True),
    ("Call 4632 or 0700-CALL-INEC.", False), ("Call +2349084444333.", False),
    ("The office is at Plot 436 Zambezi Crescent.", False), ("INEC answers calls on weekdays.", False),
])
def test_numbers_that_cannot_be_dialled_are_caught(text, garbled):
    assert garbled_number(text, CONTACT) is garbled


def test_an_email_address_must_be_the_sources_own():
    assert not unknown_email("Write to iccc@inec.gov.ng.", CONTACT)
    assert unknown_email("Write to icc@inec.gov.ng.", CONTACT) and unknown_email("Write to iccc@inec.gov.", CONTACT)


@pytest.mark.parametrize("text,expected", [
    ("Collect it at LGA offices from Monday, 14th to Thursday, 31st December, 2026.",
     "Collect it at LGA offices from Monday, 14th to Thursday, 31st December, 2026, excluding public holidays."),
    ("It ends on 31 December, 2026, excluding public holidays.", None),
    ("Collection in wards runs from 7 to 13 December 2026.", None),  # the exception is not about these dates
    ("Collect your card at an LGA office.", None),
])
def test_an_exception_is_restored_only_to_its_own_dates(text, expected):
    assert with_exception(text, COLLECTION) == (expected or text)


@pytest.mark.parametrize("text,plain", [
    ("How do I vote?", True), ("What is the INEC phone number?", True), ("Can I vote without a PVC?", True),
    ("How I go take vote?", False), ("Wetin be BVAS?", False), ("When person go collect PVC for my area?", False),
    ("Ina zan karbi PVC na?", False), ("Níbo ni mo ti lè gba PVC mi?", False), ("Kedu ka m ga-esi tuo vootu?", False),
    ("vote", False), ("INEC 2027", False),
])
def test_only_plain_english_skips_language_detection(text, plain):
    assert is_plain_english(text) is plain
