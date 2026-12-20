# Safety, Privacy and Limitations Statement

Required for submission. Be candid: honest limits score better than hidden ones.

## 1. Compliance with hackathon rules
- [x] **No live/institutional system accessed or tested.** There is no integration with, scanning of, probing of or
  automation against any electoral system. One boundary case is disclosed: on 2026-12-11, 17 *public* pages of the INEC
  website (press releases, election calendar, voter guidelines) were fetched once, by an owner-authorised, rate-limited
  read (one request per 10 s, robots checked), as candidate public evidence. Nothing was tested, submitted or logged in. The staged documents stay unapproved in a
  private local database; the public repository keeps only a metadata manifest and hash-checked quote references
  for the benchmark (full text withheld while the licence is unconfirmed; see `DATASHEET.md`). Further fetching is paused until the organisers confirm that
  reading published public pages is permitted. The crawler is admin-triggered only (no scheduled crawl), and sources stay
  disabled until an admin approves them.
- [x] **Only synthetic, public or authorised data** (see `DATASHEET.md`). No personal data in the repository. No scraping of personal data.
- [x] **Nonpartisan; no persuasion or microtargeting.** No campaign, persuasion, targeting or profiling feature. Triage and
  verification ignore party and candidate identity (tested by swapping names).
- [x] **Human oversight for consequential decisions.** Nothing is published without an authorised reviewer. Automated
  output is private and labelled preliminary.

## 2. Risk register
| Risk | Who could be harmed | Likelihood | Impact | Mitigation | Residual |
|---|---|---|---|---|---|
| False positive (legitimate content flagged; brief risk "silencing legitimate speech") | Speakers, citizens | Medium | Low–medium | Triage only *orders* a private review queue. Nothing is removed, hidden or publicly labelled. Verdicts need approved evidence and a reviewer. Missing evidence gives "unverified", never "false" | Reviewer may spend time on harmless posts |
| False negative (harmful falsehood ranked low or abstained) | Voters | Medium (10/25 urgent below "high" on v2; 39% false abstention with ideal judge) | High | Language floor, reach bump, oldest-first window, reasons shown; abstention routes to humans | Real; improves only with more approved evidence and validated vocabulary |
| Incorrect factual verdict | Voters, named parties | Low in benchmark (0 flips, 0/25 false acceptance) | High | Evidence gate, temporal/jurisdiction checks, verbatim quotes, polarity minimal pairs, high-impact → human, reviewer approval | Small benchmark; not live-validated after repairs |
| Misleading citation | Readers | Low (60/60 correct) | High | Quotes must be verbatim substrings of the selected passage; wrong-document headlines rejected | Benchmark only |
| Evidence freshness / outdated or superseded notices | Voters | Medium | High | Effective dates, supersession edges, correction-aware authority, "outdated" label, stale flag on matches (>30 days) | Depends on reviewers recording supersession |
| Incomplete evidence | Voters | High (few documents approved) | Medium | Abstain; never infer falsehood from absence | Coverage limited to approved documents |
| Bias against language/group (brief risk "bias against dialects") | Hausa, Yoruba, Igbo and Pidgin speakers | Medium | Medium | Diacritic folding, seed vocabulary, normal-priority floor; per-language metrics published | Yoruba weakest (F1 0.74); ha/yo/ig matching mostly needs translation (offline glossary improves ranking only; held-out recall 0) |
| Synthetic organiser data mistaken for genuine election information | Voters, reviewers | Low | High | Kept under `backend/tests/` only; checksum-pinned; application code never reads it (test); synthetic documents never support a verdict, even approved or mistyped (test: 0/300); results labelled synthetic | None known; a future demo must label it on screen |
| Political bias | Parties, candidates, voters | Low | High | No identity features; name-swap neutrality test; same gates for everyone; balanced eval sets | Gemini extraction could still behave differently on names (not measured) |
| Privacy breach / re-identification | Uploaders | Low | High | Auth required; private object storage; 30-day purge and redaction; matching reads only published public reports (an earlier unreviewed design leaked private claims and was removed); no media or metadata in logs | Local demo database holds staged data; production storage config pending |
| Misuse by bad actors (brief risk "misuse of your detector to attack opponents") | Opponents, journalists | Medium | Medium | No public "fake" labels; matches reviewer-only; published reports require evidence and a reviewer; no person-level profiling | A reviewer could still act in bad faith (audit log records actor) |
| Adversarial manipulation (brief risk "adversarial evasion") | Voters | Medium | Medium | Rules are transparent but conservative (vetoes); typo/abbreviation normalisation; prompt-injection text is treated as data | Novel phrasing evades triage; antonym and predicate changes fooled matching 6/100 |
| Prompt injection in uploads or documents | System integrity | Medium | Medium | Judge sees only gate-selected passages; output schema validation; quotes verified; live run dropped an injected instruction | Not exhaustively red-teamed |
| Hallucination by the language model | Readers | Medium (model-dependent) | High | Grounding and citation validation reject unsupported output; abstain otherwise | **Never zero**; no accuracy guarantee |
| Manipulated media | Voters | High | High | Separate provenance report, C2PA presence, investigation steps; no fake/real verdict | **No deepfake detection**; C2PA signatures not verified |
| Credential compromise | Service, budget | **Occurred** (Gemini/JEV keys treated as compromised) | High | Redaction in URLs, headers, exceptions and Celery; secret scan found 0 hits in git history; `.gitignore` covers env, logs and evidence | Production Gemini is configured (verified 2026-12-17); owner must confirm the previously compromised Gemini/JEV credentials were revoked and replaced |
| Unauthorised publication | Public | Low | High | RBAC, server-verified tokens, 403 for public users (live run), dev auth refused in production | Depends on JWT issuer configuration in production |
| Rate-limit bypass / abuse | Service | Medium | Medium | Redis rate limits on submissions, QA and voice; 429 envelope with Retry-After | Proxy-header handling behind a load balancer still to configure |
| Provider failure / quota exhaustion | Users | **Occurred** (budget exhausted) | Medium | Bounded retries, typed errors, `REVIEW_REQUIRED` fallback; production refuses mock mode | Production Gemini is configured and live questions were answered from approved INEC documents on 2026-12-19; budget/provider quota remains a residual risk |
| Over-reliance by users | Voters, reviewers | Medium | Medium | "Preliminary — pending human review" labels, reasons and uncertainty shown, priority notice "not a verdict" | Behavioural, not measured |

