# Voice-first interface: InfoTrust Voice

Status: implemented; verified with automated tests and a local production build.
Live ElevenLabs calls were **not** exercised in this environment (no provider key),
so the transport is covered by `httpx.MockTransport` and the UI by unit tests.

This document records what was broken in production on 2026-12-13, why, and the
design that replaced push-to-talk with a voice-first orb.

## 1. The production console errors, and their real causes

The report came from the live site (`infotrust.ng` / `api.infotrust.ng`). The
deployed JavaScript bundle was downloaded and compared with a local build: it
contained the same `/voice/status`, `/auth/me`, `/qa/ask` and `/submissions`
calls as `main`. The deployed API's `/openapi.json` was then inspected: **it had
no `/api/v1/voice/*` routes at all**. That is deployment skew, not a frontend
typo.

| Console error | Root cause (evidence) | Fix |
|---|---|---|
| `GET /api/v1/voice/status 404` | The frontend was deployed ahead of the API; the live OpenAPI schema lists no voice routes, while the bundle calls `/voice/status`. | `loadVoiceStatus()` treats 404/405 as "voice service not deployed", not as a crash, and says so in the orb. Deploy the backend before the frontend (see `Docs/DEPLOYMENT.md`). |
| `AudioContext was not allowed to start` | Three call sites created a **new** `AudioContext` after an `await`: after the microphone permission prompt, after a multi-second RAG request, and in the cue tones. Browser user activation had expired. | One shared context, created and resumed on the first pointer/key/touch event (`services/audioContext.ts`). Recording meters, answer playback and cue tones all reuse it. |
| `POST /api/v1/auth/dev-token 404` | Correct backend behaviour in production (`ENABLE_DEV_AUTH=false` → 404), but the UI offered demo personas and fell back to a JWT signed **in the browser** with a public dev secret. | `GET /api/v1/auth/config` tells the UI whether demo auth exists; the local-JWT fallback was removed; demo buttons are hidden/disabled when it is off. |
| `GET /api/v1/auth/me 401` (repeated) | The browser-minted token was rejected, then an optimistic "citizen" identity was shown anyway, so every reload retried it. | Demo sign-in now requires a server-issued token and a verified `/auth/me`; a rejected token is never kept. |
| `POST /api/v1/qa/ask 503` | No grounded-answering provider is configured in production (the release notes say no provider credential). The endpoint fails honestly, but only after the citizen has asked. | New `GET /api/v1/qa/status`; the UI explains the state up front and the voice orb refuses to start a turn that cannot be answered. The 503 body now carries `QA_NOT_CONFIGURED`. |
| `POST /api/v1/submissions 401` | `ClaimSubmissionModal` silently called `switchPersona('public_user')` for anonymous users; that produced an invalid token and then a submission with no valid session. | The silent switch is gone; anonymous users are told to sign in, and demo switching is only offered when the backend supports it. |

## 2. The interface

### Entry points

- **“Talk to InfoTrust”** orb button (bottom-right, every view).
- Keyboard **`V`** (ignored while typing in an input, textarea or select).
- **Hands-free** (off by default): say “InfoTrust” while the page is on screen. See
  *Hands-free* below.

Inside voice, a turn may start with the wake phrase (“Hey InfoTrust, …”); it is removed
before the question is checked.

### Choosing the trigger phrase

| Candidate | Why not / why |
|---|---|
| “Talk” / “Voice” | Common words; a transcript containing them would be misread as a command. |
| “Verify” | Ambiguous: the citizen may simply say “verify this claim…”. |
| “Hey Info” | Common short form, but “info” appears in ordinary speech. |
| **“Hey InfoTrust”** | Brand-specific (two words, four syllables), survives ASR and has a very low false-positive rate. Used as a wake phrase, not an always-on listener. |

The phrase is stripped **only when it leads** the transcript; “did InfoTrust say
the date?” is left intact. A transcript that is *only* the phrase re-opens the
microphone instead of asking the RAG. Matching accepts the phrase as transcription
writes it: any greeting or none (“Hey, InfoTrust.”, “Okay InfoTrust”, “InfoTrust”), the
name with or without a space (“Info Trust”), and any punctuation. The browser
(`wakePattern` in `voiceSession.ts`) and the API (`wake_pattern` in
`app/services/voice.py`) share one list of test phrases.

### Hands-free

