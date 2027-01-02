# Model / System Card: InfoTrust

## Summary
InfoTrust is an electoral claim-verification **system**, not a single model. It extracts claims from multimodal
submissions, ranks them for human review, matches them to earlier published fact-checks, retrieves approved evidence,
produces evidence-grounded **preliminary** assessments, and publishes only human-approved reports with verifiable
integrity hashes.
- **Components:** Google Gemini `gemini-3.5-flash-lite` (pinned; multimodal claim extraction, translation and question answering).
  Voice: ElevenLabs is the only speech service. `scribe_v3` hears all five languages; `eleven_multilingual_v2` speaks English. In Pidgin, Hausa,
  Yoruba and Igbo only native speakers' approved recordings of the prepared answers are meant to be played, and other answers are shown in writing; there are
  no recordings yet, so these languages are silent. ElevenLabs voices for Pidgin (`eleven_multilingual_v2`, an English voice), Hausa and Yoruba (`eleven_v3`) are
  experimental and **off** until a native speaker approves them. Igbo is never spoken by a computer. The speech service never writes the answer, it only transcribes
  and reads the validated QA answer. (Provider names are disclosed here for responsible-AI transparency; the UI itself is branded InfoTrust Voice.)
  TypeSafe JEV `jev-1.14.0` (the only judge of claims; with it off, every claim goes to a person. Published evaluation
  results were measured with the earlier Gemini judge). Deterministic rules: triage `triage-v1`,
  matching `match-v2` (lexical, with an offline Hausa/Yoruba/Igbo/Pidgin election glossary), evidence gate, temporal eligibility, fact grounding, citation validation. Media metadata inspection.
  RFC 8785 / SHA-256 / Merkle integrity, with an Arbitrum One anchor contract.
- **Version / date:** AI4Elections submission build, 2026-12-12 (triage `triage-v1`, matching `match-v2`); voice and
  languages updated 2026-12-29.
- **Authors:** InfoTrust team, with AI coding assistants (see the README disclosure).
- **No model was trained or fine-tuned** by the team.

## Intended use
- **Primary users:** fact-checkers and newsroom verification desks (reviewers), CSOs and observers, and voters who submit claims.
- **Intended tasks:** prioritise incoming electoral claims, find repeats of published fact-checks, gather approved
  evidence, draft evidence-grounded assessments for human review, publish reviewed reports with a tamper-evident record,
  and guide users through checking media provenance.
- **Out-of-scope uses (prohibited):** declaring or predicting election results; deciding voter eligibility; sanctioning,
  removing or publicly labelling any person's speech without human review; voter persuasion, campaign messaging,
  microtargeting or political-opinion profiling; ranking or verifying claims differently by party, candidate, ethnicity,
  religion or region; using the triage score as a truth score; presenting preliminary output as a verdict; declaring media
  "fake" or "real"; attacking opponents with the tool; any use against live electoral systems.

## Training and data
No training. The models are used as provided by their vendors. Rules were developed on implementer-written examples and
on held-out v1 (after its first run). The matching glossary was built from general vocabulary and the official FAQ
development rows 001–010. Evaluation data (see `DATASHEET.md`): organiser synthetic starter claims (300,
en/pcm-labelled, CC BY 4.0); the organisers' multilingual voter FAQ (20 questions in en, pcm, ha, yo, ig; CC BY 4.0);
blind held-out v3 (160 matching pairs); blind held-out v1 (120 + 80) and v2 (150 + 100) in en, pcm, ha, yo, ig and mixed, all
synthetic and agent-labelled; project fact-check benchmark (110 claims, 72 questions) whose **evidence** is a private,
hash-checked snapshot of 17 real public INEC web pages (only a metadata manifest is redistributed; no full text is in this
repository). **Synthetic share of labelled evaluation data: 100%** — every label is organiser-supplied or agent-written,
not human-verified. The real INEC pages are evidence documents, not labels. Separately from this benchmark, 14 INEC documents
had been approved for citation in the live application by 2026-12-19.
Known gaps: no human-verified labels, little native-speaker validation for ha/yo/ig, and no real WhatsApp corpora (by
design: personal data).

## Evaluation
Triage check-worthiness, held-out v2 (acceptance, run once, rules frozen):