### Previous independent benchmark failures and status
| Finding | Status |
|---|---|
| Evidence gate accepted 9 of 14 unanswerable questions | **Fixed:** 0/14; answerable acceptance unchanged at 40/58 |
| Negative-claim polarity (negated false claim could be supported) | **Fixed and guarded:** minimal-pair tests pass; 0 supported↔false flips |
| Wrong citations (2/22) | **Fixed:** 60/60 correct in the latest run |
| Party-register asymmetry (sentence split at "Hon."/"Dr.") | **Fixed** |
| Matching negation flips (v1 first run: 2/8 matched) | **Fixed:** 0/8 (v1), 0/5 (v2) |
| Triage buried non-English claims (v1: 13/28 urgent → low) | **Mitigated:** floor and vocabulary; v2: 3/25 urgent → low |
| Matching predicate changes (v2: 6 false matches) | **Open; mitigated** by reviewer-only must-confirm display |
| Independent code review (2026-12-12): decimals truncated, sentence-initial/ALL-CAPS party names ignored, Yoruba/Igbo negation lost, crash on a 5,000-digit number, review-queue starvation, broken report link | **Fixed with regression tests**; v2 re-run 3 false matches (contaminated, see Evaluation report) |
| Triage treats state names as specific but not towns (review finding) | **Fixed:** any "in/at <Place>" counts |
| Reach counts submissions, not distinct people | **Open, disclosed:** one account can add up to +10 priority (rate-limited); never affects truth |
| Unreviewed earlier "Track 1" code leaked other users' private claims | **Removed** at the owner's instruction; the new matcher uses published reports only (tested) |
| Remaining false abstention (≈39%) | **Open** |

## 3. Privacy and data protection
- **Personal data collected:** account subject identifier, submitted content (may contain personal data the user includes), timestamps. No profiling.
  Where email sign-up is enabled, the email address and password are held by the identity provider (Supabase), not by
  InfoTrust. Voice questions are sent as audio to the online speech provider (ElevenLabs, or Google Gemini) for
  transcription, under that provider's own data terms. ElevenLabs keeps request history (audio, transcripts and the
  spoken answer text) by default; its zero-retention mode is enterprise-only and is requested only when
  `ELEVENLABS_ZERO_RETENTION=true`.
