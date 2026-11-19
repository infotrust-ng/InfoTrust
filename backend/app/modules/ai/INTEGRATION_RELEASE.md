# AI integration and release preparation

Date: 2026-11-18. Worktree `/home/maxchichar/AI-election-ai-integration-release`, branch
`ai/integration-release`, created from `origin/main` `b2f8c97`. All changes are uncommitted.
Nothing was merged, committed, pushed or opened as a PR. The four source worktrees are unchanged.

## Verdict: NO-GO for production

The four AI workstreams now integrate cleanly. The combined suite passes, and the backend's
import surface is unchanged. Production stays blocked:

- live providers are unverified;
- QA has no retrieval service;
- the backend defaults to mock AI;
- the backend exposes unreviewed verdicts.

The integrated branch is a **GO for code review and staging behind feature flags**.

| Verification level | Status |
|---|---|
| Mock (fixtures, mocked HTTP) | **Done.** AI suite 1110 passed, 3 skipped (live tests), 2 xfailed (documented Hausa/Igbo negation gap) |
| Backend compatibility (mocks, no database) | **Done.** Full backend run 1221 passed, 5 skipped, 2 xfailed |
| Live Gemini | **BLOCKED.** No approved key |
| Live TypeSafe JEV | **BLOCKED.** No approved key |
| Speech providers | **Not integrated** (design only), by approval rule |
| PostgreSQL integration | **BLOCKED.** No local database (2 tests skipped) |
| End-to-end (retrieval → AI → API → UI) | **BLOCKED.** QA retrieval service, endpoint and UI do not exist |

## 1. Inventory

| Workstream | Base | New files | Modified shared files |
|---|---|---|---|
| JEV (`ai/jev-poc`) | `13e4631`; AI module identical to `b2f8c97` | `jev_assessment.py`, `jev_schemas.py`, `providers/jev.py`, `evaluation/jev_benchmark.py`, `evaluation/fixtures/jev_openapi_examples.json`, 4 test files | `__init__.py`, `config.py` (adds `JEVConfig`), `tests/conftest.py` (adds `--run-live-jev`) |
| Accessibility (`ai/accessibility-hardening`) | `b2f8c97` | `accessibility.py`, `accessibility_messages.en.json`, `ACCESSIBILITY.md`, 2 test files | `__init__.py`, `handoff.py` (sorted topics), `EXTRACTION.md`, `evaluation/fixtures/extraction.json` |
| QA (`ai/grounded-qa`) | `b2f8c97` | `qa.py`, `qa_schemas.py`, `qa_validation.py`, `qa_prompts.py`, `providers/qa.py`, `QA.md`, `QA_PRODUCTION_READINESS.md`, 2 test files | `providers/gemini.py` (408 becomes a retryable timeout) |
| Voice (`ai/voice-assistant-design`) | `b2f8c97` | `voice_schemas.py`, `voice_policy.py`, `VOICE_ASSISTANT.md`, 1 test file | none |
| Integration (this branch) | | `grounding.py`, `INTEGRATION_RELEASE.md`, `tests/test_grounding.py`, `tests/test_release_defaults.py`, `tests/test_message_registry.py`, `tests/qa_fixtures.py` | see sections 2 and 2a |

No new file collided across the workstreams. The only file edited by more than one is `__init__.py`.

## 2. Conflicts and resolutions

| # | Conflict | Resolution |
|---|---|---|
| C1 | `__init__.py`: JEV and accessibility both add exports at the same lines (textual conflict) | Merged by hand into 37 sorted exports; a test checks that every export resolves. Cleanup C8 later removed the test double `MockJEVProvider`, leaving **36**. |
| C2 | Accessibility test `test_every_emitted_code_has_a_citizen_message` failed on 30 entries: 29 codes from QA, JEV and voice, plus one JEV reviewer sentence (see C4) | Catalogue `citizen-messages-1.1`, additive only: 13 QA codes, 7 JEV failure codes, 2 JEV delay codes, 6 voice clarification codes, plus `mock_transcription` (29 in total). JSON export regenerated. |
| C3 | Existing messages promise "A person will review it". That is false for a failed QA answer (no reviewer) and for voice clarifications (the user confirms). | Two new English messages: `answer_unavailable`, the same words as QA's existing "unavailable" headline; and `confirm_transcript`. JEV failures keep `automatic_check_failed`, because JEV output always goes to a reviewer. |
| C4 | The code scanner treated JEV's reviewer prose (for example "Mock provider output; …") as a code | The scanner collects only identifier-shaped strings. JEV's free-text reasons are reviewer notes in the existing `ClaimAssessmentOutput` contract, not citizen codes. |
| C5 | **Duplicate grounding.** `voice_policy.py` copied QA's number, URL and name regexes and token matching. | New `grounding.py` holds `NUMBER`, `URL`, `PROPER`, `UNSAFE_TEXT`, `has_token`, `protected_spans` and `statement_issues`. QA and voice both call it; `qa_validation` re-exports the names. QA keeps its first-failure order (markup, link, number, name), then its own negation and verdict checks. **Voice is now stricter:** it also rejects markup and control characters. Nothing was weakened, and a test checks that both modules share the same function objects. |
| C6 | **Duplicate JEV integration.** The backend owns `app/integrations/jev/adapter.py` (wired in `workers/assessment_tasks.py`). The AI branch adds `providers/jev.py` and `jev_assessment.py` with a stricter safety contract, wired nowhere. Both read `JEV_ENABLED`, `JEV_API_KEY` and `JEV_ENDPOINT`. Version is `JEV_VERSION` (backend) or `JEV_MODEL` (AI). | **Not resolved; needs an owner decision (backend handoff B3).** The AI version is included but stays unwired and off by default. |
| C7 | `providers/gemini.py` 408 change affects triage and translation as well as QA | Kept. Google documents 408 as retryable; all backend and AI tests pass. |

