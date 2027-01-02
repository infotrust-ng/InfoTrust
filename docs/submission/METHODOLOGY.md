# Methodology — InfoTrust

Approach, data and evaluation method. Implemented behaviour is stated as implemented. Future work is marked **(future)**.

## 1. Architecture
```mermaid
flowchart LR
  U[Citizen / journalist<br/>PWA] -->|text, link, image, PDF,<br/>voice note, video| API[FastAPI /api/v1<br/>auth, rate limits, magic-byte checks]
  API --> S3[(Private object storage<br/>30-day retention)]
  API --> Q[[Redis + Celery queues<br/>default · media · crawl · notifications]]
  Q --> X[Claim extraction<br/>Gemini multimodal / mock in tests]
  X --> D[(PostgreSQL<br/>claims, evidence, assessments,<br/>reports, audit_events, outbox)]
  X --> MA[Media provenance report<br/>metadata + C2PA detection<br/>+ investigation steps]
  D --> R[Retrieval over APPROVED documents<br/>+ published reports]
  R --> G[Deterministic evidence gate<br/>temporal · jurisdiction · election type ·<br/>fact frames · polarity]
  G --> J[Grounded assessment<br/>JEV is the only judge<br/>+ deterministic checks]
  J --> PRE[Private preliminary result<br/>uploader + reviewers only]
  D --> T[Triage priority 1A<br/>harm · check-worthiness · reach]
  T --> RQ[Reviewer queue]
  D --> M[Claim matching 1B<br/>published reports only]
  M --> RQ
  RQ -->|authorised reviewer decides| P[Publication<br/>append-only versions]
  P --> H[RFC 8785 + SHA-256 manifest]
  H --> B[Merkle batch → Arbitrum One anchor<br/>when relayer key configured]
  P --> F[Public feed + report page<br/>+ verify endpoint]
```

## 2. Pipeline, step by step
1. **Submission.** Authenticated users only. JSON with strict base64 for media, magic-byte validation, 20 MB limit,
   `Idempotency-Key`, and Redis rate limits on submissions, QA and voice. Media goes to private object storage and is purged or redacted after
   `PRIVATE_UPLOAD_RETENTION_DAYS` (30) by a scheduled task.
2. **Claim extraction and decomposition.** Gemini (`gemini-3.5-flash-lite`, pinned) extracts atomic claims from text,
   OCR'd images and PDFs, and transcripts of audio and video. It returns a structure (proposition, speaker, attribution,
   negation, modality, dates, quantities, jurisdiction, election type). Abstained triage goes to a human queue without
   fabricating claims (`GET /review/unextracted`). The claim text is stored in its original language; translation only
   seeds English search terms.
3. **Triage (1A)** — `app/services/claim_triage.py`. Deterministic rules score *harm if false*:
   | Category | Weight |
   |---|---|
   | Participation disruption (postponement, relocation, stay at home, fake voting methods) | 50 |
   | Violence or safety | 50 |
   | Results integrity | 30 |
   | Vote buying or ballot secrecy | 30 |
   | Candidacy change | 30 |
   | Impersonation or synthetic media | 30 |
   | Voting procedure | 15 |

   The score then adds call to action (+10), recorded impact (+10) and reach from duplicate submissions
   (≤ +10, logarithmic, labelled "says nothing about truth"). Opinions, predictions, conditionals, satire, questions
   and vague hearsay are recognised as not directly fact-checkable and down-weighted. Hearsay or questions that still
   name a specific harmful event stay at full priority. Every point comes with a reason a reviewer can read.
   **Neutrality:** no party, candidate or identity features; a test swaps 10 party and candidate names and requires
   identical output. **Language floor:** factual electoral claims in Hausa, Yoruba or Igbo (thin rule vocabulary) are
   not placed below "normal" (opinions and predictions can still be "low"). The reviewer queue considers the 200 oldest
   and the 200 newest pending items (bounded work; a new urgent claim is visible during a backlog) and orders them by
   priority plus a capped, disclosed waiting bonus (+1 per 6 h, at most +30), so long-waiting items rise. With more than
   400 pending items, items in the middle of the backlog wait until the backlog shrinks. Reach counts submissions, not
   distinct people, so repeated resubmission by one account can add up to +10 (rate-limited).