- **Lawful basis (NDPA 2023):** the user's request to verify content (consent at submission), minimised to what verification needs.
- **Minimisation and access:** submissions and preliminary results are visible only to the uploader and authorised
  reviewers. Matching and published reports contain only reviewed, published claim text.
- **Retention and deletion:** private media objects are deleted, and submission text, URLs and derived private documents
  are redacted, after 30 days (`PRIVATE_UPLOAD_RETENTION_DAYS`, scheduled every 6 h).
- **Security:** magic-byte validation, size limits, idempotency, rate limits, no media or metadata values in logs, and
  credential redaction. Secrets live in untracked `.env` files.

## 4. Known limitations
- Cannot detect deepfakes or voice clones. Cannot verify C2PA signatures. Cannot tell whether media is authentic.
- Verifies only against **approved** documents; currently **no genuine document is approved**, so live verdicts on real
  elections are not yet possible. Synthetic evidence is blocked from supporting verdicts by design.
- Languages: English supported; Pidgin partial; Hausa, Yoruba and Igbo experimental. Matching for ha/yo/ig mostly
  needs translation: the offline glossary (not reviewed by native speakers) improves ranking of short questions only; held-out recall stays 0. Typed QA auto-detects the five language codes and translates validated answer statements back into the question language with a machine-translation caveat; English frames (headlines, caveats, clarification prompts and source lines) remain English-only until native review. Voice: English supported; Pidgin and Yoruba are experimental; Hausa and Igbo are unsupported; none passed end-to-end live voice testing.
- The voice waveform is tested only in Chromium with synthetic audio, not with a physical microphone or in Safari/Firefox.
- Live ElevenLabs voice is configured in production (verified 2026-12-17), but end-to-end live voice acceptance and live
  Supabase sign-up/sign-in were not exercised in the test environment; both are covered by unit tests with mocked HTTP
  clients only.
- Triage is rule-based: it misses unfamiliar phrasing, and its scores are a review order, not a probability.
- Matching is lexical: it misses heavy shorthand and is fooled by predicate changes that keep the same words
  (blind v3: 5 of 77 hard negatives matched — partial overlap 2, antonym 1, speaker 1, modality 1 — unchanged by `match-v2`).
- The organisers' datasets are fictional and synthetic. They are used only in offline evaluation, never shown as real
  election information or official results, and never admitted to the evidence corpus.
- Fact-checking abstains often (≈39% of answerable claims even with an ideal judge).
- No complete live-provider acceptance run: production Gemini is configured and live questions were answered from approved INEC documents on 2026-12-19 (14 approved documents, INEC only), but claim checking has not run there. Claim
  submission is hidden on the public site because its queue and workers are not running. No multi-client load test. No human time study. No WCAG audit.
- Not evaluated on real WhatsApp data, by design.

## 5. Conditions for further testing
Before any pilot: (1) confirm the previously compromised Gemini and JEV keys were revoked and replaced and set a budget cap; (2) authorised reviewers approve
genuine evidence; (3) confirm with the organisers the boundary on reading public INEC pages; (4) independent security
review (auth/JWKS configuration, uploads, rate limits behind a proxy, storage); (5) legal and data-protection review
(NDPA 2023, electoral law); (6) native-speaker labelling and review for Hausa, Yoruba, Igbo and Pidgin, with at least
200 items per language for useful confidence intervals; (7) a consented reviewer time study with partner fact-checkers;
(8) a live-provider acceptance run on at least 100 human-labelled real claims; (9) partner sign-off and staged deployment
with monitoring and rollback.

## 6. Statement
"This prototype is not approved for operational electoral deployment." Participation in or winning the AI4Elections
hackathon does not authorise operational electoral use, and no institution has endorsed InfoTrust.

Signed: Chibueze Charles Maxwell, Project Lead & AI Engineer, on behalf of Team NKWERA — InfoTrust, AI4Elections Track 1
(AI and Trustworthy Electoral Information), 13 December 2026.
