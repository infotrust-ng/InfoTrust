# InfoTrust voice experience

**Approval requested for Reading Desk.** Put one large mic in the homepage hero. Directly below it, keep the voter's editable words, the answer, and its sources in reading order. When InfoTrust speaks a source, mark that exact line on screen. When it stops, the line stays available. A voter should be able to complete the same task by ear.

## Phase 0 delivery

The owner assigned the five fixes on `agent/voice-phase-0`, based on `e3e2768`. Implementation commit `96578fc` is ready for review.

| Defect | Delivered behavior | Verification |
| --- | --- | --- |
| Second mic path | The hero, Talk and Alt+V use one engine. Private recognition requires the unprefixed constructor, local capability check and native local-processing property. Unsupported devices retain typing. | Engine capability tests and a Chrome hero test whose prefixed recognizer throws on access. |
| Premature send and expiring draft | High-confidence input requires explicit confirmation or completed local read-back with no objection. A correction, edit, speech-start signal, failed read-back or interrupted recognition holds automatic send. Low-confidence questions wait for explicit Send or “yes”. Stop cancels. The QA call starts before “Checking.” | Controlled recognition, timers, speech completion/error and stale callbacks. Chrome checked the order and the confirmed-text POST. |
| Added source prefix and fallback answer | Voice reads supported display blocks intact, in order. It rejects an empty or malformed list as a whole and uses “I couldn't get a checked answer for that. Please try again.” | Separate source and empty-display regressions, mixed valid/invalid responses, and the spoken source in Chrome. |
| Hidden mic | Closing the panel or pressing Escape stops the assistant and disables wake listening. A previously opted-in wake session shows a labelled collapsed control. Spoken Stop also works while waiting for the wake word. | Engine restart-race test. Chrome checked opening, closing, shortcuts, restored wake preference, collapsed status and Escape from the page. |
| Missing cached age | Each feed or report read carries its own cache origin and sync time. Cached navigation, replay, report narration and feed-card narration use that record. A missing or invalid time is identified as unknown. | Engine tests cover offline and online/unreachable reads, navigation, replay, and an unrelated global sync time. |

All three requested regressions failed independently on the base before the fixes and passed afterward. The production build passed with a chunk-size warning. All seven frontend test files passed, including 24 voice tests, 46 individual cases total. Lint exited successfully with warnings. Chrome 158 ran the built app with a simulated local recognizer, local speech output and QA response. Real recognition, acoustic latency, assistive technology and comprehension on Android still require field verification.

## Choose a direction

**Reading Desk** puts the next action under the mic and the evidence immediately below the action. The transcript field stays in the same place during correction. It is my recommendation because at 360 px a voter can find Stop and the current source without navigating a long conversation.

**Turn List** gives each question, correction and answer its own labelled row. Its strength is comparing successive questions. On a small phone it takes more scrolling to recover a source from an older turn. Both directions use original artwork and the sound vocabulary below. The visual reference available for this plan was the written description of the centred mic and waveform. Words, icons and the highlighted text remain intelligible in static and muted modes.

| State | Reading Desk | Turn List | Sound and words in both directions |
| --- | --- | --- | --- |
| Idle | Solid green mic, “Talk”. On first open show one example. | “Ask a question” row with mic at its start. | On first open, “Say ‘read updates’.” Off cue on transition back to idle. |
| Waiting for wake word | Hollow mic ring and “Waiting for InfoTrust · mic on”. | Pinned “Wake word on” row above the turns. | Wake cue on entry and “Waiting for the wake word.” |
| Listening | The centre mic stays still. A short level strip underneath responds to local amplitude. | A level strip follows the current “You” row. | Open cue and “Listening.” No sound during the voter's words. |
| Received / read-back | Level strip yields to the exact transcript and “Your question”. | Interim text becomes a solid-outlined question row. | Received cue, then the transcript verbatim. Start of an objection holds the draft. |
| Confirming | Editable field with Send and Say again. | Pending row with inline edit and controls. | Confirm cue at entry to explicit review. “Say ‘send’, or say your question again.” Wait indefinitely. |
| Checking the request | Mic retains Stop and a stationary “Checking records” label. | A status row immediately below the confirmed question. | Checking cue once the request starts. “Checking.” Cancel filler when validated text is ready. |
| Speaking | Speaker outline and a left rule beside the current block. A spoken source gains a “Reading source” label. | Active answer row with nested source rows. Mark the specific row being spoken. | Output cue on first utterance start. Read exact blocks. Preserve dates, caveats and replacement wording. |
| Interrupted | Output marker clears. The draft or last read block stays in place. | Completed text stays in its row and the active mic returns to the next row. | Interrupt cue. Spoken Stop ends capture and output immediately. For a new question give the turn back to the voter. |
| Offline / server unreachable | Saved-data strip directly above the update with sync age. | Age line attached to each saved update row. | Saved-data cue, reason and age before content, including on replay. An empty cache offers typing or reconnecting. |
| Error | Keep the draft and put recovery choices beneath it. | Mark the affected row and keep its text selectable. | Lower failure tone. Rephrase once, then narrow to a literal example and offer typing. |
| Unsupported browser | Static crossed mic, short explanation and a focusable text field. | Typing row replaces the mic input row. | Unavailable cue when audio is usable. Accessible status says “Private voice input is unavailable. Type your question.” |
| Capability check / language pack | Label the check, download action and installation status beside the mic. | Show one setup row before the first turn. | A setup cue and a single state announcement per transition. Explain the download before the voter chooses it. |

