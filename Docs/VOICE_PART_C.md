# Part C: the test with real speech services

| Step | Status |
|---|---|
| Small trial, 43 calls | **Run on 2026-12-27.** Known cost $0.056, at most $0.10. Results below |
| Comparison with the new language settings | **Run on 2026-12-27, stopped by itself after 15 calls.** Cost $0.0091. Results below |
| The rest of the comparison, about 39 calls, with `eleven_v4` | **Approved for one run, NOT RUN.** The free check that must come first is refused: the key lacks the permission “Models: read”. Rehearsed without paid calls: 39 calls, at most $0.13 |
| **The five prepared questions in four languages** | **Run once on 2026-12-29: 38 calls, $0.0436.** The owner dropped the models check for it. Results below |
| Spitch, ElevenLabs and Gemini side by side, 232 calls | **Dropped on 2026-12-29, never run.** ElevenLabs is the only speech service |
| **Hearing: speakers' recordings with ElevenLabs** | **Ready, NOT RUN: there are no recordings yet** |
| **Hearing: one private test of Spitch** in Hausa, Yoruba and Igbo, 17 calls | **Ready, NOT RUN: there is no Spitch key.** Rehearsed: about $0.02 of its free $1 credit |
| Full test, about 1,250 calls | **NOT RUN.** Not planned before the submission |

Parts A and B used scripted services. Part C tests whether real services understand the
five languages, answer correctly, and speak in voices people can follow.

## What the trial showed

Computer voices asked, one time each. Nine or ten sentences say little about how often something happens.

| | Heard | Answered |
|---|---|---|
| English | word for word | right date; one more sentence only listened to |
| Pidgin | word for word | right date; one more sentence only listened to |
| Hausa | partly wrong: 33% and 76% of the words | “not found”, twice |
| Yoruba | not at all: as Dutch and as Hebrew | “I can only help with questions about the election”, twice |
| Igbo | right: 84% (a difference in spelling) and 100% | asked “which date?”, and “not found” |

- No answer came without an approved source, and no number was changed.
- **Yoruba, and part of Hausa:** it is not known whether the voice spoke badly or the service listened badly. The
  comparison is meant to show that.
- **The date question in Igbo and the “not” questions in Hausa and Igbo** were InfoTrust's own faults. They are fixed
  and tested with scripted services only.
- A reply took 7 to 22 seconds. See “Delay” in [VOICE_FIRST.md](VOICE_FIRST.md).
- 4 of 18 text requests were answered “503, busy”.

## What the comparison showed

ElevenLabs refused the 15th call, and the script then sent nothing more:

> HTTP 400: Model 'eleven_v3' does not support language_code 'yo'. (unsupported_language)

ElevenLabs' own documentation lists Yoruba for this model. Without this run, every spoken Yoruba answer would have failed.
The setting is no longer sent for Yoruba. **Scribe accepted `secondary_language_codes`.**

The trial's four recordings, heard in three ways:

| Said | Scribe, no hint | Scribe, with the hint | Gemini |
|---|---|---|---|
| Hausa: Yaushe ne zaɓen shugaban ƙasa? | Yauchen ezayan sugoban kasa. (0%) | Yaushe ne za a yi shugaban ƙasa? (67%) | Chinese (0%) |
| Hausa: Shin ba zan iya yin zaɓe a madadin wani mutum ba? | Shin bazan iya yin zai a madadin wani mutum ba? (76%) | Shin ba zan iya yin zai a madadin wani mutum ba? (91%) | Shinbazen iyan zai amadadin wani mutumba? (12%) |
| Yoruba: Ìgbà wo ni ìdìbò ààrẹ? | Dutch (0%) | Igba wo ni idibo aare? (100%) | Hindi (0%) |
| Yoruba: Ṣé mi kò lè dìbò fún ẹlòmíràn? | Hebrew (0%) | ¿Qué me cole dibofun elomiran? (17%) | Semicolon di Bofun Elo Miran? (0%) |
| **Average of the words** | **19%** | **69%** | **3%** |