A switch in the voice screen, off by default and remembered on that device. The screen
shows no explanatory text: the switch shows on or off, a status line appears only when
action is needed (blocked microphone, unsupported browser, failure, tap to start), and
the privacy note for voice and hands-free sits under a collapsed “Privacy” link. While it
is on, the page listens for “InfoTrust” **on the device** and opens voice when it hears
it; voice then starts listening at once.

```
microphone → AudioWorklet (16 kHz, 80 ms frames) → Web Worker
   → melspectrogram.onnx → embedding_model.onnx → infotrust.onnx → score 0–1
   → gate: 3 scores in a row above 0.8, then 2 s cool-down
   → release the microphone → open voice → voice records the question
```

- Code: `frontend/src/services/wake/` (`handsFree.ts` decides when to listen;
  `wakeMicrophone.ts`, `wakeWorker.ts` and `wakeModel.ts` run the model). The models and
  the onnxruntime WebAssembly runtime (about 3 MB of models plus 12 MB, 3 MB compressed)
  load only when the switch is on.
- It listens only while the page is visible and voice is closed. No audio leaves the
  device until voice opens and records the question.
- After a reload, browsers need a tap before audio can start, so the page shows “Tap
  anywhere to start listening for ‘InfoTrust’”.
- A blocked microphone or an unsupported browser (Firefox cannot run a 16 kHz audio
  context) switches it off with a reason. Other failures stop it until it is switched
  off and on.
- Accuracy is demo-grade: about 3 in 4 wakes detected and about 1 false wake per hour
  (`src/services/wake/models/README.md`). The Talk button stays the main way in.
- Phones pause the microphone for background tabs, so it cannot wake from the lock
  screen.
- The two openWakeWord feature models' licence is not stated separately from a
  non-commercial clause; confirm it before a public launch.

### States

```
checking → idle → requesting → listening → thinking → speaking → listening …
                     │             │           │           │
                     └─ mic denied ┴ no speech ┴ unavailable ┴ error (retry)
```

The interface is branded **InfoTrust Voice** only: it shows no speech-provider
name. It replies in the language it was spoken to; see *Languages* below.
`VoiceMode.tsx` renders one orb plus the live transcript, the grounded answer and
its publisher links. The normal text interface is replaced while the overlay is
open; Escape, “End voice” or “Type instead” restore it. The orb's `data-phase`
is the controller state and `--voice-level` is the live RMS, so animation is
driven by actual voice, never a decorative loop. `prefers-reduced-motion` stops
all orb animation and keeps the state legible through text and colour.

Accessibility: the orb is a real `<button>` with a state-bearing `aria-label`,
the caption and answer are `aria-live="polite"`, focus is trapped in the dialog,
and cues are short non-speech tones for blind users. A **“Send now”** button ends
the turn manually for anyone who prefers push-to-talk, or in a room too noisy for the
speech detector; it is the same transcribe → RAG → speak path. In silence it sends
nothing.

The answer box shows the answer first. Notes (undated, replaced or partial sources) are
smaller below it, and each source appears once, as a button with its date.

### Talking over InfoTrust

The microphone stays open for the whole conversation, so a person can speak at any moment,
also while InfoTrust thinks or talks.

```
microphone (echo cancellation on) ─┐
                                   ├→ AudioWorklet, 16 kHz, 32 ms frames
what InfoTrust is playing ─────────┘      → speechDetector.ts, on this device
                                          → perhaps a word → playback pauses at once
                                          → a word → recording starts
                                            not a word → goes on from the same place, nothing sent
                                          → a pause of 1.2 s → upload → transcribe → answer
```

- **What counts as speech** (`speechDetector.ts`): louder than the room, with a pitch, open-
  mouthed at some point, and lasting. Knocks and steady noise do not, and hums (“mm-hmm”) rarely.
  A cough that is mostly breath does not either: breath is almost as strong above 3 kHz as below.
  **Known fault: a cough that ends in more voice usually still counts as a word.** It stops
  InfoTrust for about 2 seconds and is uploaded. See “Must be fixed before release” in
  `VOICE_SIMULATION_REPORT.md`.
- **Two steps for short words** (“stop”, “wait”, “no”). A short sound that could be a word pauses
  the answer after about 0.1 to 0.35 s, and the device listens for at most 0.64 s more. It is a
  word if it is voice and the mouth is open, opens or closes; in “mm-hmm” it stays shut. Only
  then is anything recorded for upload. If the device cannot tell, the answer goes on and nothing
  is sent. Very deep and some very quick voices are still missed at times; see the report.