### Entry points and access

Use an original 80 px emerald-800 mic on white, Roboto, with “Talk to InfoTrust” and “Say ‘read updates’.” Under “How it works”, explain that the voter hears the question before it is sent and can say Stop at any time. At 360 px leave 16 px margins and use one column. Put the state label and Stop above captions. Wrap Send, Say again and Type into two rows when needed. Reserve space above bottom navigation and the on-screen keyboard. Other pages use the same engine behind one 48 px or larger mic with a visible state label. On the homepage retain one persistent state control while the hero scrolls out of view.

Alt+V starts a turn and Escape stops globally. Use ordinary focusable controls, restore focus to the opener on close, and keep text when switching input modes. The labelled transcript list supports deliberate screen-reader navigation. Use one status live region for state transitions. Caption mutations and amplitude never enter it. Honor both app and system reduced-motion settings with a static mic and persistent text. Check text and controls at 4.5:1 or better, 200% zoom, large text and in the high-contrast theme. Keep wake mode off until opted in. Muting speech holds a question for explicit confirmation. Expose Replay, Stop and the speed control by keyboard and by voice.

For the first session, a voter with an available local voice and data should hear a real published update within 60 seconds of opening. Measure setup/download separately. For empty cache or unavailable data, tell the voter what is available. After the first success, mention one other capability once that session, for example “You can also ask about PVC collection.”

### Sound vocabulary to audition

Use one short, low-gain sine envelope per transition, with soft 5–10 ms attack and release. Durations include any gaps. No looping or acknowledgement sounds during input. Speech and status text carry the meaning when a tone is missed. Mute controls and operating-system audio choices take precedence.

| Transition and purpose | Frequency | Duration |
| --- | --- | --- |
| Idle/off, capture closed | 330 Hz | 60 ms |
| Wake waiting, opt-in mic armed | Two 400 Hz pulses | 110 ms total |
| Listening, voter has the turn | 650 Hz | 75 ms |
| Received, local handover | 520 Hz | 55 ms |
| Confirming, input needed | Two 470 Hz pulses | 140 ms total |
| Checking, request started | 420 Hz | 85 ms |
| Speaking, output started | 560 Hz | 45 ms |
| Interrupted, floor released | 350 Hz | 40 ms |
| Cached reading, age follows | Two 300 Hz pulses | 125 ms total |
| Error, input or service failure | 220 Hz | 135 ms |
| Unsupported, typing available | 260 Hz | 90 ms |
| Capability check / pack offered / installing | One, two or three 380 Hz pulses | 45 / 100 / 155 ms |

Present one cue per actual transition. Do not delay answer playback to finish a cue. Audition the open, received and failure sounds first on a phone speaker with background speech. Test recognition of their meaning with blind listeners. Adjust pitches, spacing or gain if they mask words or sound approving.

## Persona and sample turns

The three proposed names are **InfoTrust Reader**, **InfoTrust Audio** and **InfoTrust Voice**. Recommend **InfoTrust Reader**. Keep the established opt-in wake phrases “InfoTrust” and “Info”. No avatar, official seal or human identity.

