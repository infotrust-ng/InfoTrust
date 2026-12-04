# InfoTrust Reader · M1 revision 2 (owner-approved presentation)

Supersedes the M1 hero presentation. The owner rejected the extra voice bar under the hero. Voice now lives inside the existing homepage UI. The engine and its safety behaviour are unchanged from Phase 0 and M1: read-back before sending, verbatim sources, Esc/stop, keyboard and screen-reader announcements.

## Behaviour

- **One mic, in the search bar.** Tapping the existing mic turns it solid green with a subtle pulse. The field then shows a scrolling waveform driven by the real microphone level, never the words. While InfoTrust speaks, a calmer continuous wave shows in the same place. Reduced motion draws static bars.
- **Read-back.** After the user stops, InfoTrust says "You said: … Should I check it?" Saying "yes" or "check it", or pressing CHECK CLAIM, sends the claim. "No" lets them say it again. A claim is the default. InfoTrust asks "check a claim or ask a question?" by voice only for question-shaped speech, and CHECK CLAIM there means a claim. The words appear once, as "Your claim" above the answer.
- **Answers** use the existing results area. A plain "Checking…" replaces the technical text in both the typed and spoken paths. Errors read "We couldn't check that right now. Please try again." The "No verified reports" card is hidden while a checked answer shows. One Stop icon shows while reading and one Listen-again icon after: inside the answer card on desktop, below it on phones. Phones show a spoken claim's answer in a Vaul bottom sheet. "Read sources" works by voice.
- **Settings** live in the existing accessibility menu (eye icon): reading speed, read answers aloud, and the wake word (off by default). Once on, the wake word listens in the background, shown by a small dot on the mic. "InfoTrust" starts the conversation in the search bar. Esc stops the current turn and leaves the wake word as set. "Turn off voice" or the menu switches it off.
- **Messages** use Sonner-style toasts, which dismiss themselves and are announced politely: "Voice is ready", "Getting voice ready — you can type for now", "Allow the microphone to use voice, or type your claim.", "Voice isn't available on this phone — please type", and "Voice needs Wi-Fi the first time — you can type for now".
- **Speech pack.** The first tap calls `install()` once, so Chrome shows its own prompt. On save-data or mobile data there is no download: the user types, and the download is offered on the next tap on Wi-Fi. A declined prompt is not repeated in that session.
- The Reader panel opens only for "read updates".

## Evidence

Headless Chrome 158 at 1440 × 900 and 360 × 740. A generated speech-like recording served as the microphone input, so the waveform shows real analyser levels. Recognition, speech output and the QA answer used fixtures. These are not real-device results.

| State | Desktop | 360 px |
| --- | --- | --- |
| Idle, `main` | [before](desktop-1-idle-before.png) | [before](360-1-idle-before.png) |
| Idle, this branch | [after](desktop-1-idle-after.png) | [after](360-1-idle-after.png) |
| Listening waveform | [shot](desktop-2-listening-waveform.png) | [shot](360-2-listening-waveform.png) |
| Read-back | [shot](desktop-3-read-back.png) | [shot](360-3-read-back.png) |
| Checking | [shot](desktop-4-checking.png) | [shot](360-4-checking.png) |
| Answer while speaking | [shot](desktop-5-answer-speaking.png) | [shot](360-5-answer-speaking.png) |
| Wake word on (dot) | [shot](desktop-6-wake-word-on.png) | [shot](360-6-wake-word-on.png) |
| Accessibility menu, voice | [shot](desktop-7-accessibility-menu-voice.png) | [shot](360-7-accessibility-menu-voice.png) |

Idle pixel diff against `main`: the only differences are in the continuously scrolling logo carousel.

Checks: `npm test` (64 cases), `tsc -b`, `npm run build` and `npm run lint` (warnings only) pass. Adding `vaul` (with Radix Dialog) adds about 23 kB gzip. A real-microphone test by the owner is pending before M2.