- **Its own voice.** The detector is given what InfoTrust is playing, learns how late and how
  loudly it comes back, and ignores sound that this explains. If it comes back too loudly, or
  the browser reports no echo cancellation, only a tap on the orb interrupts, and the screen
  says so.
- **Nothing is lost at the start.** Sound from just before speech is confirmed (up to 2.4 s
  plus 0.3 s) is kept in memory and becomes the beginning of the recording.
- **Until it is known what was said,** the answer is paused, not dropped: after a cough or
  “mm-hmm” it continues. “Stop”, “wait” and “abeg wait” end it.
- **A cancelled turn is dead.** Its requests are aborted, and a late reply is neither shown
  nor spoken (`mayGoOn` in `voiceSession.ts`, checked after every wait).
- The first 0.9 s that InfoTrust speaks in a conversation cannot be interrupted by voice: the
  detector does not know the phone's echo yet. A tap works.

Code: `conversationMic.ts` and `conversation.worklet.js` (microphone), `speechDetector.ts`
(speech or not), `voiceSession.ts` (the conversation), `voiceCommands.ts` (short commands),
`voiceLanguage.ts` (which language). None of it needs a browser to be tested except the first
two. Results: [VOICE_SIMULATION_REPORT.md](VOICE_SIMULATION_REPORT.md).

### Languages

People may ask in English, Pidgin, Hausa, Yoruba or Igbo. **Only English is spoken aloud by default.**
Each language's voice has its own switch (`VOICE_SPEAK_*`, see section 5). When a voice is off,
the question is still listened to, and the answer is given in writing in that language, on the voice screen.

**The goal is all five languages, in search and by voice.** On the live site a Nigerian language stays silent, whatever its
switch says, until its five prepared questions have passed with at least three real speakers and without one wrong answer
(`backend/app/modules/ai/voice_trials.py`; how to test: [PHONE_TEST.md](PHONE_TEST.md)). **None has passed so far.**

The voice screen has no language buttons. The first tap makes InfoTrust say: “Hi, I'm InfoTrust. Which language would
you like to speak?”

- **No greeting and no confirmation names a language,** in any language. On a phone that hears
  itself, InfoTrust's own “Pidgin” cannot be told from a person's.
- **The list of languages is read out only when asked for** (“What languages do you speak?”), or
  after 6 seconds of silence, once. The microphone is closed for as long as the list lasts, and
  then opens again. A tap skips the list.
- **InfoTrust does not guess.** If it is unclear which language someone wants, it asks again; the
  next time it reads out the list. A longer question in no clear language is kept, and answered
  as soon as the language is known.

After that:

- each question is answered in the language it was spoken in. Nothing is locked: a later clear
  sentence in another language switches;
- “Speak Yoruba”, “Make we talk Pidgin” or just “Hausa” switches at once. InfoTrust confirms
  in that language, without naming it. Said in the middle of an answer, that answer is given again in it;
- one to three unclear words, names, places and numbers (“Lagos”, “INEC”, “okay”) never
  switch. In a mixed sentence the main language counts;
- the first recording is sent without a language. Once the person has asked for one, or clearly
  speaks one, the speech service is told to expect it (`language_code`) and that the other four
  may be spoken too (`secondary_language_codes`, scribe_v3 only). That is a hint and nothing
  more: `app/modules/ai/spoken_language.py` reads the words and has the last say, so a clear
  sentence in another language still switches. A single place name never sets the hint;
- **what was not understood is never answered.** In a trial on 2026-12-27 spoken Yoruba came back
  as Dutch and as Hebrew, and InfoTrust replied that it only helps with election questions. If
  the words are none of the five languages, the same recording is now listened to once more with
  a better hint. If that does not help either, InfoTrust says “Sorry, I didn't hear you well.
  Could you ask me once more?” in the language of the conversation. Those words are not kept
  as an earlier question. `/voice/transcribe` reports it as `"understood": false`;
- the topic is kept across a switch.

In typed search the language is still asked for, but only when it cannot be detected.

**One speech company.** Since 2026-12-29 ElevenLabs is the only service that hears and speaks for InfoTrust. There is no other service behind
it: without `ELEVENLABS_API_KEY`, or when ElevenLabs does not answer, voice says so and offers typing. Google finds and translates answers; it
never gets the recording of a spoken question.

