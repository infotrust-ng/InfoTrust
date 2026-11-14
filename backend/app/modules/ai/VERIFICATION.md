# Local delivery evidence

## Publication preflight — 2026-11-13

Scope: the 25 AI-owned source, test, fixture and documentation files under
`backend/app/modules/ai/`. Local instruction copies (`AGENTS.md` and
`Docs/AIENGINEER.md`), secrets, caches and generated artifacts are excluded.
This is a Draft PR handoff for review, not production release approval.

Current deterministic suite: **237 passed, 1 skipped**. The skipped test is the
explicitly opt-in, billable live Gemini contract check. No live request was made.
The suite covers original-text preservation, typed triage and language output,
source-span checks, supported/mixed/unknown language fixtures, conservative review
routing, invalid output, provider failures, usage metadata and triage compatibility.
Synthetic fixtures demonstrate contracts and routing, not linguistic accuracy.

Commands from `backend/`:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider app/modules/ai/tests -q
ruff check --no-cache app/modules/ai
```

Publication checks also include `git diff --check`, whitespace checks on all new
files, JSON/AST parsing, a scoped file manifest, and a credential-pattern scan.
The four earlier Ruff E701 violations in the AI triage tests were expanded onto
separate lines without changing test behavior. Full-module Ruff now passes.

Tests use the available Python 3.14 environment (Pydantic 2.14.1, httpx 0.28.1,
pytest 9.1.1); Ruff is 0.14.3. Python 3.11/3.12 compatibility and the backend's full
Docker/service integration suite are not validated by this local module run.
Existing CI uses `testpaths = ["tests"]`, so it will not automatically run the AI
module suite; adding that invocation is a backend-owned integration follow-up.

Remaining Phase 2 work: focused hardening and evaluation of claim extraction and
relevance (currently bundled in legacy triage), representative native-reviewed
holdouts, confidence/review-threshold calibration, live schema/latency/token/cost
checks, and agreed backend invocation/CI integration. Translation, evidence
verification, JEV execution, and Phase 3 are not implemented in this module.
See README.md and evaluation/PLAN.md for integration assumptions and evaluation gates.

## Historical initial Phase 1/2 baseline — 2026-11-12

Base: 9774933948940998630a7fd5436cc9c8e5f21735, branch ai-engineer-dev.
Date: 2026-11-12. RPI critical-risk workflow; local verification only, not release ready.

Command from backend/:

```
PYTHONDONTWRITEBYTECODE=1 /tmp/ai-phase12-venv/bin/python -m pytest -p no:cacheprovider app/modules/ai/tests -q
```

Observed: exit 0, **31 passed in 0.22s**. Python 3.14 environment; Pydantic 2.12.3,
httpx 0.28.1, pytest 8.4.2. Python 3.11/3.12 CI compatibility has not been executed.
Sandbox emitted stream-fd warnings; pytest completed successfully.
All 12 Python files passed AST parsing. Existing tracked backend files unchanged.
The current AGENTS.md and Docs/AIENGINEER.md were copied byte-for-byte as requested.

Acceptance evidence:
- Five language fixture replays: exact original content and UUID preservation.
- Source quote and bounds: invented quotes and out-of-range offsets rejected.
- Model output: extra verdict field, malformed envelope and incomplete generation rejected.
- Safety: injection remains data, no tools or publication, mandatory review.
- Failure: timeout, 429, 503, 401, redirects and response-size limit tested.
- Abstention: unknown language and empty-claim abstention tested.
- Compatibility: eight labels match the existing shared enum.

Not tested: live Gemini, linguistic/atomic extraction accuracy, model schema-subset
support, latency under load, billed cost, provider token telemetry, production privacy
settings, database/worker integration. Fixtures are synthetic, not native-reviewed.
Zero-temperature requests do not guarantee deterministic live inference.
Phase 3 evidence assessment, translation execution and JEV experiments remain deferred.

Review README.md, evaluation/PLAN.md, source and tests. New files are untracked, so
ordinary `git diff` does not display them. Use your editor or `git ls-files --others
--exclude-standard backend/app/modules/ai` to enumerate them. Do not accidentally
include the instruction copies when later staging only the AI module.

No commit, push, merge, rebase or reset performed. Publication requires user approval,
remote-change inspection and conflict review before pushing reviewed development
commits to remote ai-engineer. The primary checkout's files remain unchanged.
