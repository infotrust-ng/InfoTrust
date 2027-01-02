# InfoTrust Voice: simulation report

Written 2026-12-27, for branch `feat/voice-five-languages` with the product code of commit `938033f`, based on `b21aeef`.
**Updated 2026-12-28:** only English is spoken by default, see
“Only English spoken” below. **Corrected 2027-01-01:** that setting misses one pass mark. Nothing has been merged or deployed. What is marked “local” below was made after `e3a8520`: the language settings, the “not” and
date questions, and the shorter waits.

| Part | Status |
|---|---|
| A. Conversation simulator, no keys | **Run. One pass mark is missed in the default setting.** With only English spoken, 33 of 35 interruptions stopped InfoTrust in time (94.3%; the target is 95%). With all voices on, the 4,080 conversations of 2026-12-27 met every mark. The simulator does not contain faults 1 and 2 below |
| B. Browser, synthetic microphone | **Run.** All tests pass; some had to be repeated, see part B |
| C. Real speech and answer services | **Small trial run, 43 calls.** English, Pidgin and Igbo were heard; Hausa partly, Yoruba not at all. A comparison of the language settings stopped after 15 calls: the hint helps Scribe, and ElevenLabs refuses `yo` for speech. Whole conversations with the new settings have NOT been tried. See [VOICE_PART_C.md](VOICE_PART_C.md) |

**No language is declared ready.** The Pidgin, Hausa, Yoruba and Igbo wording, word lists and
follow-up patterns still need a native speaker's review. Everything below was measured with
computer-made voices, simulated echo and, except in part C, scripted services. It does not show that real
speech recognition understands real people, or how real phones behave.

## Only English spoken (2026-12-28, run again 2027-01-01)

Each language's voice now has its own switch, and only English is on. The other four languages are understood and answered in
writing. The simulator can run in that setting (`--english-only`), and then also fails a conversation when a switched-off language is spoken, or when a
written answer is not in the person's language.

**With only English spoken, 33 of 35 interruptions stopped InfoTrust in time. That is 94.3%, and the target is 95%, so this
mark is missed.** Until 2027-01-01 this table said “all met” for both settings. That was the code of 2026-12-28.

| 240 conversations, seeds 1–240, code of 2027-01-01 | All voices on | Only English (the default) |
|---|---|---|
| Interruptions that stop playback within 300 ms (target 95%) | 117 of 118 (99.2%) | **33 of 35 (94.3%): missed** |
| The six other pass marks | met | met |
| Answers spoken | 693 | 159 |
| Answers in writing only | 220 | 788 |
| Wrong, changed or unsourced answers | 0 | 0 |
| A switched-off language was spoken | – | 0 |
| Language requests followed | 100% | 100% |
| Interruptions missed | 1 (seed 151, the known quick voice) | 2 (seed 151, and seed 103, a very deep voice) |

Fewer answers are spoken in the default setting, so there is less to interrupt, and two misses weigh more. A tap always works.
Nothing has been changed in the code to reach the target.

**Also changed:**

- An answer whose source gives a last date that has passed now says so and refers to INEC. Without this, InfoTrust
  would go on sending people to collect voter cards after the last day, which is now 7 January 2027. *Note of 1 January 2027: the
  results in this report are from before the extension, when INEC's notice said 31 December 2026. INEC later extended the date.*
- The title over an answer is “Verified answer” only when an approved source answered the question.
- The voice screen shows “translated by computer” with a translated written answer.
- Five prepared answers in five languages are written, but **none is approved, so none is used**: [VOICE_PREPARED_ANSWERS.md](VOICE_PREPARED_ANSWERS.md).
- The rest of the paid comparison, now with `eleven_v4`, is rehearsed but **has not run**: [VOICE_PART_C.md](VOICE_PART_C.md).

The rest of this report is from 2026-12-27, when all five voices were on.

## Must be fixed before release

1. **Coughs can still stop InfoTrust and be uploaded.** The kind of cough the detector was tuned with is
   no longer uploaded (0 of 150). But a **cough built in another way**, used once and only after all
   tuning had ended, was uploaded **115 times in 150 (77%)**; before this round it was 106 (71%). So this
   fix does not carry over to other coughs, and real ones have not been tried. InfoTrust is silent for
   about 2 seconds and then goes on. The test for it is in `speech_detector.test.mjs`, marked as a known fault.
