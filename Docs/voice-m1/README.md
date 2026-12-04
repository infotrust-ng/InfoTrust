# InfoTrust Reader · M1 review

> **Superseded presentation.** The owner rejected the hero voice bar and approved [revision 2](revision-2/README.md), which puts voice inside the existing search bar. The engine behaviour below still applies. Screenshots in this folder show the rejected layout.

Branch `agent/voice-experience` starts at the Phase 0 handoff `38d5375`, whose product implementation is `96578fc`. The owner retains the Phase 0 laptop microphone test and merge decision. M1 is ready for milestone review.

## What to try

- Choose **Speak a claim** on the homepage, dictate a claim and listen to the read-back. Say “no” to correct it, edit the words, or confirm. The hero receives the confirmed text through its existing Check claim handler. It runs the public QA check. A private claim submission is a separate existing workflow.
- Choose **Ask a question**, or use **Alt+V**. A recognisable question goes straight to read-back. For an ambiguous phrase at the general entry point, the Reader asks whether to check a claim or answer a question. The compact control opens the same desk when the hero is out of view.
- Follow the highlighted source as the Reader speaks. All supported display blocks stay in order, with source dates, caveats and replacement notices. Stop clears the highlight and keeps the text visible. Replay and Read sources use the displayed blocks.
- Say **stop** to end a turn. If wake was enabled the microphone returns to waiting for “InfoTrust” or “Hey InfoTrust”. **Esc**, Close and “turn off voice” disarm it. The mic and wake states appear together. Input stays on-device. Only confirmed user text is sent to QA. Public “read updates” lookups use the already-published claim.
- Choose one of six rates from 0.85× to 2×, or say “faster” and “slower”. The next utterance uses the selected speed. Only the rate and wake preference persist. Mute keeps drafts available for explicit send. The five cues are rising, falling, two short pulses, a low buzz and a long-short-short saved-data cue.
- For offline voice playback, use **read updates** online first. The Reader saves complete, sourced, answered public-update displays by report ID and version. It announces that display's sync age before offline playback. Existing feed caches without an associated checked display still support the portal. Voice reports a missing checked answer for those entries. Private question and claim transcripts are excluded from the offline store.

## Browser evidence

Chrome 158.0.8127.88 on Linux ran the built application in a fresh profile. Recognition, local synthesis and QA used controlled fixtures. The screenshots contain neutral fixture text. The mobile captures used a 360 × 740 CSS-pixel viewport with reduced motion. Tests exercised local IndexedDB with a populated and missing saved display.

| Flow | Screenshots |
| --- | --- |
| Entry and mic | [Hero](01-hero.png) · [Listening](02-listening.png) · [Idle](03-idle.png) · [Wake waiting](04-wake.png) |
| Transcript and intent | [Choose the action](05-choose.png) · [Read-back](06-readback.png) · [Confirmation](07-confirm.png) |
| Checked answer | [Checking records](08-checking-records.png) · [Reading](09-reading.png) · [Source and replacement notice](10-source.png) · [Interrupted](11-stopped.png) |
| Offline | [Saved answer with age](12-offline.png) · [No saved answer](24-no-saved-answer.png) |
| Recovery | [Mic error](13-mic-error.png) · [Unsupported](14-unsupported.png) · [Silence](22-silence.png) · [Second prompt](23-retry.png) |
| Setup | [Checking capability](15-capability.png) · [Pack needed](16-pack.png) · [Downloading](17-downloading.png) · [Download failed](18-download-error.png) |
| Compact and reduced motion | [Launcher](19-compact-launcher.png) · [Open](20-compact-mobile.png) · [Reading a source](21-mobile-source.png) |

The browser checked zero QA requests before confirmation, the exact confirmed claim payload, and the hero input value. It also checked Esc and Close releasing recognition, spoken Stop preserving wake opt-in, keyboard focus returning to the launcher, focus moving to the text field on fallback, rate persistence through reload, and mobile panel width.

## Browser timing proxies

Thirty consecutive simulated question turns, 920 × 840 viewport, headless Chrome, warmed app. Each measurement used the browser's monotonic clock. Percentiles use nearest rank. [Per-turn samples in milliseconds](browser-timings.json)

| Interval | p50 | p95 |
| --- | ---: | ---: |
| Final recognition callback to first animation frame containing the review field | 14.3 ms | 14.9 ms |
| Final recognition callback to first Web Audio oscillator scheduling call | 0.2 ms | 0.3 ms |
| Fixture response creation to first checked-block synthetic utterance start | 0.9 ms | 1.2 ms |

These timings cover the browser handoff. Microphone endpointing, network retrieval, actual presented pixels, audible onset and answer comprehension require real-device measurements. The benchmark collected no recordings. In-product automatic latency logging is scheduled for M4.

## Checks and review decisions

- Frontend production build passed, with Vite's existing large-chunk warning. Main JS is 585.97 kB minified, 152.67 kB gzip.
- `npm test` passed all seven test files. A second run with `node --test --test-isolation=none tests/*.test.mjs` passed all 56 individual tests, including 34 Reader cases. `npm run lint` passed with warnings. `git diff --check` passed.
- Backend changes are proposal text only. No runtime schema, token endpoint or provider was enabled. The backend owner can review the [short-answer field](../VOICE_SHORT_ANSWER_PROPOSAL.md) and the team's [proposed Live amendment](../../backend/app/modules/ai/VOICE_ASSISTANT.md#proposed-amendment-for-team-review-4-december-2026).
- The owner identified an Ubuntu Linux laptop with a Ryzen 5 PRO 5675U, 14 GB RAM, Chrome and Brave. The installed Chrome executable reported 158.0.8127.88. Brave version and testing, real microphone and speaker runs, and speech-pack installation are pending.
- Android phone models, OS and Chrome versions, teammate devices, blind/low-vision testers, and Yoruba, Hausa, Igbo and Pidgin speakers are pending recruitment or confirmation. The team still needs to test eyes-closed correction, source comprehension, echo, earcon recognition and actual audio timing. M1 uses English recognition.
- Review M1 before starting M2. Confirm the backend grouping contract and the proposed Live audience, model and key policy with their owners. The existing local matcher remains in use pending the owner's wake model and M3.
