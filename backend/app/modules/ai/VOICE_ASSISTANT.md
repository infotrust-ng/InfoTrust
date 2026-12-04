# Voice assistant: design, evidence and handoff

Status: design proposal, 2026-11-18. Branch `ai/voice-assistant-design` from `origin/main`
`b2f8c97`. Nothing is wired into the backend or frontend. No speech dependency was
installed and no billable API was called. Every provider fact below was read from the
linked page on 2026-11-18; anything not found there is marked as unverified.

Code in this branch (AI-owned, proposal only):

- `voice_schemas.py`: typed contracts and a provider capability registry that refuses a
  support claim without a source URL.
- `voice_policy.py`: deterministic gates covering transcript clarification, literal
  grounding, rendering, and binding speech to the visible text.
- `tests/test_voice_contracts.py`: 38 tests.

## 1. Verdict

**Not ready to build the full five-language voice assistant. Ready to build a
text-first MVP with optional English voice, behind a feature flag, once the provider
and data-processing approvals below are given.**

The reasons:

1. **Pidgin has no documented speech support** for STT or TTS from any provider checked,
   except Meta MMS, whose licence (CC-BY-NC 4.0) forbids commercial use.
2. **Yoruba has no documented TTS from Google.** Gemini TTS lists Hausa and Igbo but not
   Yoruba.
3. **Hausa and Yoruba STT are Preview** (Chirp 3). Igbo STT is only on the older Chirp 2
   model in specific regions.
4. **No native-speaker accuracy data exists** for any of these, and the team has no
   consented test recordings.
5. **There is no question-answering path yet.** The platform verifies submitted claims. A
   voice assistant needs a backend "answer a question from published reports and
   official sources" service that does not exist.
6. **Unresolved safety issue:** `GET /submissions/{id}/result` exposes unreviewed labels.
   A voice front end must not read from it until that is fixed.

Blind and low-vision users are best served first by text answers that work well with
their own screen reader (TalkBack, NVDA, VoiceOver), which already speak in voices they
chose. App-generated speech is an addition, not the core accessibility path.

## 2. Speech-provider comparison (verified 2026-11-18)

### Speech-to-text

| Provider / model | en | ha | yo | ig | pcm | Streaming | Notes |
|---|---|---|---|---|---|---|---|
| Google Cloud STT V2 `chirp_3` | GA (en-US, en-GB, en-IN; **no en-NG**) | **Preview** (`ha-NG`) | **Preview** (`yo-NG`) | Not listed | Not listed | Yes (`StreamingRecognize`) | Regions `us`, `eu`. Language auto-detect: `language_codes=["auto"]`. [1] |
| Google Cloud STT V2 `chirp_2` | not checked | listed (`ha-NG`) | listed (`yo-NG`) | **listed (`ig-NG`)** | Not listed | not checked | Regions `us-central1`, `europe-west4`, `asia-southeast1`. Word-level confidence for ha/yo/ig. GA/preview not stated. [2] |
| Gemini API audio understanding | No language list published | " | " | " | " | No (Live API is separate) | Transcription by prompt. 32 tokens per second of audio, 20 MB inline request, 9.5 h maximum; WebM, OGG, WAV and others accepted. [3] **Cannot claim language support.** |
| Gemini Live API | Listed | Not listed | Not listed | Not listed | Not listed | Yes | Firebase language tables list no Nigerian language; 16 kHz PCM in, 24 kHz out; 15-minute audio sessions. [4] |
| Azure AI Speech | **en-NG listed** (real-time, batch, fast) | Not listed | Not listed | Not listed | Not listed | Yes | [5] |
| Meta MMS `mms-1b-all` | listed | `hau` | `yor` | `ibo` | `pcm` | Self-hosted | **CC-BY-NC 4.0: no commercial use.** Self-hostable and offline-capable; no per-language error rate published. [6] |
| Spitch | vendor claim | vendor claim | SDK example (`language="yo"`) | vendor claim | — | LiveKit plugin: `streaming=False` | Official docs did not load; language list and pricing are from secondary sources. **Unverified.** [7] |
| OpenAI transcription | — | — | — | — | — | — | Official language list not retrieved. OpenAI's guide says its transcription models shut down on 26 February 2027. **Unverified; not recommended.** [8] |
| Browser Web Speech API | device-dependent | " | " | " | " | Yes | May send audio to a server-based service; on-device mode needs a per-language pack. [9] Third-party processing, not controlled by us. |