| Slice (language/region/group) | n | Precision | Recall | F1 | Notes |
|---|---|---|---|---|---|
| All | 150 | 0.76 | 0.94 | 0.84 | recall 95% CI 0.86–0.97 |
| English (en) | 45 | 0.74 | 1.00 | 0.85 | |
| Nigerian Pidgin (pcm) | 30 | 0.70 | 0.88 | 0.78 | |
| Mixed / code-switched | 20 | 0.79 | 1.00 | 0.88 | |
| Hausa (ha) | 19 | 0.90 | 0.90 | 0.90 | seed vocabulary + language floor |
| Yoruba (yo) | 18 | 0.70 | 0.78 | 0.74 | lowest; recall CI 0.45–0.94 |
| Igbo (ig) | 18 | 0.83 | 1.00 | 0.91 | author least confident in Igbo labels |
| Claim matching, all pairs | 100 | 0.70 | 0.29 | 0.41 | acceptance run; 0/5 negation flips matched; ha/yo/ig recall 0 |
| Claim matching, post-review re-run (contaminated) | 100 | 0.77 | 0.21 | 0.33 | stricter vetoes after independent review; 3 false matches |
| Claim matching `match-v1`, blind v3 (sealed baseline) | 160 | 0.77 | 0.20 | 0.32 | 5 hard-negative false matches; ha/yo/ig recall 0 |
| Claim matching `match-v2` first draft, blind v3 (run once, rules frozen) | 160 | 0.78 | 0.22 | 0.34 | same 5 false matches; review then found guard bypasses |
| Claim matching `match-v2` shipped, v3 re-run (contaminated) | 160 | 0.77 | 0.20 | 0.32 | same 5 false matches; 0/17 negation flips; ha/yo/ig recall 0 |
| Official FAQ held-out 011–020, ha / yo / ig → English | 10 each | — | Recall@1 0.2 / 0.1 / 0.2 shipped (`match-v1`: 0.0 / 0.0 / 0.1) | — | ranking only: 0 accepted, 0 wrong |
| Fact-check verdicts, ideal judge | 110 | 1.00 (each definitive class) | 0.50–0.67 | macro 0.64 | 0/25 false acceptance; 60/60 citations |

Test-set construction: blind agents with no access to code. v1 became development data after its failures were analysed,
and v2 was used for acceptance. Leakage checks: checksums, rules frozen before the run, labels never edited. Baselines: arrival order and
`spread_score` for triage (InfoTrust reaches 50% of urgent claims after 16 reads vs 73); offline vs ideal judge for
verdicts. Full details: `EVALUATION_REPORT.md`.

**Voice, real services, 2026-12-27** (computer-made questions, one or two sentences a language; far too few for a rate):

| Language | Words heard, with no language hint | What the person got | Voice by default |
|---|---|---|---|
| English | all, 2 of 2 sentences | the right date | **on** |
| Nigerian Pidgin | all, 2 of 2 sentences | the right date, but in English: the translation service failed | off, written |
| Hausa | 33% and 76% | "not found", twice | off, written |
| Yoruba | none (written down as Dutch and Hebrew) | "I can only help with election questions", twice | off, written |
| Igbo | 84% and 100% | a question back; "not found" | off, written |

When the speech service was told which language to expect, the average for the same four Hausa and Yoruba recordings rose from 19%
to 69% of the words. No answer lacked an approved source and no number was changed. **No native speaker has checked any of
the four languages, and no real person or phone has been tested.** Details: `EVALUATION_REPORT.md` §4h.

**Five prepared questions in each language, 2026-12-29** (computer voices, ElevenLabs listening, told which language to expect):

| Language | Words heard | Recognised | “Did you mean …?” | Usual search | Wrong question |
|---|---|---|---|---|---|
| Nigerian Pidgin | 90% | 3 of 5 | 0 | 2 | **0** |
| Hausa | 70% | 1 of 5 | 3 | 1 | **0** |
| Yoruba | 67% | 3 of 5 | 2 | 0 | **0** |
| Igbo | 88% | 2 of 5 | 3 | 0 | **0** |

**Typed questions in the four languages, 2026-12-29** (176 new questions, real INEC pages, *scripted* model and translator): on the first
run 34 of 44 were right in Pidgin, 28 in Hausa, 28 in Yoruba and 27 in Igbo. The search was repaired afterwards. A test with the real model
stopped after 12 of 100 new questions, all English (6 right, 5 not answered, 1 right answer that the fixed marking rule counted as wrong), so its understanding of the four languages has
not been measured. Details: `EVALUATION_REPORT.md` §4i.

## Error analysis
- **False positive** (a harmless or legitimate post placed high): reviewer time is spent. No content is removed or
  labelled, so the speaker is not harmed.