| Language | Heard by | Spoken by |
|---|---|---|
| English | ElevenLabs Scribe | ElevenLabs `ELEVENLABS_TTS_MODEL` |
| Pidgin | the same | Approved native recordings. ElevenLabs (`ELEVENLABS_TTS_MODEL`, an English voice) only after a native speaker has approved it |
| Hausa, Yoruba | the same | Approved native recordings. ElevenLabs (`ELEVENLABS_NIGERIAN_TTS_MODEL`) only after a native speaker has approved it |
| Igbo | the same | **Approved native recordings only. Never a computer voice:** the code refuses before anything is sent |

Everything else is shown in writing.

ElevenLabs v3 is told which language it is reading (`language_code`) for Hausa only. Its documentation
lists Yoruba too, but on 2026-12-27 the live service answered `yo` with HTTP 400, "Model 'eleven_v3' does
not support language_code 'yo'", and then nothing is spoken. The setting is never sent with
`eleven_multilingual_v2`, which does not support it.

- The search is unchanged: the question is translated for retrieval, the English answer is
  checked, and only then translated. If the translation fails a check (numbers, names,
  negation) or a safety note has no wording in that language, the **English** answer is
  given, never a mixed or shortened one (`app/modules/ai/local_answer.py`).
- The wording around answers is in `app/modules/ai/local_phrases.py`. **It has not been
  read by native speakers.** Neither has the speech been approved: Hausa and Igbo failed
  a round-trip check on 2026-12-11 with the earlier set-up.

Before release, for each language: run `python scripts/voice_roundtrip.py <code> --keep out/`,
have a native speaker listen to the audio, read the phrases, and ask ten real questions
that include a date, a number and a "not". Only then turn its voice on.

**Prepared answers.** For five common questions a text written beforehand can replace the computer translation. It
is used only after a native speaker's approval has been entered, and the approval ends by itself when the text or its INEC
page changes. **None is approved yet**, so none is used: [VOICE_PREPARED_ANSWERS.md](VOICE_PREPARED_ANSWERS.md).

**What happens to a spoken question in Pidgin, Hausa, Yoruba or Igbo** (`app/modules/ai/question_match.py`):

| What was heard | What InfoTrust does |
|---|---|
| One of the five prepared questions, letter for letter (tone marks, capitals and spaces do not count) | Answers |
| Nearly one of them: a few letters differ | Asks “Did you mean …?” in that language, and answers only after a yes. After a no it asks to repeat |
| Nearly, but with a “not” more or less, another election, a place or a number | Treats it as a different question: the usual checked answer |
| Another question | The usual checked answer. Spoken only if the computer voice of that language has passed (`VOICE_COMPUTER_LANGUAGES`), otherwise in writing |
| None of the five languages | Asks to repeat; the second time in a row it offers typing. It never guesses |

**Tapping instead of speaking.** Mishearing is likely in Hausa, Yoruba and Igbo, so the voice screen also shows the five questions as buttons, in the
language of the conversation (English until it is known). A tapped question is sent as words: no sound leaves the device and the microphone is not opened.
“Did you mean …?” has a Yes and a No to tap, in that language. The buttons are hidden while an answer is on the screen. The words for yes and no have not
been read by native speakers.

English keeps the behaviour it had. Its voice was left on by the owner; it has not had the test with three speakers either.

**Whose voice.** For a prepared answer, a “Did you mean …?” and a few fixed phrases (16 sentences in each language), a native
speaker's recording is played if there is one. It needs an approved text, a signed form for public use and an unchanged source, all
checked each time (`app/services/recordings.py`). Without a recording, a computer clip is played only if a native speaker approved that
very clip; in Igbo not even then. Otherwise the answer is shown in writing. No voice is cloned or imitated. Recordings and forms are kept in private
storage, never in git: [RECORDING_GUIDE.md](RECORDING_GUIDE.md).

### Microphone permission

- The microphone is requested **only from an explicit Start/click**, never on
  page load. Browsers show a permission prompt and a persistent recording
  indicator; a website cannot open the mic silently.
- It then stays open until voice is closed, “Stop listening” is pressed, or nobody has spoken
  for about 20 seconds; one tap opens it again. The screen says “Microphone open” or “Microphone off”. Sound is checked on the device; a recording is uploaded only after speech is
  confirmed or “Send now” is pressed. The recording is made
  smaller on the device first (`opus.ts`: Opus, about 28 KB for 10 seconds). A browser that
  cannot do this, or takes longer than 1.5 s, sends 16 kHz WAV, 320 KB for 10 seconds.
- `VoiceSession.start()` acquires `getUserMedia` **before** it awaits
  `/voice/status`. This is deliberate: Safari only honours the request while the
  click's transient activation is alive, and an awaited network call consumed it.
  The capability check happens after the stream exists.
