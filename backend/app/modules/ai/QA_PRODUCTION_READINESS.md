# Grounded question answering: production-readiness review

Date: 2026-11-18. Branch `ai/grounded-qa` (from `origin/main` `b2f8c97`), uncommitted.
Reviewed against the actual worktree code, the current Gemini documentation, and the
backend code on `main`.

## Verdict: NO-GO for production

The AI layer has been hardened, and its behaviour is verified with mocks and a mocked
HTTP transport. The feature cannot ship:

- there is no backend retrieval service;
- live Gemini compatibility is unverified;
- factual reliability has not been measured;
- the platform still exposes unreviewed verdicts and defaults its worker to mock AI.

The AI branch is ready for review and staging integration behind a feature flag.

| Verification level | Status |
|---|---|
| Mock verification (fixture providers, mocked HTTP transport) | **Done.** 98 QA tests; full AI suite 678 passed |
| Live provider verification (real Gemini call) | **BLOCKED.** No approved key or billing in this environment |
| Full end-to-end (backend retrieval → AI → API → UI) | **BLOCKED.** Retrieval service, endpoint and UI do not exist |

## Blockers

### P0: must be fixed before any production use

| ID | Blocker | Owner | Evidence |
|---|---|---|---|
| P0-1 | No retrieval service produces `QAEvidence` from approved sources and published reports. The feature cannot answer anything real. | Backend | No QA service or endpoint in `backend/app/services` or `backend/app/api/v1` |
| P0-2 | **Live Gemini request format unverified.** `providers/gemini.py:133-134` sends `generationConfig.responseMimeType` and `responseJsonSchema`. The current structured-output docs show `generationConfig.responseFormat.text.schema`; the API reference describes `responseJsonSchema` circularly. `generateContent` "remains fully supported". This transport is shared with triage and translation, so one approved live smoke test settles all three. **BLOCKED.** | AI (needs an approved key) | ai.google.dev structured-output (generateContent variant) and the API reference, read 2026-11-18 |
| P0-3 | Unreviewed assessment labels are returned as the top-level `verdict`. | Backend | `backend/app/api/v1/submissions.py:144` (`get_submission_result`) |
| P0-4 | The worker defaults to mock AI: `AI_MOCK_MODE` defaults to `"true"`. A deployment that forgets the variable serves fixture assessments as real. | Backend | `backend/app/workers/assessment_tasks.py:22` and `:51` |
| P0-5 | No factual-reliability measurement: no labelled question set and no live run, so the unsupported-answer SLO cannot be measured. **BLOCKED.** | AI + reviewers | — |
| P0-6 | Privacy decision missing. Questions may contain personal data. Gemini's free tier may use content for training, and its terms forbid sending personal data to it; API users must be 18 or older. Production needs a paid tier, a retention period for questions and answers, and a lawful basis confirmed by the team or a legal adviser. | Team / legal | aistudio.google.com/docs/terms |

### P1: required before general availability

| ID | Issue | Owner |
|---|---|---|
| P1-1 | Headlines, caveats and clarification prompts are English only; Hausa, Yoruba, Igbo and Pidgin need native-reviewed text. Translated statements appear under an English frame. | AI + native reviewers |
| P1-2 | Negation and verdict word checks cover English and Pidgin only. Hausa, Yoruba and Igbo translations rely on the model's self-report plus literal protected spans. | AI + native reviewers |
| P1-3 | The concurrency cap is per process. Fleet-wide quota and rate limiting, and a per-user abuse limit, are needed. | Backend |
| P1-4 | Metrics: the AI emits structured log events (`qa.prepare`, `qa.answer`, `qa.provider.retry`, `qa.provider.deadline`, `qa.provider.saturated`). Backend Prometheus counters and histograms and alerting are needed. | Backend |
| P1-5 | **Resolved in `ai/integration-release` (see `INTEGRATION_RELEASE.md`).** **Merge compatibility.** The accessibility branch test (`test_every_emitted_code_has_a_citizen_message`) scans for `*Error("CODE")`. After merging with QA it will fail until the 13 new QA codes get catalogue entries: `CONCURRENCY_LIMIT`, `CONFLICT_WITHOUT_SOURCES`, `INVALID_ENTITY_SPAN`, `INVENTED_CITATION`, `MISSING_CITATION`, `MISSING_STATEMENTS`, `UNGROUNDED_AMBIGUITY`, `UNGROUNDED_NAME`, `UNGROUNDED_NUMBER`, `UNREVIEWED_CITATION`, `UNSAFE_TEXT`, `UNSUPPORTED_CONCLUSION`, `UNSUPPORTED_NEGATION`. | AI |
| P1-6 | **Resolved in `ai/integration-release` (see `INTEGRATION_RELEASE.md`).** **Merge compatibility.** `__init__.py` is edited by both the JEV and accessibility branches (textual conflict). `voice_policy.py` duplicates QA grounding; voice should be rebuilt on QA contracts before merging. | AI |
| P1-7 | Frontend must render all text as text (never HTML), set `lang` per block, and use live regions. The AI rejects `<`/`>` and control characters, but escaping is still the client's job. | Frontend |