4. **Claim matching (1B)** — `app/services/claim_matching.py`. The corpus is the public payload of the latest version of
   each published, public report, so it contains no private data. Similarity combines character trigrams (for typos)
   and content words, with abbreviation, misspelling, number-word and Pidgin normalisation. A small offline glossary
   (`app/services/claim_lexicon.py`, `match-v2`) maps common Hausa, Yoruba, Igbo and Pidgin election terms, numbers,
   days and months to English words first; it also adds negation cues written without tone marks and hedging words
   ("iya", "lè", "nwere ike"). It applies only when the text has at least two glossary hits in one language, never
   hides tense, negation or modality words from the guards, and exempts from the name guard only words inside a matched
   multi-word glossary phrase — never lone glossary words (which may be places or surnames, such as Gano or Bude),
   numbers or its pronoun list. Three independent review rounds found bypasses in earlier drafts (33 pairs, now
   regression tests); other bypasses may remain, so matches stay reviewer-only.
   **Vetoes:** a different
   count of negation cues, antonym pairs (late/on time…), numbers or amounts, dates, Nigerian states, named entities and
   speakers (capitalised names, including sentence-initial and ALL-CAPS names that are not common words), one or two
   key words swapped for different words ("APC won…"/"PDP won…"), election type, or modality (may/plans to/if). Negation
   cues are counted for English, Pidgin, Hausa, Yoruba and Igbo on both sides before accents are removed. The corpus is
   the newest 2,000 published reports; older ones are not matched. Matches go to **reviewers only**, carry
   the earlier label and publication date, are flagged stale after 30 days, and always say `reviewer_must_confirm`.
   Matching earlier fact-checks (1B) is kept separate from retrieving supporting documents (step 5).
5. **Evidence retrieval.** PostgreSQL full-text search over **reviewer-approved** documents and published reports. Each
   source gets a transparent authority class (`primary_official`, `official_correction`, `reviewed_fact_check`,
   `reviewed_secondary`, `unknown`, `unreviewed`, and `synthetic` with weight −100, which cannot support a real verdict). Structure-aware
   passages keep change and scope notices. Calendar tables are read row by row.
6. **Evidence gate** — `evidence_gate.py`, `temporal_eligibility.py`, `fact_grounding.py`. These deterministic checks
   decide whether any passage is *eligible*: it must be in force at the claim's time (effective dates, supersession,
   corrections), match the jurisdiction and election type, and bind the asked fact through fact frames. Missing evidence
   leads to abstention (`UNVERIFIED`/`INSUFFICIENT_EVIDENCE`), never to "false".
7. **Assessment and validation** — `claim_verification.py`. **JEV** (TypeSafe System One, pinned `jev-1.14.0`) is the
   only judge and sees only gate-selected passages. Gemini extracts and translates claims but does not judge them.
   JEV's citation must come from the selected set. Deterministic checks then send a verdict to human review when it
   disagrees with a grounded value, when a date or number is missing from the cited passage, and for negated claims it
   cannot confirm, multi-part claims and unverified speakers. High-impact claims always require human review. If JEV is
   off or fails, the claim goes to a person. The published evaluation results were measured with the earlier Gemini
   judge and do not describe JEV.
8. **Preliminary result.** Visible only to the uploader and reviewers, labelled "Automated preliminary check — pending
   human review". It is never shown publicly.
9. **Human review.** RBAC (`reviewer`, `admin`). Reviewers approve evidence documents against an exact review digest,
   approve or reject assessments (with a final label for `REVIEW_REQUIRED`), and publish. Corrections create new versions
   with a required reason. Every action writes `audit_events`.
10. **Publication and integrity (1C).** Append-only `report_versions`. Each manifest is RFC 8785 JCS + SHA-256 with
    domain separator `ELECTION_REPORT:v1`. A transactional outbox requests anchoring, a Celery batcher builds Merkle
    roots, and `ReportIntegrityAnchor` on **Arbitrum One (42161)** stores them (Sepolia 421614 was used in testing). The
    public `POST /reports/{id}/verify` and a CLI recompute the hash and Merkle proof, and any change gives a mismatch.
    Publication never waits for the chain.
11. **Media provenance (1D)** — `media_authenticity.py`, kept separate from factual verification. Covers EXIF, PNG text,
    XMP, ffprobe container tags and PDF info; detects AI-generator software tags and C2PA manifest presence (signatures
    **not** verified: no SDK installed). It adds fixed investigation steps per media type. It produces no fake/real score
    and uses no detector.
12. **Voice (online only).** A voice-first orb (button or `V`): microphone capture, started only by a click → online
    transcription by ElevenLabs Scribe, told the language once it is known → the same grounded QA path as typed questions
    → online speech of the exact validated answer text, bound to an HMAC speech token (ElevenLabs). There is no second speech
    service: if this one fails, the person is told and can type.
    The person can talk over the answer. **Languages:** a question may be spoken in English, Pidgin, Hausa, Yoruba or Igbo.
    Each language's voice has its own switch and only English is on by default; the other four are answered in writing, in
    their own language. If the words are none of the five languages, nothing is answered and the person is asked to repeat.
    A translated answer must keep every number, date, name and "not" of the checked English answer; otherwise the English
    answer is given. Five common questions are prepared in every language. In the four Nigerian languages, words that are nearly
    but not exactly one of them lead to “Did you mean …?”, and to an answer only after a yes; a question with a “not” more or less
    is a different question. The five questions, and the yes and no, can also be tapped; a tapped question sends no sound. Prepared texts are used only after a native speaker's approval, which ends when the text or its
    INEC page changes. In the four Nigerian languages a native speaker's recording is played, with written consent; other answers are shown in
    writing, unless a native speaker has approved the computer voice of that language. Igbo is never spoken by a computer. No voice is cloned. On the live site a Nigerian language is spoken only after at least three real speakers have tried its five
    questions without a wrong answer. **So far no text is approved, there are no recordings and no language has passed**; these
    voices are **experimental**, tested with computer-made voices only.
    The optional ElevenLabs Conversational AI mode may only answer through a secret-protected tool that calls the same
    QA path. There is no offline speech pack, local speech model or browser speech synthesis.