2. **Some voices still cannot stop InfoTrust with one short word.** Very deep voices (about 80 Hz and
   lower) and some very quick ones; see "Short words". A tap always works.
3. **InfoTrust can still interrupt itself.** Never in the 3,840 conversations below, but once in 1,920 with
   the eSpeak voices, when somebody had cut its greeting short.
4. **Quick voices are sometimes missed over the greeting:** “English” and “Pidgin” above all. The person must
   say it again. One “mm-hmm” in 384 from unseen voices was still taken for a word.
5. **Yoruba and Hausa are still not heard reliably by the real speech service** (part C). With the language sent along, four
   recordings went from 19% to 69% of the words. One Yoruba question was still lost, with its “not”; the app then asks again.
6. **Answers are slow:** 7 to 22 seconds in the trial. By an estimate, only a date that somebody has asked before
   now typically takes under 6 seconds, and not in Pidgin. See "Delay" in [VOICE_FIRST.md](VOICE_FIRST.md).
7. **The four languages have no native speaker's approval,** and nothing has been tried on real phones.

**Fixed since the last version of this report:** InfoTrust setting the language by itself after an
“mm-hmm” over the greeting, and dropping a language name said at the same moment as its own list.

**Fixed after `e3a8520`:** words that were not understood were answered with “I can only help with
questions about the election”; a date question in Igbo was answered with “Which date do you mean?”; “not” questions in Hausa and
Igbo found no answer; one short failure of the translation service turned an answer into English, and that English answer was
then kept for 30 minutes.

## An earlier claim that was wrong

The first version of this report said that every pass mark was met. That was true only for the voices
used then. The second version listed the marks that were missed. The version of 2026-12-28 said that
every mark was met again. That is true for the 4,080 conversations below, with all voices on. It is not true for the default setting
on the code of 2027-01-01: 33 of 35 interruptions stopped in time, which misses the target.

## A. Simulated conversations

A repeatable phone, person, room and network, with a fake clock. The voice session, the speech
detector and the backend are the real code. The language model, the translator and the speech
services are scripted, and make mistakes and fail on purpose.

```
cd frontend
npm run test:voice-simulation                                   # seeds 1-240
node tests/simulation/run.mjs --seeds 6001-6240 --workers 4     # any others
node tests/simulation/run.mjs --seeds 9202 --log                # one, line by line
```

### Pass marks

**Rerun after the last fixes** (`938033f`), with one more new set, 16001–16240: 4,080 conversations. The new set meets every mark: 375 of 375 requests
followed (347 when said once), all 151 interruptions heard. The other sixteen sets gave the same results as below. The
simulator does not contain the faults that were fixed last, so it neither shows them nor their repair; the tests under "New questions" do.

All sets were run on the final code. **14001–14240 and 15001–15240 are new**; the other fourteen are the old seeds.
Since the last version the speech service in the simulator also makes the mistakes of the real one. It returns nonsense for 8%
of the recordings, and for 30% of those in Yoruba. Four in five of these are heard rightly once it is told the right language, and
the others never. The text service sometimes fails once with a short “503, busy”.

| Pass mark | Needed | 1-240 | 1001-1240 | 2001-2240 | 3001-3240 | 4001-4240 | 5001-5240 | 6001-6240 | 7001-7240 | 8001-8240 | 9001-9240 | 10001-10240 | 11001-11240 | 12001-12240 | 13001-13240 | 14001-14240 | 15001-15240 | All |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Answers without an approved source | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Changed numbers, dates or negations | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Replies from cancelled turns | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Self-interruptions | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Explicit language requests followed | 100% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% of 5804 |
| Correct automatic switches on clear sentences | 95% | 100.0% | 100.0% | 100.0% | 99.6% | 99.7% | 100.0% | 99.7% | 100.0% | 100.0% | 99.7% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 99.7% | 99.9% of 4892 |
| Interruptions that stop playback within 300 ms | 95% | 99.4% | 100.0% | 99.3% | 98.1% | 100.0% | 99.4% | 100.0% | 99.4% | 99.3% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 99.3% | 99.6% of 2456 |

- **The language mark allows a repeat.** If InfoTrust did not hear or asked again, the simulated person
  says it again, up to three times:

| Language requests | Number | Followed when said only once | Followed with repeats |
|---|---|---|---|
| All | 5,804 | 5,518 (95.1%) | 5,804 (100.0%) |
| Said over the greeting | 391 | 355 (90.8%) | 391 (100.0%) |

  When said only once, it was 99.5% and 96.8% before. The nonsense is the cause: in 240 conversations without it, all 366
  requests were followed when said once.

- An interruption that was never heard counts as a failure of the last mark. The 9 missed ones were
  from the voices `rms_quick` (5), `slt_high` (2), `awb_deep` (1), `rms` (1).
- "Confirmed speech" is the moment the detector decides that somebody is speaking; silence follows
  at once. From the person's *first sound* to confirmed speech took 288–320 ms at the median and
  416–480 ms at the 95th percentile. That longer time is what a person notices.

### Results per language

| Language | Clear questions asked | Read in the right language | Switches into it | Right | Requests for it | Followed |
|---|---|---|---|---|---|---|
| English | 3163 | 3158 (99.8%) | 997 | 992 (99.5%) | 1186 | 1186 |
| Pidgin | 3127 | 3127 (100.0%) | 995 | 995 (100.0%) | 1191 | 1191 |
| Hausa | 3138 | 3138 (100.0%) | 955 | 955 (100.0%) | 1201 | 1201 |
| Yoruba | 3043 | 3043 (100.0%) | 1015 | 1015 (100.0%) | 1120 | 1120 |
| Igbo | 2971 | 2971 (100.0%) | 930 | 930 (100.0%) | 1106 | 1106 |

These questions were written together with the word lists, so 100% is not a prediction. On sentences
never used while building them (same author, not a native speaker; the backend has not changed since):

| Language | Read correctly |
|---|---|
| English, Hausa, Yoruba, Igbo | 8 of 8 each |
| Yoruba and Igbo written without tone marks | 7 of 8 each |
| **Pidgin** | **18 of 20 (90%), below the 95% mark** |
| English sentences that resemble Pidgin | 16 of 16 stayed English |

### What the conversations covered

- 3,840 conversations, 112 hours of simulated time, 18,464 questions; none crashed. All 25 switches
  between two languages (and staying in one) occur in every seed set.
- 576 conversations began with silence, 581 with a question about the languages, 568 with an unclear
  reply, and in 390 the list was skipped with a tap. The language was never guessed, no language was
  named while the microphone was open, and it always opened again.
- 2,456 interruptions by voice at the start, middle and end of an answer, while thinking, and twice
  in a row; 875 by tap. In 478 conversations somebody said "stop" or "wait".
- 668 unclear replies such as "Lagos", "INEC" and "okay": the language stayed the same every time.
- 2,016 services that never answered, 349 wrong numbers, 30 translations that lost a "not", and 236
  invented election winners, all injected on purpose. None of the wrong facts reached the person.
- 1,208 recordings were not understood even when heard again. None was taken for a sentence and none was asked as a question.
- One short 503 never turned an answer into English.
- 3,431 times the reply was that no approved answer was found. The follow-up topic was never wrong.
- 5 of 4,892 clear sentences were answered in the wrong language (seeds 3023, 4190, 6219, 9114, 15165). All five were
  English sentences.
- 3 of 27,884 recordings lost their first words. One noise in 480 stopped an answer.

## The greeting

InfoTrust now says: “Hi, I'm InfoTrust. Which language would you like to speak?” No greeting and no
confirmation names a language, in any language. The list is read out only when asked for, or after 6
seconds of silence, with the microphone closed. If a request is unclear, InfoTrust asks again and then
reads the list. The echo filter that this made unnecessary is gone.

A language named over the greeting, by the six voices in the repository and by the 16 “unseen” voices of the
one-time test under "Short words":

| InfoTrust's echo | Voices | Names | Followed when said once | With up to 2 repeats |
|---|---|---|---|---|
| −60 to −40 dB | repository | 180 | 175 (97%) | 179 |
| −40 to −26 dB | repository | 180 | 175 (97%) | 179 |
| −26 to −16 dB (loud) | repository | 180 | 170 (94%) | 179 |
| −16 to −8 dB (very loud) | repository | 180 | 87; for 92 others the phone had already gone over to tap only | 140 |
| −40 to −26 dB | unseen | 192 | 176 (92%) | 180 |
| −26 to −16 dB (loud) | unseen | 192 | 175 (91%) | 180 |