- The percentage is the share of the words, without tone marks. Four recordings are far too few for a general claim.
- **The last Yoruba question lost its "not" with all three.** The app does not answer it: those words make no sense in
  Yoruba, so the person is asked to say it again. This is now a test with the real transcripts.
- Both Hausa recordings lost the word for "election" (zaɓe), also with the hint.
- Scribe needed 0.6 to 0.8 s with the hint; the very first call took 12.8 s. Gemini needed 1.7 to 3.1 s.
- Two Hausa questions were spoken again with `language_code`. That took 7.4 s and 1.9 s. **They have not been listened to.**
- **Not reached:** the spoken answers with a date and a "not", both language switches, and Opus for Gemini.

## The five prepared questions

Each of the five questions is spoken by a computer voice in Pidgin, Hausa, Yoruba and Igbo, heard by Scribe **with the language hint**, and
matched as the app does it. The trial's recordings of the first question are used again. Two questions with a “not” that are none of the five must
match nothing. For each language the result says how often InfoTrust would answer, ask “Did you mean …?”, give the usual answer, or take it
for the **wrong question**. No answers are made, because one answer needs about five more calls.

```bash
cd backend
python scripts/voice_comparison.py --prepared                                    # counts only
python scripts/voice_comparison.py --prepared --rehearse --max-calls 39 --keep ~/infotrust-voice/rehearsal
python scripts/voice_comparison.py --prepared --run --max-calls 39 --max-usd 0.50 --keep ~/infotrust-voice/prepared   # paid, once
```

**Result of the one run (2026-12-29). Do not run it again.** No service refused a language.

| | Words heard | Answers at once | Asks “Did you mean …?” | Usual answer | Wrong question |
|---|---|---|---|---|---|
| Pidgin | 90% | 3 | 0 | 2 | **0** |
| Hausa | 70% | 1 | 3 | 1 | **0** |
| Yoruba | 67% | 3 | 2 | 0 | **0** |
| Igbo | 88% | 2 | 3 | 0 | **0** |

- The script first printed Pidgin as 3, 1, 1. It took “When time voting day start and end?” for Pidgin; the app reads it as English and gives the usual answer. The script now does what the app does.
- Hausa lost the word for “election” (zaɓe) again, in all four questions that have it.
- The two “not” questions matched none of the five. The Yoruba one lost its “not”: “Ṣé mo kọ́lé dìbò fún Elo Miriam?”
- Hearing took 0.4 to 0.9 s; the very first call took 15.8 s.

It says nothing about real speakers. A good result does not switch a language on.

## How well are the five questions heard?

`backend/scripts/voice_hearing.py`. It plays recordings of the five questions to a speech service, tells it the language, and matches the words as the app does.
For each language it reports: **right**, **asked back** (“Did you mean …?”), **WRONG MATCH**, or another answer (the usual search).

**With the speakers' own recordings, ElevenLabs only.** The file names and the form are in [RECORDING_GUIDE.md](RECORDING_GUIDE.md). `--agreed` names the speakers
whose signed form allows this test; every other file is left out.

```bash
cd backend
python scripts/voice_hearing.py --recordings FOLDER --agreed 7 8 9                         # counts only
python scripts/voice_hearing.py --recordings FOLDER --agreed 7 8 9 --run --keep ~/infotrust-voice/hearing            # paid
python scripts/voice_hearing.py --recordings FOLDER --agreed 7 8 9 --key-terms --run --keep ~/infotrust-voice/terms  # paid, a quarter more
```

Sixty recordings of five seconds cost about $0.017, or $0.021 with the key terms. Ask the owner before using `--key-terms`.

**Spitch, once, in private.** The same computer-made questions that ElevenLabs has already heard, in Hausa, Yoruba and Igbo; nothing is sent to ElevenLabs again.