## 2a. Pre-PR cleanup (the three AI-side P2 review findings)

| # | Finding | Resolution |
|---|---|---|
| C8 | **Context-free message lookup.** Codes shared with QA (for example `PROVIDER_TIMEOUT`, `SCHEMA_VALIDATION_ERROR`) resolved to submission wording such as "Your submission is saved…" and "A person will review it". `citizen_messages()` always added a review promise. | `citizen_message(code, context)` and `citizen_messages(codes, context)` now take a `MessageContext` of `submission` (default; unchanged behaviour), `question_answer` or `voice`. Each context has its own code table, fallback, always-added messages, and QA's `language_` prefix family. Only `submission` adds `review_pending`. Three new English messages reuse existing QA wording: `answer_limited`, `choose_language` and `answer_not_translated`. The QA and voice codes added in C2 moved out of the submission table into their own contexts. JEV codes map to `automatic_check_failed`, since JEV output always goes to a reviewer; `TIMEOUT` and `NETWORK_ERROR` previously showed "delay". The JSON export adds `contexts`. |
| C9 | **Coverage relied on source scanning**, which missed QA `codes` lists, JEV fallback codes, JEV HTTP-status codes (for example `OVERLOADED`, `SERVER_ERROR`), voice `empty_transcript` and language errors. | Typed registries are declared next to the emitting code: `GEMINI_ERROR_CODES`, `LANGUAGE_REVIEW_REASONS`, `LANGUAGE_ERROR_CODES`, `JEV_ERROR_CODES`, `JEV_FALLBACK_CODES`, `QA_PROVIDER_CODES`, `QA_VALIDATION_ERRORS`, `QA_VALIDATION_NOTES`, `QA_PIPELINE_CODES`, `GROUNDING_CODES` and `VOICE_SAFETY_CODES`; voice uses the `ClarificationReason` literal. `tests/test_message_registry.py` checks that every registered code has an explicit message in its context, and that a source scan of each module finds no literal code missing from its registry. The scan covers `*Error`, `append`/`extend`, `_unavailable`, returned lists and `code = …` assignments. The legacy scanner still covers the triage modules. To keep codes in a closed set, QA's translation failure code `translation_<ExceptionName>` became `translation_error`; the exception type now goes to a log event. |
| C10 | `MockJEVProvider` was exported from the package root. | Removed from `__init__.py`; nothing in the repository imported it from there. Tests import it from `providers.jev`, which is unchanged. A test checks that no `Mock*` name is exported from the root. |
| C11 | Test-to-test imports (`test_release_defaults` → `test_jev_assessment`; `test_qa_production` → `test_qa`). | `test_release_defaults` builds its own input. QA data builders moved verbatim to `tests/qa_fixtures.py` (not collected by pytest); both QA test modules import from it. The collected test IDs are unchanged. |

## 3. Release guards (tests in `tests/test_release_defaults.py`)

- **JEV is off by default.** With no environment, `JEVConfig.from_env()` is disabled and `create_jev_provider` returns `None`. A key without `JEV_ENABLED` still returns `None`. A disabled JEV returns a non-success status with human review required and no cited evidence.
- **Voice synthesis is off.** `speech_request` returns `None` for any provider unless it is explicitly approved. No speech SDK is imported anywhere in the AI module.
- **Mocks are never defaults.** No non-test, non-evaluation AI code constructs a `Mock*Provider`. QA refuses fixtures unless `allow_mock=True`. `create_gemini_qa_provider` and `create_jev_provider` never fall back to mocks.
- **The backend import surface is unchanged.** Every name the backend imports from `app.modules.ai` still resolves.
- **No test doubles in the package root.**
- **No QA or voice message promises review or mentions a submission** (`tests/test_message_registry.py`).

**Mutation checks (6), each caught by a failing test:**
- shared markup check removed;
- shared number check removed;
- shared name check removed;
- JEV default switched on;
- voice approval gate removed;
- QA catalogue entries removed.

