# Safety, Privacy and Limitations Statement

Required for submission. Be candid: honest limits score better than hidden ones.

*Draft update of 28 and 29 December 2026 and 1 January 2027 (answers saved on the device, section 3): voice, languages, and which documents are approved. The signature in section 6 is from
13 December 2026 and covers the earlier text until the signatory confirms this one.*

## 1. Compliance with hackathon rules
- [x] **No live/institutional system accessed or tested.** There is no integration with, scanning of, probing of or
  automation against any electoral system. One boundary case is disclosed: on 2026-12-11, 17 *public* pages of the INEC
  website (press releases, election calendar, voter guidelines) were fetched once, by an owner-authorised, rate-limited
  read (one request per 10 s, robots checked), as candidate public evidence. Nothing was tested, submitted or logged in. From 2026-12-18
  more public pages were read in the same way, one page at a time and started by hand, for the reviewers of the live site; by
  2026-12-19 they had approved 14 INEC documents. The public repository keeps only a metadata manifest and hash-checked quote references
  for the benchmark (full text withheld while the licence is unconfirmed; see `DATASHEET.md`). The organisers' confirmation that
  reading published public pages is permitted is still open. The crawler is admin-triggered only (no scheduled crawl), and sources stay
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
| Misheard speech or a wrong translation in voice | Voters, above all Hausa, Yoruba, Igbo and Pidgin speakers | High for being misheard (Yoruba 0 of 2 and Hausa partly in the 2026-12-27 trial); lower for a wrong answer (none in that trial) | High | Words that are none of the five languages are never answered; numbers, dates, names and "not" must survive translation, else the English answer is given; only English is spoken by default; "translated by computer" is shown | **Not checked by native speakers**; the checks compare numbers, names and negation, not the full meaning |
| Out-of-date voting information near an election | Voters | Medium | High | An answer whose source gives a last date that has passed says so and refers to INEC | Only works when the source page states the date |
| Voice interrupted by noise | People who depend on voice | Medium | Low–medium | Short sounds are checked on the device; InfoTrust goes on by itself after about 2 s; a tap always works | A cough of a kind not used in tuning was sent to the speech service in 115 of 150 simulated cases (77%) |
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
  InfoTrust.
- **Outside companies:** the words of a question, typed or spoken, are sent to Google (Gemini) to find and translate the answer; Groq is an
  optional backup for English questions. Voice questions are sent as audio to one speech company, ElevenLabs, for transcription, under its own
  data terms; so is the text of an answer that a computer voice reads out. Google does not get the recording of a spoken question; a voice
  note that is uploaded as a claim does go to Google, where claim checking runs. A question that is tapped on the voice screen sends no sound.
  ElevenLabs' terms let it use what it is sent, voices included, to improve its services unless the account switches this off; whether the live account has done
  so has not been checked. Google's terms for **unpaid** accounts let it use what is sent to improve its products and let people
  read it; paid accounts are excluded from that. The tests of 29 December 2026 used an unpaid account and invented questions only. A public
  service must use a paid one; the live account has not been checked. ElevenLabs keeps request history (audio, transcripts and the
  spoken answer text) by default; its zero-retention mode is enterprise-only and is requested only when
  `ELEVENLABS_ZERO_RETENTION=true`.
- **Saved on the person's own device:** so that they can be read without internet, the website keeps the latest 50 questions with
  their answers, and up to 20 questions without an answer, as text in the browser. InfoTrust does not receive this list. The
  person can delete it or switch saving off in "My past questions". A question with what looks like a phone number, NIN or voter card number is
  not saved. Such a number in an answer is saved only if it stands in the official source that the answer cites (INEC's own
  line, for example) and the person did not type it. When the device is online, the numbers of the sources behind the saved answers are sent, to
  learn whether they are still in use, and up to five saved questions about dates may be asked again. **Limits:** anyone who
  uses the same device and browser can read the list, and other private details that a person types, such as a name, are not recognised.
- **Lawful basis (NDPA 2023):** the user's request to verify content (consent at submission), minimised to what verification needs.
- **Minimisation and access:** submissions and preliminary results are visible only to the uploader and authorised
  reviewers. Matching and published reports contain only reviewed, published claim text.