- If voice is not configured, the stream is released immediately and the reason
  is shown; the permission grant remains for a later successful start.
- If the site was previously **denied**, the browser will not prompt again. The
  dialog checks the Permissions API and tells the citizen to allow the microphone
  in the browser's site settings, then reload.
- “Hey InfoTrust” is a wake phrase *inside* the open voice interface. The microphone
  is used while voice is closed only if the person turns on *Hands-free*, and then only
  on the device, while the page is visible.

## 3. ElevenLabs integration

One mode is shipped in the browser today; a second exists only as a backend endpoint:

1. **Pipeline (default and the mode the browser uses; needs only `ELEVENLABS_API_KEY`)** — the browser records
   one turn, the speech provider transcribes it, InfoTrust's existing grounded QA answers, and the validated answer is
   synthesised and played. The server orchestrates the conversation; there is no dashboard setup and no model knowledge
   in the voice.
2. **Conversational AI agent (backend only; `ELEVENLABS_AGENT_ID`)** — `POST /voice/agent-session` can mint a short-lived
   signed WebSocket URL and the agent can call the RAG tool below. **The shipped browser orb does not open this session**
   (`getVoiceAgentSession` has no caller), so this mode is not exercised end-to-end and must not be described as a
   working frontend feature. It is documented here for an operator who chooses to build that client.

| Call | Endpoint | Notes |
|---|---|---|
| Speech out | `POST /v1/text-to-speech/{voice_id}?output_format=pcm_24000` | Raw 16-bit LE PCM at 24 kHz; wrapped into WAV by the backend and bound to the answer's HMAC `speech_token`. `enable_logging=false` is sent only when `ELEVENLABS_ZERO_RETENTION=true` (enterprise). |
| Speech in | `POST /v1/speech-to-text` | Multipart, `model_id=scribe_v3`, `tag_audio_events=false`; `enable_logging=false` only with `ELEVENLABS_ZERO_RETENTION=true`. The provider's language code is mapped to the app's codes. |
| Agent session | `GET /v1/convai/conversation/get-signed-url?agent_id=…` | Server-side key; the browser never sees it. Response is `wss://…`. |
| Agent RAG tool | `POST /api/v1/voice/agent/rag` | Called by the ElevenLabs agent, authenticated with `X-InfoTrust-Agent-Secret`. |

### Agent setup (ElevenLabs dashboard)

1. Create an agent whose system prompt says: *answer only from the
   `lookup_answer` tool; never invent electoral facts; never declare results;
   read the returned `answer` verbatim and do not read URLs aloud.*
2. Add a **webhook tool** named `lookup_answer`:
   - URL `https://api.infotrust.ng/api/v1/voice/agent/rag`
   - method `POST`, content type `application/json`
   - header `X-InfoTrust-Agent-Secret: <VOICE_AGENT_TOOL_SECRET>`
   - body schema `{ "query": {"type":"string","description":"the citizen's question"} }`
   - response filter allowing `answer`, `outcome`, `sources[].publisher`, `sources[].url`.
3. Set `ELEVENLABS_AGENT_ID` and `VOICE_AGENT_TOOL_SECRET` in the Render
   environment and redeploy the API.

The tool closes with `403 VOICE_AGENT_TOOL_CLOSED` when no secret is configured,
so the deployment can never become an unauthenticated model proxy.

## 4. Grounded RAG contract

Both modes call the same code path as typed questions
(`app.api.v1.qa.answer_for_voice` → `_answer_question`): approved evidence only,
temporal/jurisdiction gates, policy routing to `REVIEW_REQUIRED`, citations.
Voice adds two constraints:

- only `speech.text` is synthesised, and `/voice/speak` refuses text whose HMAC token
  does not match. For a spoken question it is a short script that code builds from the
  validated sentences (`app/modules/ai/spoken_answer.py`): it names the source once and
  leaves out retrieval and publication dates, which stay on screen. Replaced, withdrawn
  or doubtful evidence and serious topics are still mentioned aloud. “Listen” on a typed
  answer reads everything that is shown;
- the answer is never generated by ElevenLabs, and the agent tool returns only
  the backend's answer plus publisher/URL citations.

### Conversation memory

