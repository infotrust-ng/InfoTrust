# InfoTrust
> Evidence-grounded verification of Nigerian electoral claims, with human review before anything is published.
> **Track:** 1 — AI and Trustworthy Electoral Information (examples 1A–1D) | **Team:** NKWERA | **Status:** Prototype

This prototype is **not approved for operational electoral deployment**. Taking part in, or winning, the AI4Elections
hackathon is not approval for operational use, and no electoral institution has endorsed InfoTrust.

## Problem
Voters, journalists and fact-checkers receive WhatsApp forwards, screenshots, voice notes and videos that make claims about
elections ("the election has been moved to Sunday", "agents are paying N5,000 per vote"). Checking each one by hand means
finding the claim, finding official evidence for the right election, date and place, and writing it up. Reviewers have
limited time and the most harmful messages are not always the first in the queue. See
[`docs/submission/PROBLEM_STATEMENT.md`](docs/submission/PROBLEM_STATEMENT.md).

## What it does (and does not do)
Does:
- Accepts text, links, images, screenshots, PDFs, voice notes and short videos, and extracts individual factual claims.
- Ranks the reviewer queue by **likely harm and check-worthiness** with readable reasons (1A). Party and candidate names
  are ignored, and repetition counts as reach, never as truth.
- Finds **earlier published fact-checks** that state the same claim. A difference in negation, number, date, place, name,
  election type, certainty or a swapped key word vetoes the match, and a reviewer must confirm any reuse (1B). Matching
  is lexical: it is tested mainly in English and Pidgin. A small offline election glossary helps rank some short Hausa,
  Yoruba and Igbo questions next to the right English fact-check, but in held-out tests it produced no accepted
  cross-language match; full sentences in those languages need translation.
- Retrieves **approved** evidence only, checks that its date, election and place apply, and gives a preliminary assessment
  with exact quotations. When the evidence is missing or unclear it abstains.
- Gives media a **separate** provenance report: metadata and C2PA manifest detection, plus investigation steps such as
  reverse image search. It never issues a fake/real verdict (1D).
- Report views are **shareable deep links** (`/reports/<id>`) with working Back/Forward navigation; unsupported paths
  normalise to the portal home.
- Offers a **voice-first interface**: open the orb (button or `V`), speak, and it stops when you pause, checks approved
  evidence, and speaks only the validated answer through the online speech provider. You can talk over it. You may ask in
  English, Pidgin, Hausa, Yoruba or Igbo. **For now only English is spoken aloud**; the others are answered in writing,
  translated by computer. Wake phrase: “Hey InfoTrust”. The text UI is replaced by the orb while a session is open. Voice is
  optional and every flow still works by typing:
  [`Docs/VOICE_FIRST.md`](Docs/VOICE_FIRST.md).
- Publishes only after an authorised reviewer approves. Every published version is hashed (SHA-256 over RFC 8785
  canonical JSON). When a relayer key is configured, versions are batched into a Merkle root and anchored on Arbitrum One
  (chain 42161), so anyone can check that a report was not changed after publication (1C).

Does NOT:
- Declare results, decide eligibility, sanction anyone, or remove or publicly label anyone's speech without human review.
- Persuade voters, profile political opinions or microtarget.
- Detect deepfakes. No synthetic-media detector has been validated, so none is used.
- Prove a claim true by blockchain. The anchor proves a report's integrity, not its factual correctness.
- Access, test or integrate with any live electoral system.

