"""Prints Docs/RECORDING_GUIDE.md: python scripts/recording_guide.py > ../Docs/RECORDING_GUIDE.md

The sentences come from app/modules/ai/prepared_texts.py, so the guide can never ask for other words than
InfoTrust uses. A test compares the two.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.modules.ai.prepared_texts import LANGUAGES, PREPARED, in_english, spoken_texts  # noqa: E402

START = """# Recording guide

InfoTrust can answer five common election questions in the voice of a real person. This guide has one page for each
language: Pidgin, Hausa, Yoruba and Igbo. Print or send only the page that the speaker needs. English has no page,
because InfoTrust already speaks it with a computer voice.

## For the team, before anybody records

1. **The words must be approved first.** Right now a native speaker has checked none of them. A recording of words that
   change later cannot be used, and has to be made again. See `VOICE_PREPARED_ANSWERS.md`.
2. **The form must be signed first.** Give every speaker a number. Files and lists use the number, never the name.
3. **Keep recordings and signed forms out of GitHub, chat groups and shared folders.** Agree on one private way to send them.
4. **Listen to every recording with a second native speaker**, with the words in front of you. Every word, date and time must be right.
5. Put the files in InfoTrust's private storage. The tool refuses words that are not approved, a missing form, and files that
   are silent, distorted, too short or too long:

   ```
   cd backend
   python scripts/voice_recordings.py add FOLDER --speaker 7 --consent FORM.pdf --signed 2027-01-02
   python scripts/voice_recordings.py list
   ```

6. A recording stops being used by itself when its words change, when INEC's page changes, or when its day has passed.
   If a speaker changes their mind, run `python scripts/voice_recordings.py remove --speaker 7` the same day.

**The five questions** (`ask-president` and so on) are different. InfoTrust never plays them. They only test whether ElevenLabs, the
company that turns speech into text for InfoTrust, understands that language.

- Keep them in a folder of their own, and add the speaker's number to each name: `ask-president.ha.7.m4a`.
- First sign in to ElevenLabs and switch off the use of your data for training: "Terms and Privacy", then "Data use". The form
  promises that nobody trains a computer voice with these recordings.
- Send only the recordings of speakers who said yes to that company on the form. The tool needs their numbers:

  ```
  python scripts/voice_hearing.py --recordings FOLDER --agreed 7 8 9          # counts the cost, sends nothing
  ```

A recording does not switch a language on. That needs three real speakers who have tried all five questions, with no wrong
answer (see `PHONE_TEST.md`).

The consent form is a plain starting point, not legal advice. Before you use it, please let somebody who knows Nigerian data
protection law read it.

This file is printed by `python scripts/recording_guide.py`. Do not change it by hand.
"""

TIPS = """**How to record with your phone** (about 20 minutes)

1. Read all the sentences aloud once. If one sounds wrong to you, **stop and tell us**. Do not record it and do not change it yourself.
2. Sit in a small, quiet room. Turn off the fan, the generator, the TV and the radio. Put the phone on "Do not disturb".
3. Use the recorder app of your phone ("Voice Memos" on an iPhone, "Recorder" on most others). Do not use a voice note in a chat app: it sounds worse.
4. Hold the phone one hand away from your mouth, a little to the side. Do not cover the microphone.
5. Make **one recording for each sentence**. Wait one second, speak, wait one second, stop.
6. Speak as you would to an older neighbour: friendly, clear and not fast. Say every date and time exactly. Do not add a greeting or your name.
7. Listen to it. If you hear noise or a mistake, record it again. Use no filters, effects or music.
8. Give each file the name in the table. The phone adds the ending itself, such as `.m4a`. If you cannot rename files, send them in the order of the table.
"""

FORM = """**Consent form** (a person fills this in and signs it before recording)

InfoTrust gives sourced information about Nigerian elections. It is not INEC and not a political party.

- I am 18 or older, and the voice on the recordings is mine.
- InfoTrust may play my recordings **in public**: in its app and website, in its AI4Elections submission, and in its demo video.
- InfoTrust may cut silence and change the file format. It will not change my words.
- InfoTrust will **not** clone or imitate my voice, will not use it to train a computer voice, and will not let others do so.
- **Test of the five questions.** Only if I say yes below, InfoTrust may send my recordings of the five questions to a speech company,
  which turns them into text. This shows whether InfoTrust understands my language. That company may keep them under its own terms.
  My other recordings are not sent to any speech company.
- My recordings and this form are kept in private storage. My name is not published unless I ask for it in writing.
- I may change my mind at any time, without giving a reason. InfoTrust then stops using my recordings and deletes them. It cannot
  take back copies that other people have already made, or a video that has already been handed in.
- If I change my mind, InfoTrust still keeps this signed form, in private, as proof of what was agreed.
- I was not told whom to vote for, and I may say no without any disadvantage.
- Payment, if any, was agreed as: ______________________________

| | |
|---|---|
| Speaker number (from the team) | |
| Full name | |
| Phone or email, only for questions about this form | |
| Language recorded | {language} |
| I have read this form, or it was read to me in a language I understand (yes or no) | |
| I agree to the public use described above (yes or no) | |
| My five questions may be sent to ElevenLabs, a company in the United States, for the test (yes or no) | |
| My five questions may also be sent to Spitch, another speech company, for the same test (yes or no) | |
| Signature and date | |
| Name and signature of the team member | |
"""


def page(language: str) -> str:
    rows = [f"| {number} | `{name}.{language}` | {text} | {in_english(name)} |"
            for number, (name, text) in enumerate(spoken_texts(language).items(), 1)]
    questions = [f"| {number} | `ask-{name}.{language}` | {prepared.ask[language][0]} | {prepared.ask['en'][0]} |"
                 for number, (name, prepared) in enumerate(PREPARED.items(), len(rows) + 1)]
    title = LANGUAGES[language]
    return "\n".join([
        '<div style="page-break-before: always"></div>', "", f"## {title}", "",
        "Thank you for lending InfoTrust your voice. Please sign the form at the end of this page first.", "",
        TIPS, f"**Say these {len(rows)} sentences in {title}.** The English is only there to show what they mean.", "",
        "| | File name | Say exactly this | In English |", "|---|---|---|---|", *rows, "",
        f"**Then ask these {len(questions)} questions**, as you would ask a neighbour, but in exactly these words. InfoTrust does not play them to "
        "anybody. They test whether it understands you. Leave them out if you do not want them sent to a speech company (see the form).", "",
        "| | File name | Ask exactly this | In English |", "|---|---|---|---|", *questions, "", FORM.format(language=title)])


def guide() -> str:
    return "\n".join([START, *(page(language) for language in LANGUAGES if language != "en")])


if __name__ == "__main__":
    print(guide(), end="")