The browser keeps the last three questions (not the answers) while the voice screen is
open and sends them as `earlier_questions`, with `asked_back` when InfoTrust asked a
question such as “Which place?”. `app/modules/ai/follow_up.py` decides whether the new
words lean on them. If so, the model proposes one whole question, and code accepts it
only if every meaningful word was said by the person and nothing just said was lost.
The whole question then goes through normal search, checks and answer reuse, and is
returned as `understood_as`, which the browser remembers but does not show. If completion fails or is doubtful, the
words are taken as heard. Earlier questions are never evidence, and the API does not
store or log them. When trace text is enabled, the completed question is recorded like
any other question. Follow-ups work in and across all five languages: “When is the
presidential election?”, then “Governorship nko?”. The words that mark a follow-up in Pidgin,
Hausa, Yoruba and Igbo **have not been checked by native speakers.**

“Repeat that”, “thank you” and “stop” are handled in the browser without a search.
“Thank you” is answered aloud. That wording is fixed and signed by the API
(`replies.thanks` in `/voice/status`), so `/voice/speak` still refuses any other text. If
it cannot be spoken, it is shown and listening continues.

### Delay

In the paid trial of 2026-12-27 a reply took 7 to 22 seconds. Usual times: hearing 0.7 s, one
text step 2 to 3 s (there are up to three: understand, answer, translate), speech about 4 s.
In both Igbo questions half of the time or more was one unusually slow reply of a speech
service: 11.3 s to hear one question, 12.0 s to speak one answer. Four of 18 text requests were
answered “503, busy”, and the next request worked.

What the server does about it (`app/modules/ai/providers/promptly.py`):

- **one quick second try** after a “busy” reply, 0.2 s later. There are never more than two
  requests for one step, and a refused key, a used-up plan or a limit is never tried again;
- **a second request beside a slow one:** after 2 s for hearing and 5 s for a text step or
  speech. The first good reply is used. Both may be charged, so this costs a little more on the
  few slow ones;
- **side by side:** the question is translated while it is being understood, and all sentences
  of an answer are translated at the same time;
- **open connections are kept** for a minute (`connections.py`);
- **reuse:** other wordings of “when is this national election” share one checked answer
  (`same_question_key`). The approved sources are searched again each time, and another source,
  date or election is another answer. A translated answer sentence that passed the checks on
  numbers, names and negation is kept in memory for a day (`kept_translations.py`). Questions are
  not kept there. An English answer given because a translation failed is no longer kept.

Estimate, in seconds: the times measured in the trial, drawn at random, through the old and the new
code with stand-in services. It rests on 43 real calls and is **not** a measurement of the live
services.

| | Nobody asked it before: typical | 9 in 10 are under | A date somebody already asked in this language: typical |
|---|---|---|---|
| English | 8.9 → 9.6 (no real change) | 25.4 → 18.3 | 6.7 → 4.6 |
| Pidgin | 18.6 → 13.6 | 33.4 → 20.3 | 11.7 → 7.9 |
| Hausa | 17.9 → 16.8 | 25.0 → 22.1 | 11.0 → 5.0 |
| Yoruba | 18.0 → 17.4 | 25.0 → 21.4 | 13.1 → 5.9 |
| Igbo | 18.2 → 16.5 | 29.9 → 21.8 | 11.1 → 5.8 |

**The aim of 6 seconds is met only for a date that was asked before, and not in Pidgin.** A new
question still needs three text steps and then the whole recording. Two things would shorten it,
and both need a decision: playing the speech while it is still being made (it can then no longer be
checked for length before it is heard), or preparing the answers to common questions beforehand.

### Reusing spoken audio

Speech costs voice credits on every call, so words that were already spoken are reused.

- **On the server**, `/voice/speak` keeps the audio it made in memory
  (`app/services/speech_cache.py`). The same words in the same language and voice are
  then played without calling ElevenLabs again, and without waiting for a provider slot.
  The cache covers the reply to “thank you” and popular answers. A copy is still served
  only for a request with a valid speech token for exactly that text, and audio that
  failed the length check is never kept. When the evidence changes an answer, its words
  change, so old audio is never reused for it. The cache is per process, emptied on each
  deploy or restart, and bounded by `VOICE_AUDIO_CACHE_MB` and
  `VOICE_AUDIO_CACHE_SECONDS`. The response header `X-Speech-Reused: true` shows a reuse.
- **In the browser**, the voice keeps the audio of its last four replies, so “repeat
  that” and a second “thank you” play without fetching anything. Closing voice forgets
  them.

## 5. Configuration