### Text-to-speech

| Provider / model | en | ha | yo | ig | pcm | Output and streaming | Notes |
|---|---|---|---|---|---|---|---|
| Gemini API `gemini-3.8-flash-tts` | Listed | **Listed** | **Not listed** | **Listed** | Not listed | WAV 24 kHz mono 16-bit (unary); raw `audio/l16` when `stream: true` | The page does not say GA or preview. 30 prebuilt voices; language names only, no codes. Pronunciation of ha/ig untested. [10] |
| Gemini API `gemini-3.8-flash-lite-tts` | Listed | Listed | Not listed | **Not listed** | Not listed | Same | Cheaper; no Igbo. [10] |
| Google Cloud TTS | no en-NG | Not listed | Not listed | Not listed | Not listed | — | [11] |
| Azure AI Speech | **en-NG voices** (`en-NG-EzinneNeural`, `en-NG-AbeoNeural`) | Not listed | Not confirmed (table truncated) | Not listed | Not confirmed | — | [5] |
| Meta MMS `mms-tts` | listed | `hau` | `yor` | **not listed** | `pcm` | Self-hosted | **CC-BY-NC 4.0.** [12] |
| Spitch | vendor claim | vendor claim | SDK example | vendor claim | — | 24 kHz mono (LiveKit plugin) | Unverified. [7] |
| Browser `speechSynthesis` | device voices | rarely installed | rarely installed | rarely installed | none | — | Must check `getVoices()` at run time. [9] |

### Pricing, terms and privacy (Gemini API)

| Item | Verified value [13][14] |
|---|---|
| `gemini-3.8-flash-tts` | $0.50 per 1M text input tokens and $9.00 per 1M audio output tokens until 31 Dec 2026; $1.00 and $18.00 from 1 Jan 2027 |
| `gemini-3.8-flash-lite-tts` | $0.50 and $6.00 until 31 Dec 2026; $1.00 and $12.00 from 1 Jan 2027 |
| `gemini-3.5-flash-lite` audio input | $0.30 per 1M tokens (about 1,920 tokens per minute of audio) |
| Free tier | "Used to improve our products": **Yes**. Terms: "Do not submit sensitive, confidential, or personal information to the Unpaid Services." Human reviewers may read free-tier data. |
| Paid tier | Not used to improve products. Prompts and responses are logged "for a limited period of time" for abuse monitoring; the period is not stated. |
| Age | "You must be 18 years of age or older to use the APIs." |

Not verified: Google Cloud STT per-minute prices (the pricing page did not load), the
audio-output tokens per second for TTS (needed to cost an answer), and every provider's
latency. Measure these in an approved, paid trial before quoting them.

**Privacy consequence:** a voice recording is personal data. Voice must never be sent
to a free tier. It needs a paid account, a data-processing agreement, a stated retention
period, and a lawful basis under Nigeria's data-protection law, which the team or a
legal adviser must confirm. The AI layer receives an opaque `audio_ref`, never the
storage location.

## 3. Architecture

