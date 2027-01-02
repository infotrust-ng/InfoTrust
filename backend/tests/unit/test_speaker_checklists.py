"""What native speakers are asked to correct, record and try is what InfoTrust really says."""

import re
import sys
from html import unescape
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from speaker_checklists import TRY, checklist, consent, pages  # noqa: E402

from app.modules.ai.prepared_texts import PREPARED, spoken_texts  # noqa: E402


@pytest.mark.parametrize("language", ["pcm", "ha", "yo", "ig"])
def test_each_list_has_5_answers_16_sentences_and_5_questions_to_record_and_try(language):
    page = checklist(language)
    correct, record, ask, attempt = (part.split("</ul>")[0] for part in page.split('<ul class="items')[1:])
    said = lambda part: [unescape(text) for text in re.findall(r'<p class="say"[^>]*>(.*?)</p>', part)]  # noqa: E731
    assert said(correct) == [prepared.say[language] for prepared in PREPARED.values()]
    assert said(record) == list(spoken_texts(language).values()) and len(said(record)) == 16
    assert said(ask) == [prepared.ask[language][0] for prepared in PREPARED.values()] and '<b class="n">21</b>' in ask
    assert attempt.count("The right answer") == 5


def test_the_facts_to_check_against_are_the_approved_ones():
    english = [prepared.say["en"] for prepared in PREPARED.values()]
    for (_, answer), said in zip(TRY, english):
        for part in re.findall(r"\d+ \w+ 2027|\d:\d\d|PVC|face", answer):
            assert part in said


def test_they_are_in_plain_words():
    for page in pages().values():
        shown = unescape(re.sub(r"<style>.*?</style>|<[^>]+>", " ", page, flags=re.DOTALL))
        assert not re.search(r"\.py|\.md|\.wav|`|backend|GitHub|[a-z]/[a-z]|\w+\.(?:pcm|ha|yo|ig)\b", shown)


def test_the_consent_form_keeps_every_promise():
    form = consent()
    assert all(words in form for words in ("18 or older", "<b>in public</b>", "<b>not</b> clone or imitate", "change my mind", "keeps this signed form"))
    # Sound goes to a speech company only after a yes to that company, and never the recordings of the answers.
    assert "Only if I say yes below" in form and "other recordings are not sent to any speech company" in form
    assert all(f"sent to {name}" in form for name in ("ElevenLabs", "Spitch")) and form.count("<tr>") == 10