| Variable | Purpose |
|---|---|
| `VOICE_SPEAK_ENGLISH` | Speak English answers aloud. Default `true`. |
| `VOICE_SPEAK_PIDGIN`, `VOICE_SPEAK_HAUSA`, `VOICE_SPEAK_YORUBA`, `VOICE_SPEAK_IGBO` | The same for each other language. Default `false`: answered in writing. In production each also needs a passed test with three real speakers. They replace `VOICE_SPEECH_LANGUAGES`, which is no longer read. |
| `VOICE_COMPUTER_LANGUAGES` | Languages in which the computer voice may speak answers that nobody checked beforehand. Default `en`. Add `pcm`, `ha` or `yo` only after a native speaker has approved that voice. `ig` is refused. |
| `ELEVENLABS_API_KEY` | Enables voice, hearing and speaking. Empty = the orb reports unavailable; no other service takes over. |
| `ELEVENLABS_VOICE_ID` | Voice used for answers. Free-tier keys cannot use library voices. |
| `ELEVENLABS_TTS_MODEL` | Default `eleven_multilingual_v2`. |
| `ELEVENLABS_STT_MODEL` | Default `scribe_v3`. |
| `ELEVENLABS_ZERO_RETENTION` | Enterprise-only Zero Retention Mode. Default `false`; see *Provider data retention* below. |
| `ELEVENLABS_AGENT_ID` | Optional ConvAI agent; empty = pipeline mode. |
| `VOICE_AGENT_TOOL_SECRET` | Required for the agent RAG tool; empty closes it. |
| `SPITCH_API_KEY` | A second speech service, **switched off**. A key alone changes nothing. |
| `SPITCH_HEARS`, `SPITCH_SPEAKS` | The languages Spitch may hear and speak, such as `ha,yo,ig`. Default empty: off. |
| `SPITCH_VOICES` | Its voice for each language. Default `pcm=boma,ha=amina,yo=sade,ig=ngozi`. Nobody has listened to them yet. |
| `SPITCH_PIDGIN_CODE` | The language code sent for Pidgin. Default `pcm`, the ISO 639 code; not confirmed by Spitch. |
| `VOICE_WAKE_PHRASE` | Default `hey infotrust`. |
| `VOICE_AUDIO_CACHE_MB` | Memory for reused spoken audio, per process. Default `32`; `0` turns reuse off. |
| `VOICE_AUDIO_CACHE_SECONDS` | How long spoken audio is reused. Default `86400` (one day). |

### Key terms (not used)

Scribe can be given a list of words to expect, such as INEC, PVC and BVAS (`keyterms`). It costs extra: ElevenLabs' price page says $0.05 an hour on top of
$0.20 (read on 2026-12-29). That is about $0.07 more for 1,000 questions of five seconds. The site does not use it. `scripts/voice_hearing.py --key-terms` can try it on
speakers' recordings, after the owner has agreed to the cost.

### Spitch (switched off, not part of the submission)