### P2: improvements

| ID | Issue |
|---|---|
| P2-1 | Verdict word list may over-reject (for example "INEC confirmed …" from an official source). Measure availability impact on a live set. |
| P2-2 | Names are not checked on the first word of a sentence; checks are literal, not semantic. |
| P2-3 | Relative dates ("tomorrow") always trigger clarification, even when they could be resolved from `asked_at`. |
| P2-4 | `Retry-After` from Gemini 429 responses is not used (the shared transport does not expose it). |
| P2-5 | `config.py:8` `KNOWN_RETIRED_MODELS` is out of date. `gemini-3.1-flash-lite-preview` and `gemini-3-pro-preview` are shut down, and `gemini-2.5-flash` and `gemini-2.5-pro` auto-route on 1 Dec 2026. Deferred to avoid a conflict with the JEV branch's `config.py` edits. |
| P2-6 | Google recommends the Interactions API for new development; plan a migration after the live test. |

## File-level findings and changes made (AI ownership only)

| File | Finding | Change |
|---|---|---|
| `providers/gemini.py:153` | HTTP 408 was non-retryable `PROVIDER_REJECTED`; Google says to retry 408 | Now retryable `PROVIDER_TIMEOUT`, which also benefits triage and translation |
| `providers/qa.py` | No retries, deadline or concurrency control; usage and model version discarded | Added `ResilientQAProvider`: at most 3 attempts by default (cap 5); exponential backoff 0.5 s doubling to 4 s with full jitter; retries only retryable errors; 25 s overall deadline; per-process semaphore (8) with a 2 s acquire timeout returning `CONCURRENCY_LIMIT`. Added `ProviderReply` with usage, model version and attempts. Added `create_gemini_qa_provider()`, which fails fast without `GEMINI_API_KEY`/`GEMINI_MODEL` or with a retired model, and never falls back to mocks. |
| `qa.py` | Mocks could be wired silently; unexpected exceptions escaped; evidence size unbounded; no logging | `MockProviderNotAllowed` unless `allow_mock=True`, checked across the QA, language and translation providers. Every provider, model or translation fault becomes `unavailable` or English fallback; only the exception type is logged. Evidence is capped at 12 items and 40,000 characters, and an over-budget single excerpt gives `unavailable`, never a silent cut. Structured log events carry IDs, codes and timings only. |
| `qa_schemas.py` | Source URLs could be `javascript:`; no correlation ID; weak audit trail | URL must be http(s) with a host. Control characters rejected in publisher and excerpt. `QuestionInput.correlation_id` added. `QADiagnostics` now records model versions, prompt versions, attempts, tokens, and evidence supplied, sent and withheld. New `uncertain_answer` caveat. |
| `qa_validation.py` | Generated text could carry markup | `UNSAFE_TEXT` rejection for `<`, `>` and control characters. Plain uncertainty wording added. |

No backend, frontend, blockchain or shared contract file was modified.

## Service-level objectives (proposed; measure in staging)

| SLO | Target | Measured by |
|---|---|---|
| Availability: `prepare` and `answer` returning a valid `QAResponse` (any outcome) | 99.5% monthly | `qa.answer` events / requests |
| Useful-answer availability: non-`unavailable` outcomes when evidence exists | ≥ 97% | outcome counts |
| Latency, AI time per question (two model calls, excluding retrieval) | p50 ≤ 4 s, p95 ≤ 10 s, hard cap 2 × 25 s deadline | `elapsed_ms` in diagnostics and logs |
| End-to-end, question → answer on screen | p95 ≤ 15 s | backend and frontend tracing |
| Factual reliability: published answers with any statement unsupported by its cited excerpt (reviewer-judged sample) | 0 in a pre-launch set of ≥ 200 questions; < 0.5% in weekly 50-answer audits | reviewer audit |
| Unreviewed material cited | 0, enforced by design | `evidence_withheld_unreviewed` never appears in `sources` |
| Mock exposure in production | 0 | `diagnostics.mock` must be false; alert on any true |