## Demo
- **Demo video (≤3 min, captioned, 1280×720):** [InfoTrust-Captioned-NG.mp4](https://github.com/infotrust-ng/InfoTrust-AI4Elections/releases/download/demo-video/InfoTrust-Captioned-NG.mp4) ([release page](https://github.com/infotrust-ng/InfoTrust-AI4Elections/releases/tag/demo-video)). The script and storyboard are in [`docs/submission/DEMO_VIDEO_SCRIPT.md`](docs/submission/DEMO_VIDEO_SCRIPT.md).
- Evidence package: [`docs/submission/EVALUATION_REPORT.md`](docs/submission/EVALUATION_REPORT.md).

## Quick start (local, safe test mode — no API keys, no external calls)
Tested on Linux with Python 3.14 locally; CI and the Docker image use Python 3.12; Node 24.

```bash
git clone <this repo> && cd <repo>

# 1. Services: PostgreSQL 16, Redis 7, MinIO (S3-compatible private storage)
cd backend
cp .env.example .env          # local template only; never commit .env
#   set in .env for safe test mode:
#   APP_ENV=development  ENABLE_DEV_AUTH=true  AI_MOCK_MODE=true  JEV_ENABLED=false  VOICE_ENABLED=false
#   leave GEMINI_API_KEY, JEV_API_KEY, BLOCKCHAIN_PRIVATE_KEY empty
docker compose up -d postgres redis minio

# 2. Backend
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]' && pip install -e '../blockchain[chain,dev]'
alembic upgrade head
uvicorn app.main:app --reload                       # API on http://localhost:8000, OpenAPI at /docs
celery -A app.workers.celery_app:celery_app worker -Q default,notifications,media,crawl --loglevel=info   # second terminal
celery -A app.workers.celery_app:celery_app beat --loglevel=info                                       # third terminal

# 3. Frontend
cd ../frontend && cp .env.example .env    # VITE_API_URL=http://localhost:8000
npm ci && npm run dev                     # http://localhost:5173
```
Expected result: the portal loads. A submission is accepted (`202`), extracted and listed in the reviewer queue with a
priority and its reasons. In mock mode AI outputs are **deterministic test fixtures, not real model answers**, and they
are labelled as such.

Local reviewer sign-in (development only; refused when `APP_ENV=production`):
```bash
cd backend && python -c "from app.core.config import get_settings; from app.core.security import Role, create_dev_token; \
print(create_dev_token('local-reviewer', Role.REVIEWER, get_settings()))"
```
Paste the token into **Sign in → Reviewer or administrator token**.

### Accounts and sign-in
The API verifies JWTs and never stores passwords. With a Supabase project
configured (`VITE_SUPABASE_URL`/`VITE_SUPABASE_ANON_KEY` in the build plus
`JWT_JWKS_URL`/`JWT_ISSUER`/`JWT_AUDIENCE=authenticated` on the API), the browser
offers real email/password sign-up and sign-in and refreshes sessions before
expiry. Without it, only operator-issued reviewer tokens (and local dev auth) are
offered. Disabled accounts are blocked even with a valid token; auth endpoints are
rate-limited. Full model, Supabase setup and limitations: [`Docs/AUTH.md`](Docs/AUTH.md).
Paste the token into **Sign in → Sign in with a reviewer token**.

Tests: `cd backend && pytest` · `cd blockchain && pytest tests` · `cd frontend && npm run build && npm test && npm run lint` (build first: the bundle checks read `dist/`).
Track 1 evaluation: `cd backend && python tests/evals/track1/run_track1_eval.py heldout_v2`.

### Configuration (names only; see `backend/.env.example`)
| Area | Variables |
|---|---|
| Runtime | `APP_ENV`, `CORS_ORIGINS`, `CORS_ORIGIN_REGEX`, `EXPOSE_OPS` (false hides `/metrics`, `/docs`, `/openapi.json`), `TRUSTED_PROXY_IPS` (per-citizen rate limits behind Render/Railway), `PUBLIC_API_BASE_URL` |
| Database / Redis / Celery | `DATABASE_URL` (PostgreSQL), `REDIS_URL` (Celery broker and rate limits) |
| Uploads | `MAX_UPLOAD_BYTES` (20 MB), `PRIVATE_UPLOAD_RETENTION_DAYS` (30) |
| Auth | `JWT_ISSUER`, `JWT_AUDIENCE` (`authenticated` for Supabase), `JWT_JWKS_URL`, `JWT_DEV_SECRET`, `ENABLE_DEV_AUTH`, `RATE_LIMIT_AUTH_PER_MINUTE`; frontend: `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` |
| AI (Gemini) | `AI_MOCK_MODE`, `AI_TEXT_TRIAGE_ENABLED`, `AI_CLAIM_EXTRACTION_ENABLED`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_MODEL_VERSION`, `GEMINI_PROMPT_VERSION`; optional backup for English questions: `GROQ_API_KEY`, `GROQ_MODEL` |
| JEV (the only claim judge) | `JEV_ENABLED`, `JEV_ENDPOINT`, `JEV_API_KEY`/`TYPESAFE_API_KEY`, `JEV_MODEL`, `JEV_VERSION` |
| Retrieval | `RETRIEVAL_TIMEOUT_MS`, `RETRIEVAL_MAX_ATTEMPTS`, `RETRIEVAL_CANDIDATE_LIMIT` |
| Blockchain | `BLOCKCHAIN_RPC_URL`, `BLOCKCHAIN_CHAIN_ID` (42161), `BLOCKCHAIN_CONTRACT_ADDRESS`, `BLOCKCHAIN_PRIVATE_KEY`, `BATCH_*` |
| Voice (online only) | `VOICE_ENABLED`, `VOICE_SPEAK_ENGLISH` (on), `VOICE_SPEAK_PIDGIN`, `VOICE_SPEAK_HAUSA`, `VOICE_SPEAK_YORUBA`, `VOICE_SPEAK_IGBO` (off: answered in writing), `VOICE_COMPUTER_LANGUAGES`, `ELEVENLABS_API_KEY` (the only speech service), `ELEVENLABS_VOICE_ID`, `ELEVENLABS_TTS_MODEL`, `ELEVENLABS_STT_MODEL`, `ELEVENLABS_AGENT_ID`, `VOICE_AGENT_TOOL_SECRET`, `VOICE_TOKEN_SECRET`, `VOICE_MAX_*`; switched off: `SPITCH_API_KEY`, `SPITCH_HEARS`, `SPITCH_SPEAKS`, `SPITCH_VOICES`, `SPITCH_PIDGIN_CODE` |

Production refuses `AI_MOCK_MODE=true` and development auth. Deployment is described in `Docs/DEPLOYMENT.md` and
`Docs/PRODUCTION_RELEASE_RUNBOOK.md`. Running a deployment is a separate, owner-authorised step.

## Data
Synthetic, public or authorised data only; **no personal data and no live-system data** in this repository. The data
includes the organisers' synthetic starter claims (CC BY 4.0), synthetic held-out evaluation sets written by
independent agents, and synthetic benchmark fixtures. The fact-check benchmark uses 17 **public** INEC web pages
(snapshot of 2026-12-11). Because their redistribution licence is unconfirmed, this repository holds only a metadata
manifest (title, URL, dates, SHA-256 of each page's text: `backend/tests/evals/factcheck/evidence_snapshot.json`). The
labels cite evidence by hash-checked position references (`quote_ref`), not by quoted text; a few short attributed
excerpts remain in test fixtures (measured in the datasheet). Running that benchmark needs a private copy of the text
(`INFOTRUST_FACTCHECK_SNAPSHOT`); the synthetic benchmarks run without it. Earlier commits of the public history
(PR #40 to this release) contain the full text. See [`docs/submission/DATASHEET.md`](docs/submission/DATASHEET.md).

## How it works
FastAPI modular monolith + PostgreSQL + Redis/Celery workers + MinIO, a React/Vite PWA, Gemini for multimodal extraction
and question answering, JEV as the only judge of claims, deterministic evidence gates, and an Arbitrum One integrity
anchor. See [`docs/submission/METHODOLOGY.md`](docs/submission/METHODOLOGY.md) and
[`docs/submission/MODEL_CARD.md`](docs/submission/MODEL_CARD.md).

## Results
See [`docs/submission/EVALUATION_REPORT.md`](docs/submission/EVALUATION_REPORT.md) for test sets, sample sizes,
confidence intervals and failure cases. Small, synthetic and agent-labelled sets: **no claim of production accuracy**.
The organisers' official synthetic starter data is evaluated offline with
`python backend/tests/evals/official/run_official_eval.py` (checksums pinned, network blocked, zero provider calls, a
throwaway in-memory SQLite database only). It evaluates the two files InfoTrust uses — the 300 claims and the 20
multilingual FAQ rows — and inventories the other seven files by checksum; add `--data-dir <organiser repo>/data/synthetic`
to verify all nine. Results are in `backend/tests/evals/official/results_*.md`. That data is fictional: it is never
loaded into the evidence corpus or shown in the application as real election information.

### Known failure cases (details in the evaluation report, §8)
- Claim matching misses most paraphrases and abbreviations (blind v3, 160 pairs: precision 0.77, recall 0.20; earlier v2 run 0.70 / 0.29)
  and rarely works across Hausa, Yoruba and Igbo without translation; predicate changes can still produce a wrong match
  (reviewer-only, must-confirm).
- Triage under-ranks some urgent claims written in unfamiliar phrasing (10 of 25 urgent test items below "high").
- Fact-checking often abstains: some claims that approved evidence supports still receive "insufficient evidence".
- Voice: in a small trial with real speech services and computer-made questions, Yoruba was not understood and Hausa only
  partly; replies took 7 to 22 seconds. When the service was told the language, 11 of 20 prepared questions in Pidgin, Hausa, Yoruba and Igbo were
  recognised, 9 led to a question back or the usual search, and none to the wrong question. No real person or phone has been tested yet. A cough can still stop the spoken answer.
- C2PA content credentials are detected but their signatures are not verified; there is no deepfake detection.
- Live Gemini QA and ElevenLabs voice are configured on the production deployment and
  live questions were answered from approved INEC documents on 2026-12-19. The evidence is still small: 14 approved
  documents, all from INEC. There has been no reviewer time study, multi-client load test or independent accessibility audit.
- **Claim submission is not open on the public site.** It needs a queue and workers that are not
  running there, so the buttons are hidden (`VITE_SUBMISSIONS_OPEN`). It works in the local setup above. No report has
  been published on the live site yet, so nothing from it is anchored on Arbitrum One.

## Safety, privacy and limitations
[`docs/submission/SAFETY_AND_LIMITATIONS.md`](docs/submission/SAFETY_AND_LIMITATIONS.md). Human oversight points:
reviewer approval of evidence documents, of assessments and of publication; corrections create new versions; private
preliminary results are visible only to the uploader and reviewers.

## Accessibility and languages
English is the supported language. Nigerian Pidgin is partially supported. Hausa, Yoruba and Igbo are experimental:
claims are kept in their original language, and verification needs live translation.

**Voice.** People may ask in any of the five languages. For now only English answers are spoken aloud; Pidgin, Hausa, Yoruba
and Igbo are answered in writing on the voice screen. In those four, InfoTrust recognises five common questions. If what it heard is
nearly one of them, it asks “Did you mean …?” and answers only after a yes. The five questions, and the yes and no, can also be tapped. Their voices are **experimental and switched off**:
tested with computer-made voices only, and **no native speaker has approved the wording or the speech**. Each has its own switch
(`VOICE_SPEAK_*`), which on the live site works only after at least three real speakers have tried the five questions without one wrong
answer. These languages are to be spoken by native speakers' recordings, with written consent ([guide](Docs/RECORDING_GUIDE.md)); there
are none yet. A computer voice is used only after a native speaker has approved it, and never in Igbo. The voice screen has no language buttons; it follows the language that is spoken.

**Typed questions** accept the five language codes
(`en`, `pcm`, `ha`, `yo`, `ig`) and are auto-detected when no language is selected; validated answer statements are
translated back into the question language with a machine-translation caveat. English frames (headlines, caveats,
clarification prompts and source lines) remain English-only in typed search until native review. On the voice screen a short
frame in the person's language is used; native speakers have not checked it either. The English text and the source are always shown
next to a translated answer. In tests with 176 new typed questions in the four languages, a scripted model and the real INEC pages, 117 were
right on the first run; the search was then improved. The real model has not been measured in these languages yet
([evaluation](docs/submission/EVALUATION_REPORT.md), §4i).

Automated axe-core scans (WCAG 2.0/2.1/2.2 A/AA) report 0 critical/serious violations on the public
portal, sign-in dialog and report view in CI; this is not an independent WCAG audit or screen-reader usability test, and
those remain open. Accessibility notes: `Docs/ACCESSIBILITY.md`.

## Team and contributions
Team NKWERA. Members and roles are credited in the demo (`docs/submission/DEMO_VIDEO_SCRIPT.md`, 02:25–02:45); see also
the repository contributors.

## Licence and acknowledgements
InfoTrust code and documentation: MIT (`LICENSE`). Third-party material keeps its own terms: organiser starter data
and templates © Rise Networks (CC BY 4.0, per the organisers' README); Solidity libraries `forge-std` and OpenZeppelin
Contracts (MIT, git submodules); Python and npm dependencies under their own licences (all permissive except psycopg,
LGPL-3.0, used unmodified as a library); a few short INEC excerpts in test fixtures are quoted with attribution and
source URL for evaluation only, and the full page text is not redistributed. The homepage hero image
(`frontend/public/hero_bg.jpg`, a scene with no real identifiable people) is redistributed with the repository owner's
confirmation of rights (2026-12-12); the other earlier images of unconfirmed origin remain removed.
**AI assistance disclosure:** large parts of the code, tests and documents were written with AI coding assistants
(Claude Code and others) under human direction. Each change was checked with automated tests, evaluation runs and
independent agent review, and the results are reported as measured. Agent-written evaluation labels are marked as such.
