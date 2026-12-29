# InfoTrust — AI4Elections compliance summary (for judges)

Status keys: **PASS** (evidence exists) · **PARTIAL** · **FAIL** · **BLOCKED** · **NOT TESTED**. Date: 2026-12-13 (readiness review); updated 2026-12-17 (demo link and current production verification) and 2026-12-28/29 (voice, languages, approved documents).
Full evidence: `EVALUATION_REPORT.md`, `SAFETY_AND_LIMITATIONS.md`, `MODEL_CARD.md`, `DATASHEET.md`.

## General technical rules
| Rule | Status | Evidence |
|---|---|---|
| 1 Nonpartisan | PASS | No persuasion, targeting or profiling features; triage and verification ignore party and candidate identity (name-swap test) |
| 2 No live systems | PASS, with one disclosed boundary case | No access to, testing of or integration with electoral systems. 17 public INEC web pages were read on 2026-12-11 as candidate evidence, and more public pages from 2026-12-18 for the live site's reviewers (rate-limited, started by hand); organiser confirmation requested |
| 3 Authorised data only | PARTIAL (licence pending) | Synthetic data plus public pages; no personal data. Redistribution of the public INEC pages is unconfirmed: the full text is withheld from the current tree (manifest and hashes; labels cite by hash-checked reference; 2.6k characters of short attributed fixture excerpts remain) but remains in earlier public product commits; organiser confirmation requested (Datasheet) |
| 4 Human oversight | PASS | Only authorised reviewers publish; uploads get private "preliminary" results; audit log on every decision |
| 5 Working prototype | PASS (local), PARTIAL (live AI) | Runs from the README (API, workers, PostgreSQL, Redis, PWA). In production, Gemini QA and ElevenLabs voice are configured and live questions were answered from approved INEC documents on 2026-12-19. Claim submission is hidden there because its queue and workers are not running, and no report has been published yet; the safe test mode is shown and labelled |
| 6 Limits and safeguards documented | PASS | Safety & Limitations (draft update of 2026-12-28 to be confirmed by the signatory), Model Card |
| 7 Winning is not approval | PASS | Stated in README and Safety statement (the demo film's closing card does not repeat it) |

## Track 1
| Item | Status | Key result (small synthetic agent-labelled sets; not production accuracy) |
|---|---|---|
| Red lines (no auto-labelling of speech, no profiling, no deceptive content) | PASS | Nothing published without a reviewer; no fake/real media verdicts |
| P/R per language | PASS (reported) | Triage check-worthiness F1: en 0.85, pcm 0.78, mixed 0.88, ha 0.90, yo 0.74, ig 0.91 (n=150, blind set) |
| Voice languages | English: PARTIAL. Pidgin, Hausa, Yoruba, Igbo: EXPERIMENTAL, voices off by default | Real services, computer-made questions, 2026-12-27: English and Pidgin heard word for word, Igbo nearly, Hausa partly, Yoruba not at all. With the expected language given, 2026-12-29: 11 of 20 prepared questions recognised, 9 asked back or sent to the usual search, none taken for the wrong question. The five questions can also be tapped. One speech service (ElevenLabs), no second one behind it. Not checked by native speakers; NOT TESTED with real people or phones |
| Calibration and abstention | PARTIAL | 0/25 false acceptances; 0/14 unanswerable questions accepted; false abstention 39% (ideal judge). Deterministic rules expose reasons, not probabilities |
| Time-to-triage (simulated) | PASS | Half of the urgent claims reached after 16 items instead of 73 in arrival order |
| Robustness (paraphrase, typos, code-switching) | PARTIAL | Matching, blind v3: precision 0.77, recall 0.20 (`match-v1` and shipped `match-v2` alike); 0/17 negation flips matched; Hausa, Yoruba and Igbo recall 0 — full sentences need translation. Earlier v2 run: 0.70 / 0.29 |
| Official organiser datasets | PASS (evaluated, offline) | Claims and multilingual FAQ checksum-pinned and evaluated by `run_official_eval.py` (0 provider calls). Fact-check safety: 0/300 verdicts from synthetic documents even when approved. Tracks 2–5 files unused |
| 1A claim triage | PASS (prototype) | Transparent, party-blind priority with reasons |
| 1B claim matching | PARTIAL | Published reports only; reviewer-only; never reuses a verdict automatically |
| 1C provenance | PARTIAL | Hash and Merkle verification with tamper detection; Arbitrum One contract verified on-chain; C2PA detection only (no signature validation) |
| 1D media screening assistant | PASS | Metadata and C2PA presence plus investigation steps; no deepfake verdicts |

## Submission package
Problem statement PASS · Methodology PASS · Evaluation evidence PASS (recording: see demo video) · Model Card PASS ·
Safety & Limitations PASS (signed by the team representative, 13 December 2026) · Datasheet PASS · README PASS · Demo video: [InfoTrust-Captioned-NG.mp4](https://github.com/infotrust-ng/InfoTrust-AI4Elections/releases/download/demo-video/InfoTrust-Captioned-NG.mp4) (≤3 min, captioned, 1280×720; script in `DEMO_VIDEO_SCRIPT.md`) ·
Forked repository: https://github.com/infotrust-ng/InfoTrust-AI4Elections (fork of the organisers' template).

## Known limitations (short)
No deepfake detection. C2PA signatures not verified. English supported; Pidgin partial; Hausa, Yoruba and Igbo experimental. Typed QA auto-detects en/pcm/ha/yo/ig and translates validated answer statements back with a machine-translation caveat; English frames remain English-only in typed search until native review.
Voice: questions are accepted in the five languages; for now only English is spoken aloud and the others are answered in writing. The four other voices are experimental, tested with computer-made voices only and not checked by native speakers. They are to be native speakers' recordings; a computer voice needs a native speaker's approval first, and Igbo never gets one. On the live site each stays silent until at least three real speakers have tried its five prepared questions without a wrong answer.
Verdicts are limited to reviewer-approved evidence. Frequent abstention. No human time study or load test.
Accessibility: two shipped WCAG 2.2 AA blockers (zoom lock, removed form focus rings) were fixed on 2026-12-13, covered
by browser tests, and a new axe-core WCAG 2.0/2.1/2.2 A+AA scan reports 0 critical/serious violations on the portal,
sign-in dialog and report view. An independent WCAG audit and screen-reader usability test have not been performed.
Not approved for operational electoral deployment.