**Cleanup mutation checks (13).** Each of these was caught by a failing test:
- QA adds the review message;
- QA falls back to the review message;
- QA uses the submission table;
- a QA mapping is dropped;
- a JEV mapping is dropped;
- the JEV registry is missing `UNSUPPORTED_MODEL`, `CONTEXT_LENGTH_EXCEEDED` or `HTTP_ERROR` (3 mutations);
- the QA registry is incomplete;
- an unmapped voice reason is added;
- the QA prefix rule is turned off;
- the mock is re-exported from the root.

The first scan missed codes assigned to a `code` variable; I fixed that before recording these results.

These come on top of the 12 QA and 7 hardening mutations from the QA review.

**Preserved safeguards, unchanged and still tested:**
- JEV human-review escalation;
- triage-only messaging;
- QA abstention and the unreviewed-evidence withholding rule;
- the evidence-ID whitelist;
- translation all-or-nothing;
- Hausa/Igbo negation xfails (an honestly documented gap).

## 4. Test results

| Command (from `backend/`, Python 3.12) | Result |
|---|---|
| `pytest app/modules/ai/tests` | 1110 passed, 3 skipped (live Gemini, 2 live JEV), 2 xfailed; same with another `PYTHONHASHSEED` |
| `pytest tests/unit` | 63 passed |
| `pytest tests/api` | 14 passed |
| `pytest tests/integration` | 28 passed, 2 skipped (PostgreSQL unavailable) |
| `PYTHONPATH=<repo> pytest tests/security` | 6 passed (needs the repo root on the path; same on `main`) |
| `pytest` (whole backend, one process) | 1221 passed, 5 skipped, 2 xfailed. All 694 test IDs from `main` are still collected. |
| `ruff check app/modules/ai` | No new findings: 9 findings, all already on `main` (which has 10) |
| `python -m compileall app` | OK |
| `git diff --check` and trailing-whitespace scan of new files | Clean |

**No new integration regressions.** The only failure found during integration was C2; it is fixed.

## 5. Backend integration handoff (backend-owned; not changed here)

| # | Priority | Item | Location |
|---|---|---|---|
| B1 | P0 | `AI_MOCK_MODE` defaults to `"true"`, so both the Gemini and JEV adapters serve fixtures when the variable is missing. Default to false and refuse to start in production with mocks. | `app/workers/assessment_tasks.py:22`, `:51` |
| B2 | P0 | `ASSESSMENT_PROVIDER=jev` makes the backend JEV adapter the **primary** assessor without checking `JEV_ENABLED`. The backend `JEVConfig` defaults to `mock_mode=True` and `fallback_on_error=True`. JEV must remain advisory and off until live-verified. | `app/workers/assessment_tasks.py:21-31`, `app/integrations/jev/adapter.py` |
| B3 | P1 | Choose one JEV integration: keep the backend adapter, or call the AI `JEVAssessmentPipeline` (returns the existing `ClaimAssessmentOutput`). Align `JEV_VERSION` and `JEV_MODEL`. Requires owner approval. | — |
| B4 | P0 | `GET /submissions/{id}/result` returns unreviewed labels as `verdict`. | `app/api/v1/submissions.py:144` |
| B5 | P0 | QA needs a retrieval service that produces `QAEvidence` from approved sources and published reports, plus an endpoint. See `QA.md`. | — |
| B6 | P1 | For QA, render `QAResponse.display` (QA's own wording). To explain QA codes, call `citizen_messages(codes, context="question_answer")`, never the default submission context. Pass a request ID as `QuestionInput.correlation_id`. | — |
| B7 | P1 | Fleet-wide rate limiting, and metrics from `qa.*` log events. Store the evidence IDs supplied, sent and withheld, with an agreed retention. | — |

Frontend (unchanged; from earlier handoffs):
- render answer and catalogue text as text, never HTML;
- set `lang` per block;
- use the voice transcript-confirmation flow from `VOICE_ASSISTANT.md` before any voice answer.

## 6. Remaining production blockers

- **P0:**
  - live Gemini request-format verification (`responseJsonSchema` versus `responseFormat`; shared by triage, translation and QA);
  - B1, B2, B4 and B5;
  - no factual-reliability set;
  - privacy and retention decision (paid tier only);
  - live JEV verification before any enablement.
- **P1:**
  - native-reviewed Hausa, Yoruba, Igbo and Pidgin wording (catalogue and QA framing are English only);
  - Hausa, Yoruba and Igbo negation checks;
  - B3, B6 and B7;
  - speech provider approval, licensing and testing.
- **P2:**
  - In the QA and voice contexts, the shared `test_data` message reads "not a real check"; QA's own caveat says "not a real answer". Not misleading, but the wording could be aligned.
  - `config.py` `KNOWN_RETIRED_MODELS` is out of date. The backend imports it for model validation, so update it together with the backend owner.
  - Interactions API migration plan.

## Merge note

This branch replaces merging the four worktrees one by one; merge it alone, after review. If the
workstreams are merged separately instead, use this order: JEV, then accessibility (C1), then QA
(C2, C3, C4 must come with it), then voice (C5 must come with it).