[Spitch](https://spitch.app) can hear and speak Pidgin, Hausa, Yoruba and Igbo. The code stays, tested with stand-ins only, but is off: ElevenLabs is the only
speech service. One private test of its hearing in Hausa, Yoruba and Igbo is prepared (`scripts/voice_hearing.py --computer --spitch`), with its free credit only.
If it were ever switched on:

- **It is always told the language**, because it is only used when the language is known: the one the person asked for or is speaking. If it
  is not known, the usual service listens first and names it. Without a language Spitch is not called.
- It gets a list of special words: INEC, PVC, BVAS and election words in that language.
- What it heard counts only if it is one of the five prepared questions or clearly the expected language. Otherwise the usual service listens
  to the same recording. If Spitch is busy, refuses or takes more than 8 seconds, the usual service hears or speaks instead.
- All other checks stay the same: source, dates, numbers, "not", and the switch for each language's voice.

What its official pages say (read on 2026-12-29):

| | |
|---|---|
| Price | Hearing $0.0252 a minute, speaking $0.084 a minute; $1 free credit |
| Limits at first | 3 requests at once; 180 seconds of sound a minute each for hearing and speaking, for the whole account |
| Pidgin | Four Pidgin voices are listed. **No page gives the code for Pidgin or says that it can be heard.** Ask Spitch |
| Data | Processed in the United States. Not used for training unless the account agrees. Request logs are kept 30 days. **How long a recording sent for hearing is kept is not stated.** InfoTrust asks it not to keep the speech it makes |
| Public use | The terms (section 10) forbid commercial use, "including but not limited to display, distribution, performance", **unless expressly authorised. Get their written permission before the public or the judges hear it** |

### What is sent to which company

| What | To whom |
|---|---|
| A recording of a question | ElevenLabs, sometimes twice: once more with a better language hint if it was not understood. Nothing if a question is tapped |
| The words of a typed or spoken question, and the answer to be translated | Google (Gemini). English questions may go to Groq as a backup if it is set up |
| The text of an answer that a computer voice reads out | ElevenLabs. Nothing for a native speaker's recording or a written answer |

**A free Google account is not suitable for the public.** Google's terms (23 March 2026) say that content sent to its unpaid services is
used to improve Google's products, that people may read it, and that sensitive or personal information must not be sent. With a paid
account it is not used for that. A free account also allows only 15 requests a minute for a model, which is about three questions. The key in the
development environment was on a free account on 2026-12-29. Check the live one in Google AI Studio, under the project's billing.

### Provider data retention

**Switch off training first.** ElevenLabs' terms allow it to use what is sent, voices included, to improve its services unless the account says no. The switch is in the
account under *Terms and Privacy*, *Data use*. Do this before the public or the native speakers are heard. The free plan is for non-commercial use only.

By default ElevenLabs keeps request history for TTS and STT; its Zero Retention
Mode docs say "Customers by default have history preservation enabled", and that
generations deleted through the API may still leave data in "debugging and
moderation logs", with database backups kept for up to 30 days. InfoTrust does
not delete ElevenLabs history automatically.

`enable_logging=false` (Zero Retention Mode) "may only be used by enterprise
customers", so it is sent only when `ELEVENLABS_ZERO_RETENTION=true`. With the
default `false`, voice audio, transcripts and spoken answer text are retained
under the account's default ElevenLabs settings. Do not describe a deployment as
zero-retention unless the account is entitled to it and the flag is on.

### “Voice is unavailable — online service required”

That text is the generic fallback, so check the capability endpoint first:

```bash
curl -s https://api.infotrust.ng/api/v1/voice/status
```

- `available:false` → the backend has no usable provider key; set
  `ELEVENLABS_API_KEY` on the API service and redeploy.
- `available:true` but a turn returns `VOICE_FORBIDDEN` → ElevenLabs refused the
  request with 402/403. The API logs a `voice.provider.rejected` event with the
  HTTP status, ElevenLabs' short `provider_status` code and whether zero
  retention was requested (no audio, text or key). Use that code to tell a
  restricted key (missing Text-to-Speech/Speech-to-Text scope), a voice the plan
  may not use, and a zero-retention request on a non-enterprise account apart.
  Citizens see a neutral message and are offered typing instead.
- `VOICE_NOT_CONFIGURED` with `available:false` is not a microphone problem: no
  audio is sent anywhere until a provider exists.

A separate `QA_NOT_CONFIGURED` means voice can transcribe/speak but the grounded
answer model is missing; see [DEPLOYMENT.md](DEPLOYMENT.md) §2.2.

## 6. Verification

```bash
# Backend (from backend/)
pytest tests/unit/test_elevenlabs_voice.py tests/unit/test_voice_online.py \
       tests/api/test_qa_api.py tests/api/test_qa_language_translation.py -q

# Frontend (from frontend/)
npm run build && npm run lint && node --test tests/voice_session.test.mjs tests/speech_detector.test.mjs
npm run test:voice-simulation                      # 240 whole conversations, no keys needed
npx playwright test --project=chromium e2e/voice-conversation.spec.ts e2e/voice-wave.spec.ts
```

Results on 2026-12-13: 62 backend tests passed (voice, ElevenLabs transport,
QA capability/auth config); 8 new voice-session tests passed; the full frontend
production build and lint pass (0 errors). The complete backend and frontend
suites were also run and are reported in the pull request.

## 7. Known limitations

- **Hands-free is opt-in and demo-grade.** It listens on the device only (no paid
  speech stream), misses about 1 in 4 wakes, works only while the page is on screen, and
  the licence of the two openWakeWord feature models must be confirmed before a public
  launch. The orb, the Talk button and `V` remain the main way in.
- **Interruption has only been tested with synthetic voices and simulated echo.** Real phones,
  loudspeakers, rooms and coughs differ. Try it on the phones people actually use.
- **Browsers without AudioWorklet get no voice.** Typing still works.
- **The live speech services were tried with 43 calls only** (2026-12-27, computer-made voices).
  Hausa was partly misheard and Yoruba was taken for other languages. The language settings
  made since then have not been tried on the live services. 402/403 are classified as
  `VOICE_FORBIDDEN` rather than a generic failure.
- **Agent mode is untested against a real agent**; pipeline mode is the supported
  default.