```
[push-to-talk or keyboard]                           Frontend
        │ audio (only after explicit consent and a button press)
        ▼
 Backend: store audio privately, short retention ─────────────► VoiceInput (audio_ref)
        │
        ▼
 STT provider (approved)  ──────────────────────────────► SpeechTranscription
        │ verbatim text, provider language, confidence (internal only)
        ▼
 AI: clarification_reasons()  ──► transcript shown to the user; edit or confirm
        │ (always visible; confirmation required if any reason)
        ▼
 AI: existing LanguagePipeline (+ manual language choice wins) ─► VoiceQuery
        │ original transcript kept verbatim
        ▼
 AI: question understanding = existing TextPipeline triage
        │ topics, high-impact flag, claims inside the question
        ▼
 Backend: retrieval ─ published reports (human-reviewed) ─┐
                    ─ approved official documents ────────┼─► SourceReference[]
                    ─ known claims under review ──────────┘   (ids, URL, dates, official flag)
        ▼
 AI: grounded answer (structured; statements cite evidence ids)
        │ GroundedVoiceResponse → enforce_grounding()
        ▼
 AI: translation if needed: existing TranslationPipeline with
     protected_spans() (numbers, names); failure → English text + message
        ▼
 AI: render_answer_text() → ONE string for screen and speech
        ▼
 Backend: speech_request() → approved TTS → SpeechSynthesisResult
        │ or text_only (unsupported language, error, muted, not approved)
        ▼
 Frontend: visible answer + sources + transcript; audio player with
           play, pause, stop, replay and mute
```

Rules the design enforces:

- **Answer authority, strongest first:**
  1. `official_procedure`: an approved official source, for example the electoral
     commission's published guidance.
  2. `published_report`: a human-reviewed published verification, and the only basis
     allowed to carry a verdict label.
  3. `under_review`: says "still checking" and never gives a verdict.
  4. `no_evidence`: says "not found, which does not mean false". The contract rejects a
     label on anything but a published report.
- **The model never writes free-form answer text that reaches users.** It produces
  statements that cite supplied evidence ids. The framing sentences, source line and
  dates are rendered by deterministic templates.
- **Grounding gate:** every number and mid-sentence name in a statement must appear,
  as a whole token, in an excerpt that the statement cites. URLs not in the sources are
  rejected. This is a literal check only. It cannot judge meaning, and it skips the
  first word of each sentence.
- **Translation:** uses the existing preservation-checked pipeline, with numbers and
  names as protected spans. Negation checking covers English and Pidgin only (see the
  accessibility hardening branch), so translated answers stay text-only and labelled as
  machine-translated until native review.
- **Spoken equals shown:** the TTS request carries the SHA-256 of the exact visible
  text. The frontend should display the text whose hash matches.
- **No streaming of unvalidated model output into speech.** Synthesis starts only after
  the full answer passes the gates.
- **Untrusted input:** transcripts and documents go to models only as delimited data,
  using the same prompt-injection rules as the text pipeline.
- **High impact** (results, security, process allegations, scams, impersonation): the
  answer adds "Check the official source before acting on it" unless it comes from a
  published, human-reviewed report.

## 4. Typed AI interface proposal

All in `voice_schemas.py`: strict, frozen, `extra="forbid"`.