- **False negative in triage** (urgent claim placed normal or low; 10/25 in v2): a harmful falsehood is checked later.
  Voters bear this. Mitigations: language floor; reach still raises priority; the queue considers the oldest and newest pending items and adds a capped waiting bonus, so long-waiting items rise (with more than 400 pending, mid-backlog items wait).
- **False match** (6/100 in v2 acceptance, 3/100 after the review fixes; predicate changes): a reviewer could be pointed to the wrong earlier report.
  Mitigations: reviewer-only display, must-confirm, label and date shown, never automatic.
- **Missed match** (recall 0.29): duplicated reviewer effort, but safe.
- **Misheard speech:** a question that is not understood must not be answered. The app then asks again. A lost "not" is the most
  dangerous case: one Yoruba test question lost it with every service tried, and the app asks for it to be repeated. As a backup, the five
  prepared questions can be tapped on the voice screen, and “Did you mean …?” has a Yes and a No to tap.
- **Wrong verdict:** no supported↔false flips and no definitive verdict without eligible evidence in the benchmark.
  The dominant error is **false abstention** (39% with an ideal judge). Users bear the lost usefulness; nobody is
  wrongly labelled.

## Fairness and bias
- **Political neutrality:** rules contain no party or candidate features. A test swaps 10 party and candidate names
  (including fictional and real party acronyms) across 4 templates and requires identical scores and kinds. The blind
  sets balance Party A–E across labels. The same evidence standards apply to every party.
- **Language:** v1 showed that Hausa, Yoruba and Igbo claims sank to "low" (bias against non-English text). Fix: diacritic
  folding, a small seed vocabulary, and a floor so electoral claims in those languages are at least "normal". On v2, Yoruba
  is still weakest (F1 0.74). Matching rarely works for ha/yo/ig without translation: the offline glossary helps on short
  questions it covers, not on full sentences (v3 recall 0 for ha, yo and ig).
- **Popularity:** reach never changes truth and adds at most 10 points. On the official set, sorting by `spread_score`
  was no better than arrival order.
- **Voice:** English speakers get spoken answers; the others get written ones until a native speaker approves their voice. This
  is unequal, above all for people who cannot read, and is stated openly rather than offering speech nobody has checked.
- Not tested: dialect variation within languages, accents, regional naming variants, and gender or disability groups (no such
  features are used).

## Uncertainty and abstention
- Verdicts: the deterministic gate must select eligible evidence, or the result is `UNVERIFIED`/`INSUFFICIENT_EVIDENCE`.
  Model confidence below 0.65, conflicting evidence, high-impact claims, mock output or provider failure gives
  `REVIEW_REQUIRED`. JEV proposes a verdict but publishes nothing. No model confidence can override the gates.
- Triage and matching are deterministic, so no probability is produced and calibration does not apply. Uncertainty is
  expressed through readable reasons, vetoes and the must-confirm rule.
- Abstention rates: fact-check false abstention 39% (ideal judge); question gate refuses 18/58 answerable and 14/14 unanswerable.

## Human oversight
Reviewers (RBAC `reviewer`/`admin`, server-verified tokens) approve evidence documents against an exact review digest,
approve or reject assessments, set final labels, publish, and issue corrections with a reason. Every decision writes an
`audit_events` record with the actor. Uploaders see only labelled preliminary output. Nothing is published automatically.
If no reviewer is available, items wait in the queue. Nothing is published and the uploader keeps the preliminary,
non-public result.

## Ethical and legal considerations
Nonpartisan by construction (above). There is no persuasion or targeting feature. Data protection follows **NDPA 2023**
principles: authentication, data minimisation, private object storage, 30-day retention with automatic purge and
redaction, no media content in logs, and credential redaction. Questions go to outside companies (Google; ElevenLabs for voice) under their
terms; a public service needs a paid Google account (`SAFETY_AND_LIMITATIONS.md` §3). Electoral law: the system does not declare results or
eligibility, and no live electoral system is accessed. Public pages of electoral commissions were read for evidence only. Misuse risks
(using matching to attack opponents, presenting preliminary labels as verdicts, using the tool for profiling) are
mitigated by reviewer-only matching, the private preliminary design, a published-only corpus and the absence of any
person-level profiling.

## Maintenance
Monitoring: structured logs, a Prometheus `/metrics` endpoint, and readiness checks. Re-evaluation: rerun the Track 1 and
fact-check benchmarks on every change (commands in `EVALUATION_REPORT.md`). Pinned model versions are re-validated
before any change. Retired Gemini models are refused. Rule vocabulary, answer wording and voices for pcm/ha/yo/ig need native-speaker review. Contact:
support@infotrust.ng (project address) or a repository issue.