Use short, literal verbs such as *heard*, *send*, *change*, *read*, *saved* and *last synced*. Attribute a statement to the publisher in its display block. Reserve “Checking” for an active request. Avoid “I agree”, “great question”, “trust me”, “official assistant” and generic “verified”. Read every prompt aloud with local speakers before release. The bracketed turns below are insertion points for backend or cache text. Only the supplied text is rendered in the product.

1. **Correction and evidence.** Voter asks “Where can I check PVC collection?” Reader reads the words back. Voter interrupts, “No. Where can I check my polling unit?” Reader reads the corrected question. Voter says “Send.” Reader says “Checking.” For an answered response the backend headline is “Here is what our sources say.” Read **[validated statement, applicable caveat and exact source block with publisher, date and any replacement notice]** in the supplied order. Reader offers “Say ‘more detail’.” The source remains accessible after playback.
2. **Silence, then unclear input.** After silence, Reader says “I didn't hear a question. You can ask about a polling unit.” After background speech produces no match, Reader says “I couldn't make out the words. Say ‘read updates’, or choose Type.” The voter chooses Type. The field keeps their last intelligible draft. Stop remains available throughout.
3. **Server unreachable with a saved feed.** Voter says “Read updates.” Reader says “InfoTrust couldn't be reached. Reading saved data. Last synced 18 minutes ago.” Then **[the saved published update]**. Reader offers “Say ‘next’.” On next or replay, calculate the age at the time of reading. With the phone offline the opening becomes “You're offline.” If there are no saved updates, say so.

## Engine, files and delivery order after approval

| Slice | Files | Behavior and acceptance |
| --- | --- | --- |
| 1. Events, input and output | `frontend/src/services/voiceAssistant.ts`, `frontend/src/components/common/VoiceAssistantPanel.tsx`, `frontend/tests/voice_assistant.test.mjs` | Extend the existing dependency-injected engine and snapshot with optional mic-level subscription, turn ID, current display-block index, utterance start/end and interruption. Keep `startListening`, `stop`, `subscribe`, `getSnapshot`, QA and feed callers compatible. Associate callbacks with a turn so late events never highlight or send for another turn. |
| 2. Shared controls and layout | `frontend/src/App.tsx`, `frontend/src/components/endpoints/PublicPortalView.tsx`, `frontend/src/components/common/VoiceAssistantPanel.tsx`, `frontend/src/index.css`, `frontend/src/context/AccessibilityContext.tsx` | Reuse one controller for hero and compact views. Render captions, labelled sources, draft editing, explicit send, replay, mute and persisted 0.85×, 1×, 1.25×, 1.5× speech rate. Start at 1×. Keep Stop audible/visible and do not persist conversation text. |
| 3. Capture and earcons | Browser adapters currently in `VoiceAssistantPanel.tsx`; separate a small adapter file if needed for tests. | After opt-in, use local `getUserMedia` with echo cancellation and an `AnalyserNode` during active input. Use bounded samples, draw only changed frames and avoid per-frame React renders. Stop tracks, animation and nodes on exit, hide or disposal. No recordings. If metering fails or competes with recognition, keep the mic static and listening available. Speaking visuals follow real utterance events. |
| 4. Answers and recovery | `frontend/src/services/voiceAssistant.ts`, `frontend/src/types/api.ts`, panel and tests. Review the existing `backend/app/modules/ai/qa.py` display contract with the backend owner. | Keep ordered backend text and its language. Validate before speaking, begin with the first usable validated block, retain the full answer on screen and bind source highlighting to actual playback. “More detail” continues the same validated response. “Read the source” and Replay use its original blocks. Stop cancels output and pending callbacks at once. |
| 5. Offline, documentation and acceptance | `frontend/src/context/ApiContext.tsx`, `frontend/src/services/offlineCache.ts`, `frontend/src/components/common/OfflineNotice.tsx`, `frontend/tests/offline_cache.test.mjs`, `frontend/tests/a11y.test.mjs`, `Docs/ACCESSIBILITY.md` | Reuse per-read sync metadata at all playback entry points. Exercise fresh, offline, unreachable, missing and old entries. Document keyboard and spoken flows after verification. Run build, test and lint on the final change. |