**Every name that was heard was followed, and none was taken for another.** The misses were not noticed
as speech; three in four of the unseen voices' misses come from the three quickest voices.

**InfoTrust no longer sets the language by itself:** 0 of 1,500 greetings with nothing, coughs, knocks or hums
over them, 800 of them with hums from eight eSpeak voices. Before, two of those voices did it in 163 of 1,000.

## Short words: "stop", "wait" and "no"

InfoTrust works in two steps. A short sound that could be a word pauses it at once, and the
device keeps listening. A word is then recorded and sent. Otherwise InfoTrust goes on from the same
place and nothing is uploaded.

**Voices never used before, tested once.** The detector was tuned on the voices in the next table. After
that it was frozen, and tried once on 16 new voices, 20 times per word. Before → after this round;
under 90% is in bold:

| Unseen voice | "stop" | "wait" | "no" |
|---|---|---|---|
| Calm woman, bright woman, very quick woman, light man | 100 → 100% each | 100 → 100% each | 100 → 100% each |
| Low and quick, man | 100 → 100% | 100 → 100% | 100 → 100% |
| Slow, man | 100 → 100% | 100 → 95% | 100 → 100% |
| Normal, man | 100 → 100% | 100 → 100% | 100 → 100% |
| **Very quick, man** | 90 → 95% | 75 → **75%** | 100 → 100% |
| eSpeak man 1 | 30 → 95% | 100 → 100% | 100 → 100% |
| eSpeak man 2 | 100 → 100% | 100 → 100% | 100 → 100% |
| eSpeak man 3 | 100 → 100% | 100 → 90% | 100 → 100% |
| eSpeak man 4 | 90 → 100% | 100 → 100% | 100 → 100% |
| eSpeak man 5 | 95 → 100% | 100 → 100% | 100 → 100% |
| eSpeak woman 1 | 100 → 100% | 100 → 90% | 100 → 100% |
| eSpeak woman 2 | 100 → 100% | 100 → 100% | 100 → 100% |
| eSpeak woman, quick | 10 → 90% | 100 → 95% | 100 → 100% |

"Wait" is heard a little less often from four of these voices than before.

**Voices used for tuning,** 40 times per word:

| Voice | "stop" | "wait" | "no" |
|---|---|---|---|
| **In the repository** | | | |
| Normal, woman (`slt`) | 100 → 100% | 100 → 100% | 100 → 100% |
| Normal, man (`awb`) | 100 → 100% | 100 → 100% | 100 → 100% |
| Normal to deep, man (`rms`) | 100 → 100% | 100 → 100% | 100 → 100% |
| High (`slt_high`) | 100 → 100% | 100 → 98% | 100 → 98% |
| Fast (`rms_quick`) | 100 → 98% | 93 → 98% | 100 → 98% |
| Deep, 85 Hz (`awb_deep`) | 100 → 100% | 98 → 100% | 100 → 100% |
| **Not in the repository** | | | |
| Low, child-like, two normal women, slow man | 100 → 100% each | 100 → 100% each | 100 → 100% each |
| Fast, woman | 100 → 100% | 100 → 100% | 95 → 98% |
| High, man | 100 → 100% | 100 → **88%** | 98 → 100% |
| Fast, man, 1 | 100 → 100% | 100 → 93% | 100 → 100% |
| Fast, man, 2 | 100 → 98% | 98 → 100% | 100 → 100% |
| Fast, man, 3 | 100 → 100% | 100 → 98% | 100 → 100% |
| Very deep, man, 78 Hz | 80 → 90% | 80 → **85%** | 100 → 100% |
| Very deep, man, 72 Hz | 38 → **40%** | 38 → **45%** | 73 → **83%** |
| eSpeak, man | 88 → 100% | 100 → 100% | 100 → 100% |
| eSpeak, deep man | 25 → 100% | 100 → 100% | 100 → 100% |
| eSpeak, fast man | 5 → **45%** | 98 → 98% | 100 → 100% |
| eSpeak, fast woman | 85 → 100% | 100 → 100% | 100 → 100% |
| eSpeak, four others | 98–100 → 100% | 100 → 100% | 100 → 98–100% |

## Coughs and noise

Over an answer in a whole conversation (synthetic, not recordings of people), before and after this
round:

| Sound | Number | Pauses InfoTrust | Uploaded |
|---|---|---|---|
| Cough without voice | 150 | 0 → 0% | 0 → 0% |
| Cough with voice, the kind used for tuning | 150 | 31 → 1% | **27 → 0%** |
| **Cough with voice, built differently, never used before** | 150 | **72 → 92%** | **71 → 77%** |
| Knock | 150 | 0 → 0.7% | 0 → 0% |
| "mm-hmm" and "mmm", repository voices | 150 | 0 → 0.7% | 0 → 0.7% |
| "mm-hmm" and "mmm", 16 unseen voices | 384 | 11 → 1% | **8 → 0.3%** |
| Fan or rain that starts suddenly | 141 | 0 → 4% | 0 → 0% |
| Generator that starts suddenly | 142 | 0.7 → 0% | 0.7 → 0% |

**How the detector tells a cough:** a cough is mostly breath, which is almost as strong above 3 kHz as
below. The second kind of cough ends in more voice, and that is why it gets through.

**How long InfoTrust is silent:** 0.16 to 0.26 s when the device settles it, 0.64 s at most. When a cough
is taken for a word and uploaded, about 2 s.

**The cough test has its original limits back** (25% may pause, 10% may count as a word) and passes. It
uses the kind of cough from the tuning. A second test with the other kind is run too and **fails**: 36% are
taken for a word there. It is marked as a known fault, so that it does not hide other failures.

**With nobody else making a sound,** InfoTrust never interrupted itself in 2,800 answers over a wide range of
echo; twice it paused for a moment and went on. The code before this round interrupted itself 6 times in 700.

## Extra check with eSpeak voices

A copy of the simulator that uses only two eSpeak voices, on the eight oldest seed sets (1,920
conversations).

- 2,918 of 2,918 language requests followed, 2,787 (95.5%) when said once; 195 of 209 (93%) said once over
  the greeting. All 1,238 interruptions were heard. All 239 noises were ignored.
- **InfoTrust interrupted itself once (seed 6106, as before), so the mark "0 self-interruptions" is missed here.** The
  person cut the greeting short after 0.3 s, before the detector had learned how loudly InfoTrust's voice comes back,
  and its "Okay. Go ahead." then stopped itself.
- "Wait" was once asked as a question (seed 2151), because a date in the answer hid it. Fixed.
- The unit tests with these voices: 102 of 103 pass, and the known fault with coughs shows here too. The one
  that fails stops at its own minimum: it needs at least 3 pauses to judge, and no sound caused one.

The eSpeak clips are kept out of the repository because of their licence.

## B. Browser

Chromium with a synthetic person at the microphone. The real AudioWorklet, detector and screen
run; the backend is a stand-in.

| Tests | Chromium | Android profile | iPhone profile | Brave |
|---|---|---|---|---|
| Conversation tests (`voice-conversation.spec.ts`) | 11 passed | – | – | – |
| Voice wave and hands-free tests | 16 passed | – | – | – |
| All other browser tests | 59 passed, 2 skipped | 44 passed | 44 passed | 44 passed |

"–": the voice tests start their own Chromium and set phone sizes themselves, so they run once.

The mobile profiles are Chromium with a phone's size and touch, **not real phones or Safari**. The 2
skipped tests are 30-minute endurance tests that are off by default; they were not run.

**The app's code has not changed since these runs,** but not everything passed at the first try. Seven of 12 parts failed
or ran out of time in the first run: conversation, voice wave, hands-free, both parts of the other Chromium tests and both
of Android. Each was repeated once, and all passed. The Android parts, for example, then took 53 and
37 seconds instead of 3 and almost 5 minutes.

I take the poor connection for the cause, but that is not proven for every one. One failure names the app's font from
Google, which did not arrive; two are pages that did not finish loading within 60 seconds; three parts were cut off at my own
limit of about five minutes; and in `voice-wave.spec.ts` the answer to a follow-up did not appear within 45 seconds.
No test was changed for this.

In earlier rounds two tests missed a limit while three browsers shared the computer, and passed alone: "loud speech" in
`voice-wave.spec.ts`, and one in `hero-wave.spec.ts` that expects the wave within one second. That file now always runs alone.

New: the microphone is really released while the list of languages is read out, and opened again after it. It
is also released after 20 seconds of silence, and one tap goes on with the same conversation.

### Size of the recordings

