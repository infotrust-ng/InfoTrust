# Part C: the test with real speech services

**Status: prepared, NOT RUN.** No call has been made. It needs your yes and one or two keys.

Parts A and B used scripted services. Part C is the first test of whether real services understand the
five languages, answer correctly, and speak in voices people can follow.

## What will run

1. **`voice_roundtrip.py`** speaks 6 fixed sentences in Pidgin, Hausa, Yoruba and Igbo, and has each one
   written down again.
2. **`voice_conversations.py`** holds 50 conversations, 10 in each language. In each one the person asks for
   the language, asks for a date, follows up ("Governorship nko?"), asks about a fact, asks something that must
   not be answered, asks in another language, and says "stop" or "wait".

All voices are computer voices. No person is recorded. The election facts are invented test records in the
computer's memory: no database is opened, and nothing touches the live site.

## Number of calls and cost

| | Gemini key only | Gemini and ElevenLabs keys |
|---|---|---|
| Round trip: speaking | 24 | 24 (18 ElevenLabs, 6 Gemini) |
| Round trip: listening | 24 | 24 ElevenLabs |
| Conversations: speaking | 130 | 130 (106 ElevenLabs, 24 Gemini) |
| Conversations: listening | 350 | 350 ElevenLabs |
| Conversations: understanding, answering, translating | 871 | 871 Gemini |
| **All calls** | **1,399** | **1,399** |
| **Estimated cost** | **about $2.90** | **about $3.20** |

The numbers are exact if every service answers at the first try and words its answers like the scripted
ones. Real answers will differ a little, so a few more may be needed. **The conversations stop by themselves
at 1,621 calls. The most this can cost is about $4.** The count can be repeated at any time without keys:

```
cd backend
python scripts/voice_conversations.py
```

## Prices used

Read on **2026-12-27**, in US dollars, without tax.

| Service | Price | Source |
|---|---|---|
| Gemini 3.5 Flash-Lite (understanding, answering, translating) | $0.30 per million tokens in, $2.50 out | [Google's price page](https://ai.google.dev/gemini-api/docs/pricing) |
| Gemini 3.5 Transcribe | $2.00 per million audio tokens in, $12.00 per million out; about $0.005 a minute | the same |
| Gemini 3.8 Flash TTS | $1.00 per million tokens in, $18.00 per million audio tokens out. These are the prices **from 1 January 2027**; until then they are half | the same |
| ElevenLabs Eleven v3 and Multilingual v2 | $0.10 per 1,000 characters | **To be confirmed** on [their price page](https://elevenlabs.io/pricing/api). It could not be opened from here; search results gave $0.08 and $0.10, and the higher one is used |
| ElevenLabs Scribe v3 | $0.20 an hour | **To be confirmed**, the same page |

Estimates that make the total higher rather than lower: 3 bytes to a token, and 1,000 tokens for every
answer from the text model.

## Keys to add

In `backend/.env` on your own computer. That file is not in Git. Never paste a key into a chat.

| Name | Needed? | What for |
|---|---|---|
| `GEMINI_API_KEY` | **Yes** | Understanding, answering and translating; speaking Igbo; and all speech if there is no ElevenLabs key |
| `ELEVENLABS_API_KEY` | Recommended | Listening, and speaking the other four languages. Set it if the live site uses ElevenLabs, or this tests something else than people will hear |

`voice_roundtrip.py` also needs `ENABLE_DEV_AUTH=true` and any text for `JWT_DEV_SECRET`, as in
`backend/.env.example`. No other key is used. Before the run, set a spending limit of $10 with both
companies. A free Gemini key may be too slow for this many calls, and Google may use what is sent with it.

## Running it, after your yes

```
cd backend
python scripts/voice_roundtrip.py --keep out/roundtrip
python scripts/voice_conversations.py --run --keep out/conversations
```

The second script has only been tried in its counting mode, with scripted services. Its paying mode has never
run. If something fails half-way, what was done so far is kept.

The folders then hold every question and answer as sound, with `results.csv`: what was said, what was heard,
the language, the answer, and anything to check. Give the sound to the native speakers together with
[NATIVE_REVIEW.md](NATIVE_REVIEW.md). Do not add it to Git.

## What to look for

- **Must never happen:** `NO APPROVED SOURCE` or `INVENTED RESULT` in the last column.
- **Check by hand:** every `CHECK THE FACTS`. A right answer in other words can end up there too.
- **Recordings in the new, smaller format.** Google's list of sound formats names "OGG Vorbis", not Opus. If
  Gemini refuses it, the app has to send WAV to Gemini.
- **One known gap:** "Is it true that I cannot vote for another person?" gets "no approved answer" already with
  the scripted services. That is safe, but not helpful.

**What part C does not show:** real people, real accents, real noise. That is [PHONE_TEST.md](PHONE_TEST.md).
