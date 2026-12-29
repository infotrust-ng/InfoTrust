"""One short page for each language, to send to a native speaker: python scripts/speaker_checklists.py FOLDER

What to correct, what to record and what to try. The sentences are the ones that InfoTrust uses, in the order of
Docs/RECORDING_GUIDE.md, so number 7 here is number 7 there. The pages hold no names. Write them outside the repository.
"""

from __future__ import annotations

import re
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from recording_guide import FORM  # noqa: E402

from app.modules.ai.prepared_texts import LANGUAGES, PREPARED, in_english, spoken_texts  # noqa: E402

TRY = (("The day of the presidential election", "16 January 2027"),
       ("The day of the governorship election", "6 February 2027, in the states that take part"),
       ("The time voting starts and ends", "8:30 in the morning to 2:30 in the afternoon"),
       ("What you must bring to vote", "Your Permanent Voter Card (PVC)"),
       ("What happens if the machine cannot read your fingerprint", "It checks your face instead"))
STYLE = """
:root{color-scheme:light}
*{box-sizing:border-box;min-width:0}
body{background:#fff;color:#16181d;font:17px/1.5 "Noto Sans",system-ui,sans-serif;overflow-x:clip}
main{max-width:760px;margin:auto;padding-block:28px 56px;padding-left:max(5vw,16px,env(safe-area-inset-left,0px));padding-right:max(5vw,16px,env(safe-area-inset-right,0px))}
h1{font-size:clamp(30px,7vw,42px);line-height:1.08;margin:0 0 12px}
h2{font-size:25px;line-height:1.2;margin:44px 0 8px;padding-top:20px;border-top:3px solid #16181d}
p{margin:8px 0}ol,ul{margin:10px 0;padding-left:1.5em}li{margin:5px 0}
.items{list-style:none;padding:0;margin:18px 0 0}
.items>li{display:grid;grid-template-columns:2.1em 1fr;margin:0;padding:14px 0;border-top:1px solid #c9ccd3;break-inside:avoid}
.items b.n{font-size:20px;line-height:1.35}
.say{font-size:20px;line-height:1.45;font-weight:600;margin:2px 0}
.means{color:#50555f;font-size:15.5px;margin:2px 0}
.ticks{display:flex;flex-wrap:wrap;gap:4px 22px;margin:10px 0 0}
.ticks span::before{content:"";display:inline-block;width:17px;height:17px;border:2px solid #16181d;border-radius:3px;margin-right:8px;vertical-align:-3px}
.line{border-bottom:1px solid #50555f;height:2em;margin:0}
.first{background:#fff3c4;padding:12px 16px;margin:14px 0;break-inside:avoid}
table{border-collapse:collapse;width:100%;margin:12px 0}td{border:1px solid #50555f;padding:10px;vertical-align:top}td+td{width:45%}
@media print{body{font-size:10pt;line-height:1.3}main{padding:0;max-width:none}h1{font-size:22pt}h2{break-after:avoid;font-size:15pt;margin-top:18px;padding-top:8px}
.items{margin-top:8px}.items>li{padding:5px 0}.items b.n{font-size:12pt}.say{font-size:11.5pt;line-height:1.3}.means{font-size:9.5pt}p{margin:4px 0}li{margin:2px 0}
.ticks{margin-top:4px}.ticks span::before{width:12px;height:12px;border-width:1.5px;vertical-align:-2px}.first{padding:6px 10px;margin:8px 0}.line{height:1.5em}
.record .ticks{position:absolute;right:0;top:4px;margin:0}.record>li{position:relative;padding-right:96px}}
"""


def page(title: str, about: str, body: str) -> str:
    return (f'<title>{title}</title>\n<meta name="claude:search" content="{about}">\n'
            '<meta name="claude:viewport-fit-sides" content="cover">\n'
            '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;600;700&display=swap">\n'
            f"<style>{STYLE}</style>\n<main>\n{body}\n</main>\n")


def item(number: str, *parts: str) -> str:
    return f'<li><b class="n">{number}</b><div>{"".join(parts)}</div></li>'


def ticks(*names: str) -> str:
    return f'<p class="ticks">{"".join(f"<span>{name}</span>" for name in names)}</p>'