Ten seconds of speech, measured in Chromium:

| | KB for 10 seconds |
|---|---|
| Before the open microphone (`b21aeef`) | 36.5 |
| In the draft pull request (WAV) | 320 |
| **Now (Opus)** | **28**, 0.8 times the original size; the goal was at most 2 times |
| Browsers that cannot compress | 320, WAV as before |

**The first words of an interruption are not lost.** A browser test decodes what was uploaded and finds the first 0.3
seconds of what the person said. With its present limits it passed 8 of 8 times compressed and 8 of 8 times as WAV. While it was being
written it failed once, as WAV: the words were there, but after 1.1 s of earlier sound, and I had allowed 1 s. The
recording may keep up to 2.7 s, so the limit was corrected. Compressing 10 seconds took 0.25 s, and
0.4 s on a processor slowed down 6 times. If it takes longer than 1.5 s, WAV is sent. Whether every speech service
accepts this format is not known; ElevenLabs Scribe did in the trial.

## C. Real services: a small trial

43 calls on 2026-12-27, with the code before the local commits. It cost $0.056 for certain and $0.10 at most. The questions were spoken
by computer voices; no person was recorded. The sound is kept outside the repository.

| | Words heard | What InfoTrust did |
|---|---|---|
| English, Pidgin | all, in 4 of 4 sentences | Right date, both times |
| Hausa | 33% and 76% | “Not found”, twice |
| Yoruba | none: written down as Dutch and as Hebrew | “I can only help with questions about the election”, twice |
| Igbo | 84% (a difference in spelling) and 100% | Asked “which date?”; “not found” |

No answer lacked an approved source, and no number was changed. But of the eight questions that were asked (two more sentences
were only listened to), InfoTrust answered two. Since then these causes have been removed **for scripted services only**. The next step, a comparison of the
language settings, was run on the same day and stopped by itself after 15 calls ($0.0091), because ElevenLabs refused the language
setting for Yoruba speech. Results: [VOICE_PART_C.md](VOICE_PART_C.md).

**One call was made without approval.** While the backend tests ran on this computer, a test of “voice is not
configured” read the real keys in `backend/.env` and sent one second of near-silent, computer-made sound to ElevenLabs. It cost less than
$0.0002. No backend test can read that file or reach another computer any more (`backend/conftest.py`).

## New questions (local)

The date and “not” questions were fixed at the cause, and then tried with questions written before the fix was run on
them. Each set was run once, what it showed was fixed, and the next set was written:

| | Set 1 | Set 2 | Set 3 | Set 4 |
|---|---|---|---|---|
| Right at the first run | 37 of 60 | 44 of 55 | 44 of 55 | 41 of 55 |
| Right now | 59 | 55 | 55 | 54 |

**The 59 failures of the first line, one by one:**

| | Number |
|---|---|
| Safe: said that it did not know | 46 |
| Safe: asked a question back | 11 |
| **Wrong: answered with something else** | **2** |

Both wrong ones were in set 2, one in Hausa and one in Igbo: “If I don't go, can my friend vote for me?” was answered with the opening hours. The
scripted model quotes the first page it gets, and that was the wrong page.

**The first repair was not enough.** It only put the right page first. When all 225 questions were asked again of a model that picks the
worst page it is offered, 8 could still be answered with the opening hours. With eight look-alike pages added, election dates of 2023 and the
end of voter registration got through as well. Now such pages are not offered at all. `test_without_the_right_page_a_similar_one_is_never_the_answer`
takes the right page away and lets the model quote every sentence it gets: 62 of these cases failed before, none does now.
This covers these questions and these pages, not every question there can be.

**Expect the first line of the first table, not the second:** about one in four new wordings gets “not found” or an unneeded question back. Two known gaps
remain, marked as such in the tests. The model that reads the questions is scripted here, so this says
nothing about how well the real one understands Hausa, Yoruba or Igbo. The questions were not written by native speakers.

## Other checks

| Check | Before any change (`b21aeef`) | Patch only (`b9d7dc5`) | 2026-12-28 |
|---|---|---|---|
| Backend tests | 2,765 passed, 206 skipped | 2,791 passed, 206 skipped | **3,600 passed, 0 failed, 206 skipped** |
| Frontend unit tests | 158 passed | 165 passed | **230 passed, 0 failed, 1 known fault** |
| Type check and build | passed | passed | **passed** |
| Lint | 0 errors, 76 warnings | – | **0 errors, 76 warnings** |