These targets are proposals until P0-2 and P0-5 produce real measurements.

## Security, privacy and third-party risk

- **Secrets:** the key exists only in `GeminiConfig.api_key` (`SecretStr`) and the `x-goog-api-key` header. A test checks it is absent from the request body and from every log record.
- **Logs never include** question text, evidence text, model output, provider error bodies or exception messages.
- **Untrusted input:**
  - Questions and excerpts are JSON data under fixed prompts.
  - Instructions are flagged, and complying output fails validation.
  - Instructions in evidence give `hold_for_review`.
  - Unreviewed excerpts never reach the model.
- **Output safety:**
  - Citations are restricted to supplied IDs, and backend UUIDs are never sent to the model.
  - Literal grounding is enforced; markup and control characters are rejected; source URLs are http(s) only.
- **Third party (Google Gemini API):**
  - Use the paid tier only.
  - Prompts and responses are logged by Google for abuse monitoring for an unstated "limited period".
  - Data residency is not configurable on this API; confirm acceptability.
- **Retention (backend decision):** suggested 30 days for question text and answers, and 1 year for diagnostics without question text, pending legal review.

## Tests

| Area | Tests |
|---|---|
| Unit and contract | `test_qa.py` (59): supported, unsupported, conflicting, outdated, multilingual (ha/yo/ig/pcm), ambiguous, injection, missing or invented citations, unreviewed, high impact |
| Failure injection and production | `test_qa_production.py` (39): retries on 408/429/500/503/504 and timeouts; no retry on 400/401/403/404; backoff and jitter; deadline; concurrency saturation; 32 parallel requests; oversized and malformed responses; unexpected exceptions; translation crash; log redaction and correlation; mock gating; factory fail-fast; audit trail; unsafe URLs, markup and control characters |
| Mutation checks | 12 guards disabled one at a time (5 core, 7 hardening); each caused at least one test failure |
| Backend compatibility | `tests/unit` 63 passed; `tests/api` 14 passed; `tests/integration` 28 passed, 2 skipped (PostgreSQL unavailable); `tests/security` 6 passed (needs the repo root on `PYTHONPATH`, same as `main`) |

**Missing:**
- live Gemini smoke test (BLOCKED);
- PostgreSQL integration (no local database);
- retrieval and API end-to-end (no service);
- load test at the target request rate;
- native-speaker evaluation;
- reviewer-judged factual reliability set;
- frontend accessibility testing.

## Deployment checklist

1. [ ] Backend retrieval service and QA endpoint reviewed (P0-1).
2. [ ] Submission result API stops exposing unreviewed verdicts (P0-3).
3. [ ] `AI_MOCK_MODE` defaults to false, and production refuses to start with mocks (P0-4).
4. [ ] Paid Gemini key in the secret store. `GEMINI_MODEL` pinned to a current GA model (for example `gemini-3.5-flash-lite` or `gemini-3.8-flash`). Not a model that auto-routes on 1 Dec 2026.
5. [ ] Live smoke test passes for QA, triage and translation on the pinned model (P0-2).
6. [ ] Reliability set run; SLO baselines recorded (P0-5).
7. [ ] Retention and privacy approved (P0-6).
8. [ ] Metrics and alerts: `unavailable` rate, p95 latency, retry and saturation events, `mock=true` (P1-4).
9. [ ] Feature flag default off; staged rollout to internal reviewers first.
10. [ ] Accessibility tests passed with TalkBack and NVDA (frontend).
11. [ ] Merge order reviewed (see below).

**Rollback:**
- Turn off the feature flag. The QA endpoint returns the `unavailable` wording, and no other workflow depends on QA.
- The model pin is in configuration; roll back by changing `GEMINI_MODEL`.
- Prompt versions are recorded per response, so a prompt rollback is a code revert of `qa_prompts.py`.
- The 408-retry change in `providers/gemini.py` is a one-branch revert.
- No migrations, so there is nothing to undo in data.

## Merge order across AI worktrees (no merge done)

1. **JEV** (`ai/jev-poc`): independent files except `__init__.py`, `config.py` and `tests/conftest.py`.
2. **Accessibility hardening** (`ai/accessibility-hardening`): resolve the `__init__.py` conflict with JEV.
3. **QA** (`ai/grounded-qa`): add catalogue entries for the 13 QA codes in the same change (P1-5). Touches `providers/gemini.py` only (no other branch does).
4. **Voice** (`ai/voice-assistant-design`): rebase onto QA contracts and remove the duplicate grounding code first (P1-6).