| Contract | Key fields and guarantees |
|---|---|
| `VoiceInput` | `audio_ref` (opaque), `mime_type`, `sample_rate_hz`, `duration_ms` ≤ 60 s, `selected_language`, `consent_recorded: Literal[True]`, `continuous_listening: Literal[False]` |
| `SpeechTranscription` | verbatim `text`, `language`, `language_source`, provider `confidence` and per-word `confidence` (internal routing only), `provider`, `model`, `mock`, `elapsed_ms` |
| `VoiceQuery` | `original_transcript` (verbatim), `original_language`, `user_confirmed_transcript`, `entered_by`, `clarification_reasons`, optional `retrieval_text_en` (never shown as the user's words) |
| `GroundedVoiceResponse` | `basis`, `statements[]` each citing `evidence_ids`, `sources[]` (publisher, URL, `published_at`, `retrieved_at`, `official`, excerpt), `high_impact`, `published_report_id`, `verification_label`, `machine_translated`, `requires_human_review: Literal[True]`, `mock`, `prompt_version` |
| `SpeechSynthesisRequest` | exact `text` and its `text_sha256`, `language`, `provider`, `model`, `voice`, output format |
| `SpeechSynthesisResult` | `audio_ready` with `audio_ref`, or `text_only` with a required reason |
| `SpeechCapability` | provider, model, task, language and evidence status (`documented_ga`, `documented`, `documented_preview`, `vendor_claim_unverified`, `not_documented`), plus a required source URL for any claim |

The contracts are new and AI-local; no shared backend schema was changed. Retrieval
needs a backend source flag (`official`), and question answering needs a backend
service. Both are backend decisions.

## 5. Accessibility test plan (WCAG 2.2 AA)

Test with TalkBack on a low-cost Android phone, NVDA with Chrome on Windows, VoiceOver
on iOS, keyboard only, 400% zoom, and a 320 px width.

| # | Requirement | Test | Pass when |
|---|---|---|---|
| A1 | Voice optional | Complete ask → answer → sources with no microphone | Every action works by keyboard, touch and text |
| A2 | Explicit permission | First mic press | Browser permission prompt appears only after the press; refusal leaves text input working with a clear message |
| A3 | No continuous listening | Leave the page idle after one question | Recording stops on release or the stop button and never restarts by itself |
| A4 | Recording indicator | Record with screen reader on | Visible indicator (not colour-only) plus an announced "Recording" and "Stopped" |
| A5 | Visible transcription | Ask by voice | Transcript appears as editable text before answering; low-confidence cases require confirmation |
| A6 | Manual language | Choose Hausa, speak English | Mismatch is announced; the user can correct the language |
| A7 | Spoken equals shown | Compare audio with the screen | Words identical, including source and date |
| A8 | Playback controls | Pause, stop, replay and mute, using keyboard and screen reader | Each has an accessible name and a visible focus ring; state changes are announced; audio never autoplays over a screen reader |
| A9 | Status announcements | Ask, wait, receive | "Listening", "Checking sources" and "Answer ready" announced politely; errors via `role="alert"` |
| A10 | Errors | Deny the mic, go offline, use an unsupported language, have TTS fail | Plain message with a next step; text answer still shown |
| A11 | Language tags | Answer in Hausa or Igbo | `lang` set on the answer and transcript; screen reader switches voice where installed |
| A12 | Uncertainty | Ask about a claim under review | Testers explain it as "not decided yet", not "false" |
| A13 | Sources | Navigate to sources | Publisher, date and link reachable and announced |
| A14 | Timing | Use slowly | No time limits on recording review or confirmation (WCAG 2.2.1) |
| A15 | Target size and focus | Mobile | Controls are at least 24 by 24 CSS px; focus not hidden by sticky bars (2.4.11) |

## 6. Performance benchmark plan

Run on consented recordings. Suggested set: 30 short questions per language from at
least 4 speakers per language, with a mix of quiet and noisy rooms and of phone and
laptop microphones, plus native-speaker reference transcripts. Use synthetic questions
about fictional places so no real electoral claim is spread. Measure p50 and p95 for
each stage, per language and per provider, in the paid trial.

| Metric | How |
|---|---|
| STT latency | release-to-final-transcript; first partial when streaming |
| Retrieval latency | backend timing around evidence and report search |
| AI latency | triage plus grounded-answer call (`elapsed_ms` in contracts) |
| Translation latency | existing pipeline `elapsed_ms` |
| TTS latency | request to first audio byte (streaming) and to complete file |
| Total | button release to first audible word, and to the full answer on screen |
| Transcription error | WER and CER per language; for Yoruba, also a tone-mark error rate (diacritics carry meaning) |
| Key-term accuracy | Exact recognition of numbers, dates, names and places in questions |
| Language detection | Accuracy and confusion matrix over en/pcm/ha/yo/ig, including code-switched questions |
| Unsupported-answer rate | Share of answers with any statement not supported by its cited excerpt, judged by a reviewer; target 0 for published answers |
| Gate behaviour | Share blocked by grounding, sent to clarification, or given text-only speech |

The budgets below are design targets, not measurements: first words heard within
4 s (p50) and 8 s (p95) for English, and answer text on screen before audio.

**Speed-ups to evaluate:**

| Technique | Safe? |
|---|---|
| Run language ID and an English retrieval rendering in parallel | Safe |
| Search published reports and official documents in parallel | Safe |
| Cache TTS audio keyed by `text_sha256` + model + voice | Safe; the text is already validated |
| Cache answers for identical normalised questions, keyed by evidence snapshot version, and only for `official_procedure` or `published_report` | Safe; invalidate on correction or new version |
| Stream TTS sentence by sentence after validation | Safe |
| Cache `under_review` or `no_evidence` answers | **Not safe**; the status changes |
| Stream model tokens straight into TTS | **Not safe**; bypasses the gates |
| Speculative answering before the user confirms an unclear transcript | **Not safe** |

## 7. Responsibilities and handoff

**AI (this workstream):**
- Contracts and gates in this branch.
- A grounded-answer prompt and provider adapter after approval.
- STT/TTS adapters behind the capability registry.
- Evaluation harness and metrics.
- Native-reviewed framing templates and messages per language.
- Hausa and Igbo negation checks after native review.

**Backend:**
- Fix the unreviewed-verdict exposure first.
- A question-answering service that retrieves published reports and approved official
  documents, with an `official` source flag.
- An audio upload endpoint with size, duration and MIME limits; private storage; short
  retention and deletion; and consent logging.
- Provider credentials and calls, timeouts, rate limits, and audit of answers.
- Feature flags for voice and per-language speech.

**Frontend:**
- Push-to-talk button with explicit permission and a visible and announced recording
  state.
- Editable transcript with confirmation, and a manual language selector.
- An answer region that announces status and has `lang` tags.
- An audio player with pause, stop, replay, mute and no autoplay.
- Text-only fallback, sources list, and the message catalogue from the hardening branch.
- Do not use browser speech recognition without approval: it can send audio to a
  third party.

**Approvals needed before any build or test:**
1. Google Cloud Speech-to-Text V2 (Chirp 2 and 3), a paid project, and the data region.
2. Paid Gemini API for TTS (`gemini-3.8-flash-tts`).
3. Storage and retention of voice recordings, and the consent text.
4. Any third-party vendor (Azure for en-NG, Spitch). Meta MMS is excluded for production
   by its non-commercial licence; it may be acceptable for internal research only after
   approval.
5. Native speakers to record test sets and review templates.

## 8. Recommended hackathon MVP

1. **Text first:** ask in any of the five languages by typing. The answer comes from
   published reports or official documents, and the original wording and language are
   kept.
2. **Voice input:** English, behind a flag. Hausa and Yoruba (Chirp 3 Preview) and Igbo
   (Chirp 2) only in an internal pilot, with transcripts always confirmed by the user.
   No Pidgin voice input.
3. **Voice output:** English through Gemini TTS, or the user's own screen reader. Hausa
   and Igbo TTS only in an internal pilot after a native speaker approves pronunciation
   and the framing templates. No Yoruba or Pidgin synthetic speech; the text answer
   stays for screen readers.
4. **Always:** visible transcript, visible answer equal to the spoken one, sources with
   dates, and "still checking" wording for anything unreviewed.

## Sources (read 2026-11-18)

1. Chirp 3: https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3
2. Speech-to-Text languages: https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
3. Gemini audio understanding: https://aistudio.google.com/docs/audio
4. Live API limits and languages: https://firebase.google.com/docs/ai-logic/live-api/limits-and-specs
5. Azure Speech languages: https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support
6. Meta MMS ASR: https://huggingface.co/facebook/mms-1b-all
7. Spitch: https://spitch.app/docs (no content loaded), https://pypi.org/project/spitch, https://docs.livekit.io/reference/python/livekit/plugins/spitch/index.html
8. OpenAI speech to text: https://developers.openai.com/api/docs/guides/speech-to-text
9. MDN Web Speech API: https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API/Using_the_Web_Speech_API
10. Gemini TTS: https://aistudio.google.com/docs/speech-generation
11. Google Cloud TTS voices: https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types
12. Meta MMS TTS: https://huggingface.co/facebook/mms-tts
13. Gemini pricing: https://aistudio.google.com/docs/pricing
14. Gemini API terms: https://aistudio.google.com/docs/terms

## Proposed amendment for team review, 4 December 2026

M1 uses the on-device English InfoTrust Reader. For M2, propose a separate, default-off Live mode. The requested Gemini 3.8 Live model identifier, eligible project, supported languages and price schedule need owner verification before enabling it. Keep the existing on-device path available.

- Obtain specific consent before opening a Live connection or transferring speech. Describe the recipient, audio and transcript use, and how to turn it off. Keep wake detection local. Start Live only on deliberate activation or an opted-in wake. Offline, declined consent, token failure, disconnect or fidelity failure returns control to the Reader. Cancel queued audio and invalidate outstanding tool calls on interruption.
- Add a backend-only, rate-limited ephemeral-token endpoint. Select the project/key from backend environment configuration. Enforce the allowed audience, model, one session, short setup expiry, token lifetime and constrained session configuration server-side. Use separate demo and paid projects. Keep credentials and resumption tokens out of client storage and logs. [Ephemeral tokens](https://aistudio.google.com/docs/live-api/ephemeral-tokens)
- Offer exactly one tool, `ask_infotrust(question, language)`. Bind the caller's confirmed turn and selected spoken language to the existing QA POST. Set `entered_by="voice"` and `transcript_confirmed=true`. A correction invalidates that confirmation. Return only the validated ordered display blocks. A confirmed spoken claim retains the hero’s Check claim workflow. The browser renders the authoritative answer and follows the spoken source.
- Proposed system instruction: “You are InfoTrust Reader. Stay nonpartisan. Restate the question and wait for confirmation unless just confirmed. Cancel on correction. Call ask_infotrust for every election question. Speak only its checked text, with sources, dates, caveats and replacement notices verbatim. If empty, say there is no checked answer yet. Use the user's language where supplied. Avoid flattery and agreement sounds.”
- Compare transcribed output to complete ordered display text with formatting-only normalization. Suppress unvalidated factual audio before playback; a retrospective check alone cannot retract a spoken error. If output cannot be verified in time, use local verbatim reading. On mismatch, show “Please read the checked answer on screen” and log a text-only discrepancy against the affected block. Never record audio or include private input in diagnostic text. Review the logging retention period and who can access it.
- Use sliding-window compression, handle provider GoAway/session resumption, and enforce an application cap of 15 minutes. Close on exit or consent withdrawal. Start a fresh authorized session after the cap without replaying a previous submission. Estimate cost per turn from usage metadata and the configured model price version. [Live session management](https://aistudio.google.com/docs/live-api/session-management)
- Proposed free-tier exception is limited to development and a closed demo for eligible, consenting team members and judges. Display “Team and judges demo. Audio is sent to Google. Free-tier inputs and responses may be reviewed and used to improve Google products. Use only non-sensitive demo material.” Public use requires a paid key. Google's terms also require API users to be 18 or older and restrict clients likely to be accessed by under-18s. The owner must assess the audience and eligibility of the proposed service before enabling Live. A paid key alone does not resolve that restriction. [Gemini API terms](https://aistudio.google.com/docs/terms)

Review decisions include demo eligibility, paid deployment eligibility, actual model access, language fidelity, completeness checks before audio release, and consent wording. This proposal does not activate a provider.