def checklist(language: str) -> str:
    name, said = LANGUAGES[language], spoken_texts(language)
    answers = [item(str(number), f'<p class="means">Somebody asks: {escape(prepared.ask[language][0])}</p>',
                    f'<p class="say" lang="{language}">{escape(prepared.say[language])}</p>',
                    f'<p class="means">It should mean: {escape(prepared.say["en"])}</p>', ticks("Right", "Needs a change"),
                    '<p class="line"></p>') for number, prepared in enumerate(PREPARED.values(), 1)]
    record = [item(str(number), f'<p class="say" lang="{language}">{escape(text)}</p>',
                   f'<p class="means">{escape(in_english(key))}</p>', ticks("Recorded"))
              for number, (key, text) in enumerate(said.items(), 1)]
    questions = [item(str(number), f'<p class="say" lang="{language}">{escape(prepared.ask[language][0])}</p>',
                      f'<p class="means">{escape(prepared.ask["en"][0])}</p>', ticks("Recorded"))
                 for number, prepared in enumerate(PREPARED.values(), len(record) + 1)]
    asked = [item(letter, f"<p><b>{about}</b></p>", f'<p class="means">The right answer: {answer}</p>',
                  ticks("Right", "It asked me again", "Wrong")) for letter, (about, answer) in zip("ABCDE", TRY)]
    return page(f"{name} speaker checklist", f"A checklist in plain English for somebody who grew up speaking {name}. It lists 5 answers to correct, "
                f"{len(record)} sentences and 5 questions to record, and 5 questions to try, about voting in Nigeria. Black on white, made for a phone or for printing.", f"""
<h1>{name} speaker checklist</h1>
<p>Thank you for helping. InfoTrust answers questions about the 2027 elections in Nigeria and shows INEC's own page as the source. It is not
INEC and not a political party. We need people who grew up speaking {name}, and who are 18 or older.</p>
<p>There are three parts. Please do them in this order. You can send your answers in a message: just write the number.</p>

<h2>1. Correct 5 answers</h2>
<p>A computer helped to write these. Is every word right, and would your family say it like this? Check the dates and times too.
If something is wrong, write the whole sentence the way you would say it.</p>
<ul class="items">{"".join(answers)}</ul>

<h2>2. Record {len(record)} sentences and 5 questions</h2>
<p class="first"><b>Wait for our message before you record.</b> We first put your corrections in and send you the final words. Please also sign
the consent form that we send you. Without it we cannot use your voice.</p>
<ol>
<li>Sit in a small, quiet room. Turn off the fan, the TV and the radio.</li>
<li>Use the recorder app on your phone, not a voice note in a chat app.</li>
<li>Hold the phone one hand away from your mouth.</li>
<li>Make one recording for each sentence. Wait one second, speak, wait one second, stop.</li>
<li>Speak clearly and not fast, as you would to an older neighbour. Add nothing, not even a greeting.</li>
<li>Listen to it. If there is noise or a mistake, record it again.</li>
<li>Name each recording with its number, or send them in this order. Send them only to us, not to a group.</li>
</ol>
<p>If a sentence sounds wrong to you, do not record it. Tell us.</p>
<ul class="items record">{"".join(record)}</ul>
<p class="first"><b>Now the 5 questions.</b> Ask them as you would ask a neighbour, but in exactly these words. InfoTrust does not play them
to anybody. We send them to a speech company to test whether InfoTrust understands you. If you do not want that, leave them out and write
“no” on the consent form.</p>
<ul class="items record">{"".join(questions)}</ul>

<h2>3. Try 5 questions</h2>
<p>Open InfoTrust with the link that we send you, and tap to talk. Ask about each of these in {name}, <b>in your own words</b> and at your own
speed. Do not read the question from this page.</p>
<p class="first">InfoTrust sends what you say to a speech company outside InfoTrust, which turns it into text. If you do not want that, leave this
part out. Please do not say your name or anything private.</p>
<ul class="items">{"".join(asked)}</ul>
<p>“It asked me again” means that it asked you to repeat, asked whether you meant something, or offered typing. That is not wrong: say or tap
yes or no and go on. Please do not tap one of the 5 questions on the screen: we want to know whether it understands your voice. “Wrong” means another date, time or fact, the answer to another question, or another language. If it was wrong, tell us what you
asked and what it said.</p>
<p>What was the worst thing about it?</p>
<p class="line"></p>""")


def consent() -> str:
    """The form of the recording guide."""
    _, form = FORM.format(language="").split("\n", 1)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escape(form, quote=False))
    before, table = text.split("| | |\n|---|---|\n")
    intro, *points = re.split(r"\n- ", before.strip())
    rows = "".join(f"<tr><td>{row.strip('| ')}</td><td></td></tr>" for row in table.strip().splitlines())
    return page("Voice consent form", "A form that a person signs before their voice is recorded for InfoTrust, with what may and may not be done "
                "with the recordings. Black on white, for printing.",
                f"<h1>Voice consent form</h1>\n<p>Please read this, or have it read to you, and sign it before you record.</p>\n<p>{intro}</p>\n"
                f"<ul>{''.join(f'<li>{point}</li>' for point in points)}</ul>\n<table>{rows}</table>")


def pages() -> dict[str, str]:
    return {LANGUAGES[code].lower(): checklist(code) for code in LANGUAGES if code != "en"} | {"consent-form": consent()}


if __name__ == "__main__":
    folder = Path(sys.argv[1]).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for file, text in pages().items():
        (folder / f"{file}.html").write_text(text, encoding="utf-8")