**Answer length and evidence.** Target eight seconds for the default answer at normal speed. Flag turns over twelve seconds for listening review. The current QA endpoint returns one JSON response and a flat ordered display list. Its generic headline alone can omit the actual answer. Without a backend-approved relationship between a statement, caveats and sources, play the applicable display sequence in full. Never cut a sentence, paraphrase a source, suppress a replacement warning or infer which evidence belongs to which claim. If the team needs short multi-claim answers, propose an additive backend field identifying the ordered block indices for a complete brief answer and its evidence. Keep the old response usable. This contract needs separate approval. Offer one next action per answer. If there is no remaining detail, offer replay or source reading.

**No input and no match.** Count failures within the same task. Silence means there was no usable speech event. No match means speech was detected but yielded no usable result. Read the first reprompt in different words for each condition. On a second failure give one literal example and offer Type. Preserve the draft and current focus. Screen-reader users can turn off app speech while retaining captions and the single state announcement. An unavailable local output voice requires explicit send.

## How to verify the redesign

- **Deterministic engine tests.** Drive start, interim, final, TTS start/end/error, permission denial, no-speech and no-match independently. Cover a mid-place-name pause, same-word correction, echo, barge-in, change of mind, late results after Stop, muted read-back, rate changes, completed or interrupted replay, stale cache age and long source/replacement blocks. Assert the POST count and contents at every consent boundary.
- **Browser and accessibility.** In Chrome, exercise each state using deterministic fixtures for screenshots and real local recognition where available. Test keyboard only, screen reader, 360 px, 200% zoom, reduced motion, mute, unsupported browser, no speech pack, pack installation failure and microphone permission denial. Inspect focus, accessible names, source highlighting on interrupted playback, and a full eyes-closed ask → correct → hear source → stop task. Test offline with a warm and empty cache, then keep the device online and return a network failure or 503. Check requests for confirmed text only and confirm capture tracks end. Inspect the mic and source labels in grayscale.
- **People and devices.** Recruit consenting Nigerian English and Pidgin speakers, including blind and low-vision voters. Try a mid-range Android phone, its speaker, a headset, quiet surroundings and competing speech. Include a mid-name pause, correction and change of mind. Ask listeners to repeat the publisher, date and any caveat after one hearing. Record task outcomes, correction rates and timing summaries only. Report gaps in languages, devices, local voice packs, screen readers and recruitment.
- **Evidence for review.** Supply per-state screenshots including compact, offline and reduced-motion versions, the executed check results, latency distributions and the field conditions. Separate simulated events from actual speech/device results. A failure that sends unconfirmed text, omits required evidence, or leaves capture active after Stop blocks release.

### Measure the turn boundary

Use a shared monotonic clock for a single turn. Mark **E** at actual speech end, **F** at the first final recognition event for that turn, **V** at the first presented received-state frame, and **A** at earcon onset. Mark read-back start/end, QA request start, first validated response available, and answer utterance start separately. Log paint requests and queued tones separately from measured display and sound onset.

For a repeatable bench run, play a calibrated spoken test stimulus with a known last voiced sample into the device. Align the stimulus endpoint, actual display change and acoustic earcon with a synchronized light/sound sensor or test rig storing event timestamps only. For live speakers use an independent observer and a local close-talk level trace reduced immediately to end timestamps. Report that method's uncertainty, particularly in noise. A browser speech-end event alone cannot establish E. If actual onset or endpoint cannot be observed, label the browser proxy and leave the unmeasured metric open.

Report **E→V and E→A** beside **F→V and F→A**. Report **E→F** to expose recognizer endpointing. Target both visible and audible acknowledgement within approximately 300 ms of E. Proposed engineering budget from F is 50 ms to first feedback. Also report response validation → first spoken block, default spoken duration, and first-open → first real answer against the 60-second onboarding goal. Use at least 30 completed turns per test condition for a first distribution. Publish sample count, median, p95, worst, missed turns, hardware, browser/pack, noise, rate and cold/warm status. A fast F→feedback result alone does not satisfy the end-to-end target.

## Owner decisions

1. Approve **Reading Desk** or select **Turn List**. The proposed public label is **InfoTrust Reader**.
2. Approve complete evidence taking precedence when a safe answer exceeds the eight-second target. Decide whether to commission a backend-selected brief answer for those cases.
3. Identify the Android devices, installed speech packs, screen readers and Nigerian English/Pidgin participants available for acceptance. The 300 ms goal, cue pitches, speed presets and prompt wording remain test targets until those trials.