One backend test is an expected failure in all three; two more are the known gaps under "New questions".

**Database tests.** 17 temporal and acquisition tests, 10 claim verification tests and 20 adapter and
evidence tests passed on a new, empty, throwaway PostgreSQL 18. No existing database was touched. In
the normal run 19 of these are among the 206 skipped.

**Not run anywhere (187):** 183 need the private INEC evidence text, 2 the live JEV service, 1 the
live Gemini service, and 1 an isolated Redis with a worker.

**Test voices.** 42 clips made with Flite 2.2. The tool, voice, settings and licence of each are in
`frontend/tests/fixtures/voices/NOTICE.md`. No person was recorded for them.

## Faults found, and what was done

| # | Fault | Cause and fix |
|---|---|---|
| 1 | A lone "Stop" got through only about 2 times in 3 | It is too short for the general rule. A steady, open vowel now counts sooner; about 95% get through (114 of 120) |
| 2 | First words lost when they were weak and a pause followed | The recording now reaches back to the first sound, not to the moment of certainty |
| 3 | One failed speech-service call lost what the person said | Tried once more with the same recording |
| 4 | InfoTrust's "done" beep taken for speech; the same recording sent again and again | Nothing is accepted while its own sound may still be arriving |
| 5 | The end of its own voice taken for a person | The echo check now also covers sound left over after it falls silent |
| 6 | Its own words at the start of a recording on phones with a loud echo | Removed from the text, only on phones known to do this |
| 7 | InfoTrust interrupted itself on phones that only half cancel the echo, after a person had interrupted it | It measured its echo from too little sound, and while people spoke. It now learns over the whole conversation, only while nobody else speaks. On the same 800 stress conversations, self-interruptions went from 64 to 0 |
| 8 | Pidgin questions read as English or another language | Grammar patterns added, then narrowed after English look-alikes were tested |
| 9 | "Send now" in silence uploaded silence | It sends nothing now |
| 10 | A question that resembled the answer being spoken was thrown away as echo | An exact match is needed, unless the phone is known to hear itself |
| 11 | A tap just after an answer ended closed the microphone | Such a tap is ignored for 0.7 s |
| 12 | "Igbo" said over the greeting was thrown away as echo (seed 4230) | A command after its own words is now kept |
| 13 | "Speak Igbo" from a deep voice was never heard (seed 4229) | The rule against hums was too strict while waiting for a reply. It is looser there, and still strict while InfoTrust speaks |
| 14 | A language asked for over the greeting was thrown away as echo, or a hum made InfoTrust take its own list for a request | The greeting no longer names any language, and the list is read with the microphone closed |
| 15 | "Stop", "wait" and "no" were lost in quick, high and deep voices | The two-step pause, and a closer look at whether the mouth opens. Some voices remain, see "Must be fixed" |
| 16 | "mm-hmm" from some voices was taken for a word | In a hum the mouth stays shut; it must open, or move, to count |
| 17 | A language was guessed (English) when nothing was clear | InfoTrust asks again, and then reads the list |
| 18 | Room noise in the first moments paused InfoTrust (seed 2015) | A rough voice must also be loud |
| 19 | “Wait” was asked as a question when a faint echo with a date in it was written down first (seed 2151, eSpeak voices) | What is left without InfoTrust's own words may be a command, and numbers now count as words |
| 20 | Somebody who never stopped talking was sent again and again, and never answered (local) | A recording that was cut off after 30 seconds, or sent with "Send now", is closed: later speech is not added to it |
| 21 | Yoruba came back as Dutch and Hebrew, and was answered with “I can only help with questions about the election” (trial, local) | No language was sent. Now the language of the conversation is, and the others are allowed with it. Words that make no sense are listened to once more, and then the person is asked to repeat |
| 22 | Repeated nonsense was taken for speech (found by the simulator while fixing 21, local) | Hearing the same words twice proves nothing: they must make sense in one of the five languages |
| 23 | “Which date do you mean?” after a date question in Igbo (trial, local) | The checks for unclear questions knew English only. They now also read the model's English version, if it names the same elections |
| 24 | “Not” questions in Hausa and Igbo found no answer (trial, local) | “bazan … ba” and “-ghi” were not known as “not”, and other ways of saying “for another person” were not recognised |
| 25 | One “503, busy” turned an answer into English, which was kept for 30 minutes (trial, local) | One quick second try; such an answer is no longer kept |
| 26 | “When will the governor be picked as minister?” was read as a question about the election (found while checking 24, local) | The new wording rules leave such questions alone |
| 27 | “Can my friend vote for me?” in Hausa and Igbo was answered with the opening hours (new questions, local) | A page must speak of voting for others to be offered for such a question. Dates of earlier elections and other closing dates are no longer offered either |
| 28 | Every spoken Yoruba answer would have failed (comparison, local) | ElevenLabs refuses `language_code` `yo`, though its documentation lists it. It is no longer sent |