```bash
python scripts/voice_hearing.py --computer --spitch --rehearse --keep ~/infotrust-voice/rehearsal
python scripts/voice_hearing.py --computer --spitch --run --keep ~/infotrust-voice/spitch    # free credit, once
```

“Clearly better” was fixed before the test: no wrong match, at least 2 more of the 5 questions right, and at least 10 points more of the words. ElevenLabs has an
advantage in Hausa and Yoruba, because those questions are spoken by its own voices. The result does not switch Spitch on.

## The comparison

`backend/scripts/voice_comparison.py`, at most 60 calls and $0.50; the script refuses higher limits.

1. The trial's two Hausa and two Yoruba questions are listened to in three ways: Scribe without a hint, Scribe with
   the hint that the app sends now, and Gemini. (12 calls)
2. The two Hausa questions are spoken again with `language_code`, and listened to in the same three ways. (8 calls)
3. Two people change the language in the middle of a conversation: Hausa to Yoruba, and Yoruba to English. Their
   first questions are the recordings above. The answers come from the whole app. (about 10 calls)
4. One answer in each language with a date and a “not” is translated, checked, spoken and listened to. (14 calls)
5. Gemini gets one recording in the small format that the app sends (Opus). Until then it gets WAV. (1 call)

6. With `--v4 ha yo`: two Hausa and two Yoruba questions are spoken by `eleven_v4`, with `language_code`, and listened to
   once. (8 calls) ElevenLabs documents this model only for its Text to Dialogue service, with Hausa and Yoruba on its list and
   without Pidgin and Igbo. Its list for v3 was wrong about Yoruba, so the script is started only if the models list confirms both.
   The price page says $0.08 per 1,000 characters; the script counts $0.30.

With `--rest-of`, what is in the folder of the stopped run is not done again: no recording of part 1 is listened to, and the two
new Hausa questions are used as they are. That leaves about **39 calls and $0.13**. Requests that are tried again come on top. A refusal
still stops everything, and the exact message is shown without the key.

```
cd backend
python scripts/voice_comparison.py --rest-of ~/infotrust-voice/comparison --v4 ha yo     # counts the calls and the cost; sends nothing
python scripts/voice_comparison.py --run --max-usd 0.50 --max-calls 60 --rest-of ~/infotrust-voice/comparison --v4 ha yo --keep ~/infotrust-voice/comparison-rest
```

The folder then holds the sound, `results.csv`, `calls.csv` (with the language each request was told) and
`what_to_listen_to.txt`: every file with the sentence it should be saying. Two examples or so for each language cannot
prove that a setting is better. They can show that one clearly does not work.

## What the full test will run

1. **`voice_roundtrip.py`** speaks 6 fixed sentences in Pidgin, Hausa, Yoruba and Igbo, and has each one
   written down again.
2. **`voice_conversations.py`** holds 50 conversations, 10 in each language. In each one the person asks for
   the language, asks for a date, follows up ("Governorship nko?"), asks about a fact, asks something that must
   not be answered, asks in another language, and says "stop" or "wait".

**The trial** was a small part of the second script: every language was asked for a date and
answered; Hausa, Yoruba and Igbo were asked and answered something with a "not"; for Pidgin and English that second
question was only listened to. The second script now also sends the language hint, as the app does.

All voices are computer voices. No person is recorded. The election facts are invented test records in the
computer's memory: no database is opened, and nothing touches the live site.

## Number of calls and cost

The full test, with both keys, until 31 December 2026. From 1 January it is about 2 cents more.

| | Calls | Cost |
|---|---|---|
| Round trip: speaking and listening | 48 | $0.10 |
| Conversations: speaking, ElevenLabs | 106 | $0.36 |
| Conversations: speaking Igbo, Gemini | 24 | $0.02 |
| Conversations: listening, ElevenLabs | 350 | $0.04 |
| Conversations: understanding, answering, translating, Gemini | 721 | about $0.30 |
| **All** | **1,249** | **about $0.80** |

