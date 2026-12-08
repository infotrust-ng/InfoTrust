# M2 voice review

The voice-experience worktree contains the local audio, confirmation and session components. The normal homepage still opens the existing Talk flow. The conversation host now connects to Gemini Live through `POST /api/v1/voice/token` and a browser WebSocket when the frontend is built with `VITE_GEMINI_LIVE=on`. Setup, the automatic log and the phone checklist are in [live-checks.md](live-checks.md). All tests still use simulated sockets and a mocked Google client. No live session has been measured yet. The source model remains the v2 wake model.

## Local evidence

| Check | Observed result |
| --- | --- |
| Frontend build and tests | Production build passed. All 90 individual tests passed, including all 9 test files under the package test command. |
| Browser audio | Headless Chrome, simulated microphone, muted system output. All 22 captured frames were mono signed PCM with 480 samples per frame at 16 kHz (30 ms). |
| Browser playback interruption | Five queued-tone interruptions at 24 kHz reached silence at the output meter in 13, 13, 9, 8 and 9 ms. The measurement starts at the clear call and ends after the analyser returns silent samples. It excludes server delivery, hardware output buffers and acoustic echo. |
| Option A, exact transcripts | 0/3 synthetic sentences fell back. The verdict, caveat and source each released the simulated conversation audio only after final transcript verification. |
| Option A, deliberately altered transcripts | 5/15 synthetic sentences fell back (33.3%). Each of the five three-sentence answers contained exactly one forced mismatch. All five mismatches triggered one device reading of the checked sentence. The other ten sentences used conversation audio. |
| One-sentence lookahead | Across 36 synthetic sentences, 27 matched and all 9 deliberately altered sentences used the Reader exactly once. The test checked ordering and a maximum of one sentence ahead through both playback paths. Separate tests covered a late verification and interruption before or after the next sentence was verified. |
| Option A, live rate and timing | Zero Gemini sentences tested. The representative fallback rate and the 1.5 s audible-word target are unmeasured. |
| Confirmation | The QA client sent one POST for the exact confirmed draft. An early yes, a different draft or language, a duplicate tool call and an interrupted pending response were covered in tests. |
| Session | Local test doubles exercised consent, expired tokens, reconnection with a fresh token and the latest handle, quota fallback, Stop, standalone farewells and 20 seconds of inactivity. No provider session or billable call was made. |

To reproduce the local graph test, serve the frontend with Vite and open `/tests/manual/conversation-audio.html` in a secure browser context. The button plays five quiet tones. The page measures the render graph and keeps microphone frames on-device. It is a test fixture outside the homepage and production build.

## Product choices for review