- **Retention and deletion:** private media objects are deleted, and submission text, URLs and derived private documents
  are redacted, after 30 days (`PRIVATE_UPLOAD_RETENTION_DAYS`, scheduled every 6 h).
- **Security:** magic-byte validation, size limits, idempotency, rate limits, no media or metadata values in logs, and
  credential redaction. Secrets live in untracked `.env` files.

## 4. Known limitations
- Cannot detect deepfakes or voice clones. Cannot verify C2PA signatures. Cannot tell whether media is authentic.
- Verifies only against **approved** documents. The live site answers questions from 14 INEC documents (2026-12-19), but
  claim checking does not run there, so there are no live verdicts on real elections. Synthetic evidence is blocked from supporting verdicts by design.
- Languages: English supported; Pidgin partial; Hausa, Yoruba and Igbo experimental. Matching for ha/yo/ig mostly
  needs translation: the offline glossary (not reviewed by native speakers) improves ranking of short questions only; held-out recall stays 0. Typed QA auto-detects the five language codes and translates validated answer statements back into the question language with a machine-translation caveat; English frames (headlines, caveats, clarification prompts and source lines) remain English-only in typed search until native review.
- **Voice languages.** Only English is spoken by default. Pidgin, Hausa, Yoruba and Igbo questions are accepted and answered in
  writing. Their voices are **experimental and off**. They are meant to be native speakers' recordings; a computer voice is used only after a
  native speaker has approved it, and never in Igbo. In a trial on 2026-12-27 with real services and computer-made questions,
  English and Pidgin were heard word for word, Igbo nearly, Hausa partly and Yoruba not at all; two of eight questions were
  answered, and the other six got "not found", a question back or a refusal. Replies took 7 to 22 seconds. On 2026-12-29, with the
  expected language given and five prepared questions in each language, spoken by a computer, 11 of 20 were recognised, 6 led to “Did you mean …?”, 3 to
  the usual search, and none was taken for the wrong question. So mishearing is likely; the five questions can also be tapped. Later repairs were tested with scripted services only. **No native speaker has checked the wording, the translations or the voices.** On the live site a Nigerian language is
  spoken only after at least three real speakers have tried five prepared questions without a wrong answer. None has passed yet.
- **Recorded voices.** InfoTrust can play a native speaker's recording of a prepared answer, only with the speaker's written consent for public
  use. Voices are never cloned or imitated, and recordings and forms stay in private storage. There are none yet.
- **Typed questions in Pidgin, Hausa, Yoruba and Igbo.** 117 of 176 new questions were handled rightly on the first run with a scripted model; the
  search was repaired afterwards. A test with the real model stopped after 12 of 100 questions, all English, so the real model has not been
  measured in these four languages (`EVALUATION_REPORT.md` §4i).
- Voice depends on one outside speech company. When it fails there is no spoken service, only typing.
- Voice has not been tested by real people, with real accents, in noisy places or on real phones. A cough can stop it; very deep or
  very quick voices sometimes cannot interrupt it with one short word (a tap can). The opt-in hands-free wake word is
  experimental: it caught about 73% of the wakes on recordings it had not seen, with about 0.9 false ones an hour on
  synthetic speech and noise. Real Nigerian conversation has not been measured.
- The voice waveform is tested only in Chromium with synthetic audio, not with a physical microphone or in Safari/Firefox.
- Live ElevenLabs voice is configured in production (verified 2026-12-17). Whole voice conversations with real services have been
  tried only in the small trial above. Live Supabase sign-up/sign-in was not exercised in the test environment; it is covered
  by unit tests with mocked HTTP clients only.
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
200 items per language for useful confidence intervals, and a native speaker's approval of each voice before it is turned on; (7) a consented reviewer time study with partner fact-checkers;
(8) a live-provider acceptance run on at least 100 human-labelled real claims; (9) partner sign-off and staged deployment
with monitoring and rollback.

## 6. Statement
"This prototype is not approved for operational electoral deployment." Participation in or winning the AI4Elections
hackathon does not authorise operational electoral use, and no institution has endorsed InfoTrust.

Signed: Chibueze Charles Maxwell, Project Lead & AI Engineer, on behalf of Team NKWERA — InfoTrust, AI4Elections Track 1
(AI and Trustworthy Electoral Information), 13 December 2026.