The $0.30 uses the trial's real average of $0.0004 a request. The script itself counts far more carefully: it
assumes 1,000 tokens for every answer and says $2.53 for the conversations. Requests that are tried again come on top. Counting
again needs no keys:

```
cd backend
python scripts/voice_conversations.py            # or with --trial
```

## The spending limit

Every request passes one counter, retries too. Before a request leaves, the most it could cost is set
aside. If that could pass the limit in dollars or in calls, it is not sent, and nothing after it is sent either.
What cannot be known, such as the cost of a request that never got an answer, counts as the most it can be. The
counter only lets requests through to Google and ElevenLabs, so the live site cannot be reached.

It is tested without paid calls in `tests/unit/test_voice_spending.py`. It counts at the prices below; what the
companies put on the bill can differ, so also set a limit of $10 in both accounts.

## Prices used

Read on **2026-12-27**, in US dollars, without tax.

| Service | Price | Source |
|---|---|---|
| Gemini 3.5 Flash-Lite (understanding, answering, translating) | $0.30 per million tokens in, $2.50 out | [Google's price page](https://ai.google.dev/gemini-api/docs/pricing) |
| Gemini 3.5 Transcribe | $2.00 per million audio tokens in, $12.00 per million out; about $0.005 a minute | the same |
| Gemini 3.8 Flash TTS | $1.00 per million tokens in, $18.00 per million audio tokens out. These are the prices **from 1 January 2027**; until then they are half | the same |
| ElevenLabs Eleven v3 (Hausa, Yoruba) | $0.08 per 1,000 characters | Given by the owner |
| ElevenLabs Multilingual v2 (English, Pidgin) | $0.10 per 1,000 characters | A safe upper estimate. The owner found $0.08 on their price page |
| ElevenLabs Scribe v3 | $0.20 an hour | Given by the owner |

Estimates that make the script's own count higher rather than lower: 3 bytes to a token, and 1,000 tokens for
every answer from the text model.

## Keys to add

In `backend/.env` on your own computer. That file is not in Git. Never paste a key into a chat.

| Name | Needed? | What for |
|---|---|---|
| `GEMINI_API_KEY` | **Yes** | Understanding, answering and translating. Also the computer voice that *asks* the Igbo test questions; it never speaks for InfoTrust |
| `ELEVENLABS_API_KEY` | **Yes** | Listening in every language, and speaking English, Pidgin, Hausa and Yoruba |

`voice_roundtrip.py` also needs `ENABLE_DEV_AUTH=true` and any text for `JWT_DEV_SECRET`, as in
`backend/.env.example`. No other key is used. A free Gemini key may be too slow for this many calls, and Google may use what is sent with it.

## Running the full test, after a separate yes

```
python scripts/voice_roundtrip.py --max-usd 0.50 --keep ~/infotrust-voice/roundtrip
python scripts/voice_conversations.py --run --max-usd 4 --max-calls 1600 --keep ~/infotrust-voice/full
```

With `--rehearse` in place of `--run`, the second script does everything with scripted services. If something
fails half-way, what was done so far is kept.

The folders then hold every question and answer as sound, with `results.csv`: what was said, what was heard,
the language, the answer, the delay, the cost, and anything to check. `calls.csv` lists every request. Give the sound to the native speakers together with
[NATIVE_REVIEW.md](NATIVE_REVIEW.md). Do not add it to Git.

## What to look for

- **Must never happen:** `NO APPROVED SOURCE` or `INVENTED RESULT` in the last column.
- **Check by hand:** every `CHECK THE FACTS`. A right answer in other words can end up there too.
- **Recordings in the new, smaller format.** Scribe took them in the trial. Google's list of sound formats names "OGG
  Vorbis", not Opus. If Gemini refuses it, the app has to send WAV to Gemini. The comparison tries it once, at the end.
- **One known gap:** "Is it true that I cannot vote for another person?" gets "no approved answer" already with
  the scripted services. That is safe, but not helpful.

**What part C does not show:** real people, real accents, real noise. That is [PHONE_TEST.md](PHONE_TEST.md).