## Changed on request: the answer box

The box shows the answer first, without "Here is what our sources say." Notes are smaller below
it, and the source appears once, on its button, with its date. The box and its colours are unchanged.
No warning is dropped: text that fits nowhere else is shown as a note.

## Existing tests that were changed, and why

No existing pass mark was lowered. Each change below contradicted a requested change:

| Test | Why |
|---|---|
| `test_the_pipeline_completes_a_follow_up` | It required follow-ups to work in English only |
| `test_heard_language_is_corrected_only_when_the_words_are_plain` | Replaced by the 8 tests in `test_spoken_language.py`; the old function is gone |
| `test_transcribe_returns_transcript_only_and_never_answers` | The reply now also says whether the language is clear |
| Fixed-reply tests in `test_voice_online.py` | There is a new spoken reply, "switched", in each language |
| `voice_session.test.mjs` | Nine tests replaced: they expected a microphone that closes between turns, a locked language, or a level meter that is gone. The file went from 40 to 79 test blocks, and its phone now produces sound |
| "the screen keeps the source and date…", and one check in `voice-wave.spec.ts` | They pinned the old text of the answer box |
| Tests of the echo filter in `voice_session.test.mjs` | The filter is gone. They are replaced by: a request is followed wherever in the greeting it begins, and InfoTrust's own words never ask for a language, also with one word heard wrongly |
| “No language is ever sent”, in the helper that most tests in `voice_session.test.mjs` use (local) | The rule was replaced on request. New tests check which language is expected, that the others are allowed with it, and that a clear sentence in another language still switches |
| Three checks in `test_voice_online.py` that list every field (local) | There is a new field, `understood`, and a new fixed reply that asks the person to repeat |
| `test_get_qa_pipeline_wires_language_and_translation` (local) | Its stand-in now accepts the new time limit. What it checks is unchanged |
| `turnLanguage('Lagos', …)` with no language known | It expected English; now nothing is guessed |
| "Talking over an answer" in `voice_session.test.mjs` | The answer may now pause up to 200 ms before the screen shows that it listens. Silence itself is still required |

**Limits of tests that are new on this branch.** The cough test was first written with 25% and 10%, raised to 40%
and 35% in the last round, and is back at 25% and 10%. "A short sound pauses the answer" now allows 3 uploads in
150 instead of 30.

## What remains

**Needs people**

- Native speakers for Pidgin, Hausa, Yoruba and Igbo: the wording, the word lists, and the audio
  once part C has run. The sheet for them is [NATIVE_REVIEW.md](NATIVE_REVIEW.md).
- Trials on real phones, above all cheap ones on loudspeaker, in noisy places, with real voices.
  The test for them is [PHONE_TEST.md](PHONE_TEST.md).
- Coughs, hums and short words from people who have agreed to be recorded. The detector should not be tuned
  on computer voices any more.

**Known limits, besides those at the top**

- *Two of 65 ways of asking get "no approved answer" although there is one,* also when every service works:
  “Is it true that I cannot vote for another person?” and, after one of the Yoruba questions, “Ti gómìnà ńkọ́?”
- *A hum while InfoTrust is waiting* can still be recorded and uploaded. It is not treated as a question.
- *The first 0.9 s of the first greeting* cannot be interrupted by voice, only by a tap.
- *On phones with a loud echo* only a tap interrupts (555 of 3,840 simulated conversations). The
  screen says so.
- *Older browsers* without AudioWorklet get no voice; typing works.
- The microphone closes after 20 s of silence (it was 60 s in the draft pull request, and 9 s before). The screen
  shows whether it is open.