13. **Grounded question answering.** Typed questions are auto-detected across `en`, `pcm`, `ha`, `yo` and `ig` when no
    language is selected. Retrieval uses the original question plus English rewrites/translation; validated answer
    statements are translated back into the question language with a `machine_translation` caveat. English frames
    (headlines, caveats, clarification prompts and source lines) remain English-only in typed search until native review.
    An answer whose source gives a last date that has passed now says so and refers to INEC.

## 3. Data used
Organiser starter data (`misinformation_claims_synthetic.jsonl`) and the organisers' multilingual voter FAQ
(`voter_info_faq_multilingual.csv`), both pinned by SHA-256 to the organisers' repository at `47ea94a` and evaluated
offline by `tests/evals/official/run_official_eval.py`; the other organiser files (results, anomalies, polling,
logistics, survey, incidents) belong to Tracks 2–5 or are out of scope and are not used. Organiser data is fictional: it
lives only under `backend/tests/`, application code never reads it (tested), and it is never admitted to the evidence
corpus — synthetic documents cannot support a verdict even when approved or mistyped (tested). Three blind synthetic
held-out sets written by independent agents (Track 1 triage and matching; v3 for matching `match-v2`), and the project's fact-check, fact-grounding, temporal and RAG benchmark
fixtures. Real public INEC pages were fetched once (17 pages, rate-limited, 2026-12-11) for the owner's review. The
benchmark uses them with simulated approvals inside an isolated test database; the repository keeps only a metadata
manifest and hash-checked quote references (full text withheld while the licence is unconfirmed). In the live application, 14 INEC documents were approved by 2026-12-19; the benchmark does not use those approvals. See `DATASHEET.md`.

## 4. Evaluation method
- **Separation of data:** implementer-written unit examples are kept apart from blind held-out sets. Rules were frozen
  before each held-out run. Held-out v1 failures were analysed, so v1 became development data; a new blind v2 set was then
  commissioned for acceptance. Labels were never edited. Checksums are in each set's `SHA256SUMS`.
- **Metrics:** precision, recall and F1 per language with Wilson 95% CIs; priority-band agreement; simulated
  time-to-triage (items read until 50/80/100% of target claims are found, compared with arrival order and `spread_score`);
  matching equivalence P/R/F1 by variation; negation sensitivity; Recall@1/3 and MRR against all anchors; hard-negative
  false-match rate. Fact-checking: verdict macro-F1, per-class P/R, false acceptance, false abstention, citation
  correctness, contradiction detection, and gate acceptance measured separately from verdicts.
- **Voice:** simulated conversations use the real session, speech detector and backend code with scripted language and speech
  services, computer voices and simulated echo and noise. Paid tests with the real speech services are small, capped in
  calls and dollars, and use computer voices only. No person has been recorded. Results: `EVALUATION_REPORT.md` §4h.
- **Typed questions with the real model:** 100 questions and the rules for right, safe and wrong were frozen in Git before the first request. Only
  first-run results are reported, and a stopped run may only ask what it has not asked yet. Results so far: §4i.
- **Providers:** routine tests use mocks and recorded responses. No complete live-provider acceptance result is
  claimed: production Gemini is configured and live questions were answered from approved INEC documents on 2026-12-19, but claim checking has not run in production, and the previously compromised credential
  and exhausted budget remain risk factors until replacement is confirmed.
- **Reproduce:** `cd backend && python tests/evals/track1/run_track1_eval.py heldout_v2`; `python tests/evals/factcheck/run.py --claims-mode verifier --provider offline|label-oracle`.

## 5. Future work
Native-speaker review of the Pidgin, Hausa, Yoruba and Igbo wording and voices, and trials with real people on real phones
**(future)**. Validated C2PA signature verification (c2pa SDK) and publisher-side manifest signing **(future)**. Translation-backed
matching and triage for Hausa, Yoruba and Igbo, validated by native speakers **(future)**. Embedding-based matching once a
labelled archive exists **(future)**. A reviewer time study with consenting fact-checkers **(future)**. A validated
synthetic-media detector, only after independent evaluation **(future)**.