The proposed voice is Sulafat, which Google describes as warm. The setup requests audio and both transcriptions, a sliding context window, high start sensitivity, 700 ms silence and one non-blocking tool. The prompt asks for warmth, calm, matching the user's energy, short spoken sentences in the user's register, and political neutrality. The same conversation voice is requested for the single checking opener. Affective dialog was removed from 3.8 Live. Proactive audio is permanently enabled. These settings were tested with a simulated transport. [Voice catalog](https://ai.google.dev/gemini-api/docs/speech-generation#prebuilt-voices) · [Live capabilities](https://ai.google.dev/gemini-api/docs/live-api/capabilities#affective-dialog)

A confirmed lookup requests a single opener. When QA returns, each validated sentence goes to the session adapter separately with a verbatim-reading instruction. When a sentence starts playing, the next sentence is requested and verified in parallel with playback. At most one subsequent sentence is prepared. Its audio or fallback waits until the current sentence ends. Every request has its own audio buffer, transcript and cancellation signal. Only a matching final transcript releases the buffered audio. An altered sentence is discarded and the device Reader speaks the original checked sentence once. The next sentence is requested in the conversation voice. Barge-in cancels both outputs, including late callbacks. Qualification headlines, caveats and sources stay in order. The generic answered preamble is skipped and URLs are pronounced as “link”.

Each sentence reaching playback emits one `voice.sentence_route` event with the sentence index and route reason. Reasons include a match, changed transcript, missing audio, timeout, rendering failure and output limit. Logs exclude sentence text and audio. For an eligible live evaluation, collect at least 30 real factual sentences reaching playback and divide the fallback count by the total route count. Switch to same-voice Option B only for a measured rate above 10%. The opener and abandoned sentences awaiting verification contribute no events. The fault-injection results test routing and do not estimate model accuracy.

The real threshold for trying Option B remains unevaluated. Google lists Sulafat among its prebuilt TTS voices. [Google TTS voice catalog](https://ai.google.dev/gemini-api/docs/speech-generation#prebuilt-voices)

The browser records `voice.first_checked_speech_start_ms` from QA return to the first verified sentence's playback-start event. The opener is excluded. For the phone target, measure to the first audible factual word. Keep that separate from user-stop-to-first-audio timing.

The consent component offers “Keep using Talk” and “Allow audio”, gives the first choice focus, and remembers explicit decisions. Dismissing the prompt grants no consent. Local speech depends on an installed English voice. The component is available to an eligible host. It does not establish eligibility for the service. Google's terms require adult API users and restrict the audience of API clients. [Gemini API terms](https://ai.google.dev/gemini-api/terms#age-requirements)

## Manual script and results

Use a consenting adult tester on a physical phone, built-in speaker at normal conversation volume, and an eligible adult-operated demo. Note phone model, OS, browser, network, speaker volume, chosen voice and silence setting. Obtain separate permission before recording. Keep recordings private. Save aggregate results and fixture or public report IDs here.

| Trial | Procedure and measurement | Result |
| --- | --- | --- |
| A. Interrupt | Interrupt five answers while the assistant is speaking. Include an interruption during a source and during the last sentence. For each, record whether it understood the interruption, resumed stale audio or interrupted itself. Measure server interruption receipt to the last audible sample on the phone. Target each below 100 ms. | 0/5 phone trials |
| B. Check facts | Use five distinct real claims backed by InfoTrust records, including one with a caveat, one with a number or date and one with insufficient evidence. Correct one read-back. Compare every spoken factual sentence with the exact returned display blocks. Record unsupported facts heard, missed caveats, correction counts and any lookup before confirmation. | 0/5 real claims |
| C. Switch register | Begin a question in English. Switch to Pidgin mid-conversation, correct part of the claim in Pidgin, then switch back. Record the language of the confirmation and reply and whether meaning and sources survived both switches. | 0 sessions |
| D. Rate languages first | Record one minute with a fluent adult speaker in each language below. Include one ordinary question, one fact-check with a name or number, one correction and a short follow-up. Ask the speaker to score understanding and speech separately. | 0/4 recordings |
| E. Time 20 turns | Measure from the user's last audible speech sample to the first audible reply. Include wake handoff, follow-ups and fact checks. Record all 20 durations and flag filler separately from substantive answers. Sort durations and average values 10 and 11. Report the median and the largest duration. Target median below 800 ms. Also record tool-return-to-first-factual-word time for checked turns, with a target below 1.5 s. Note truncation after pauses before tuning endpointing within 500–900 ms. | 0/20 turns. Median and slowest unavailable. |

A score of 1 means the listener could not understand or be understood. A score of 3 means the task worked with repetition or noticeable difficulty. A score of 5 means the exchange was accurate and natural without repetition. Record specific examples for intermediate scores.

| Language | Understanding (1–5) | Speech (1–5) |
| --- | --- | --- |
| Hausa | Unrated | Unrated |
| Yoruba | Unrated | Unrated |
| Igbo | Unrated | Unrated |
| Nigerian Pidgin | Unrated | Unrated |

If a speaker reports weak output with good understanding, the options for review are an English reply or a Pidgin reply after a brief apology checked by that speaker. No language-specific fallback or additional TTS has been selected.
