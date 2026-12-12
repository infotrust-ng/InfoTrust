# AI text module — Phases 1 and 2

Status: locally implemented text triage; not approved for public verification.
All code is importable in the Python modular monolith. No server, worker, database,
crawler, storage, notification, HTTP interface between modules, or publication code.

## Architecture and ownership

Backend supplies text -> TextInput -> TextPipeline -> TextProvider -> Gemini
(or exact fixture mock) -> ModelTriage validation -> source-span checks -> TriageResult.
The existing triage path returns language, atomic extraction and relevance in one
bounded structured call for compatibility. The separate LanguagePipeline described
below identifies language without invoking triage, extraction or relevance.
Original input is retained verbatim. Claims remain in the original language.
Translation is available through the separate opt-in interface documented in
[TRANSLATION.md](TRANSLATION.md). Evidence assessment, semantic duplicates, urgency,
multimodal inference and JEV execution remain deferred. A relevance decision is
never a truth verdict.

Phase 1 design: this module boundary was preferred over modifying existing adapters
because ownership and shared-contract transitions are not approved. The initial
Phase 2 interface delivers text triage; translation is an additive, separate
interface. The eight verification labels are retained as an AI-owned vocabulary,
with a compatibility test, but are not emitted as triage verdicts.

## Usage

From backend/ with Python 3.11+ and Pydantic 2, httpx and pytest installed:

```python
from uuid import uuid4
from app.modules.ai import TextInput, TextPipeline
from app.modules.ai.config import GeminiConfig
from app.modules.ai.providers.gemini import GeminiProvider

pipeline = TextPipeline(GeminiProvider(GeminiConfig.from_env()))
# Explicit network call; do not run in an ordinary HTTP request handler.
result = pipeline.run(TextInput(content_id=uuid4(), text="Supplied content"))
```

Set GEMINI_API_KEY and GEMINI_MODEL in the backend's untracked environment. There is
no default live model and no secret file in this module. Configuration validates model
identifiers. Credentials are sent in a header, never in query strings or prompts.
Prompt version is text-triage-v2. The existing pipeline records the requested model.
The opt-in Gemini provider result also exposes the resolved model version when supplied;
the shared pipeline metadata is unchanged. No live provider results or accuracy are claimed.

Dependencies needed: pydantic>=2.5,<3; httpx>=0.27,<1; pytest>=8,<10 for tests.
No shared dependency files were edited. Install into an isolated virtual environment.
Run from backend/: `python -m pytest app/modules/ai/tests -q`.
Existing pytest testpaths excludes this module; backend owner must explicitly add it
when integrating. No database, Redis, credentials or network needed for these tests.

## Integration and compatibility

Existing app.integrations.gemini, app.schemas.assessment,
app.services.assessment and assessment workers remain compatible. The legacy
app.integrations.jev adapter was removed; the typed System One pipeline
(app.modules.ai.providers.jev + jev_assessment) is the single JEV contract.
UUID content IDs are supplied by the backend. Backend creates persistent claim IDs.
Strict AI contracts reject extra fields and bound text (20,000 characters), claims
(40), quotes (2,000 characters) and uncertainty lists (20). Source offsets count Python
Unicode characters, not UTF-8 bytes. A syntactically valid paraphrase is not proof of
semantic correctness; human evaluation is necessary.

Proposed transition, requiring a later backend-owned change: backend invokes this
Python interface for triage, persists results, and retains the existing assessment path
until Phase 3 is approved. Do not map triage to ClaimAssessmentOutput or turn provider
errors into UNVERIFIED. No shared schema changes are needed to test this module.
Future migration of existing model-facing assessment logic must have compatibility
tests and one active invocation path; it is not part of this delivery.

ProviderError exposes code and retryable. GeminiProviderError remains a ProviderError
and additionally exposes validated usage counts when available. Rate limits/timeouts/outages are retryable;
invalid output, blocked output, invalid spans, auth rejection and missing fixtures are
not automatically retried. One model call per invocation prevents nested retry
amplification; backend owns bounded retry/backoff and total job deadline. HTTP timeouts
are per-operation inactivity limits, not a total job deadline. No silent mock fallback.
Local input validation raises Pydantic ValidationError: backend must sanitize its
contents rather than logging raw input. Unexpected programming errors should fail the
job, not be reinterpreted as verification results.

## Threat model and failure boundaries

Assets: source provenance, private content, API credentials, review integrity and cost.
Untrusted sources may request publication, exfiltration, fabricated evidence or model
instructions. Trusted system policy is separate from serialized content, no tools are
configured, output has strict fields, source spans are checked, and every result requires
review. These controls limit impact; they do not prove immunity to semantic injection.
The module never fetches supplied URLs or evidence and cannot publish. Backend must
restrict provider access to authorized input and prevent mock output from publication.
Minimize personal data before sending it to a provider; agree retention and provider
terms before live use. No raw-content logging is implemented. Requests are capped;
responses are capped at 128 KiB and output tokens at 4096 by default. Redirects and
ambient proxy configuration are disabled. Backend remains responsible for job deadlines,
concurrency quotas, cancellation, storage, reviewer authority and observability.

All output requires review, including low-confidence language (<0.8, a conservative
routing heuristic, not calibrated truth confidence), unknown language and abstention.
No evidence is consumed, fabricated or evaluated in Phase 2. Missing evidence therefore
cannot produce contradiction. Claims of truth, evidence assessment and explanations
remain Phase 3 work.

## Verification and release

Contract replay tests cover five languages but are not model-quality benchmarks.
Fixtures are synthetic and not native-speaker-reviewed. Prompt/model changes require
held-out evaluation before deployment. No provider calls, production configuration,
load/cost measurement or publication integration have been validated.
Rollback is to leave this module unwired; it has no persistence or migration effects.
Do not enable publicly until quality, privacy and backend integration review pass.

Documentation consulted for transport and schema behavior:
https://ai.google.dev/api/generate-content
https://ai.google.dev/gemini-api/docs/structured-output
Read 2026-11-12. Model availability/schema-subset compatibility must be verified against
the configured account and model before a live rollout.


## Gemini provider hardening (2026-11-13)

`triage(TextInput) -> ModelTriage` and the TextProvider protocol are unchanged.
For provider-local accounting, `triage_with_metadata(TextInput) -> GeminiResponse`
returns `triage`, optional `usage`, and optional resolved `model_version`. Both methods
perform exactly one request. Call only one method per job; calling both bills twice.
This opt-in method performs provider/schema validation; source-span checks remain in
TextPipeline. It does not replace pipeline review rules or the backend integration.
No shared schema or orchestrator was changed. Backend adoption of metadata in persisted
job results requires an agreed integration change outside this patch.

Usage fields are `prompt_tokens`, `output_tokens`, `total_tokens`, `cached_tokens`,
`thought_tokens`, and `tool_prompt_tokens`. These are nonnegative integers reported by
Gemini; absent counts remain `None`. No totals, prices or accuracy are inferred.
Unknown provider metadata is ignored, invalid known counts reject the response.
Usage is returned with successful results and attached to GeminiProviderError when a
complete, parseable response provides valid counts before output rejection. HTTP,
transport, oversize or unparseable-body failures may have unknown usage; unknown is
not zero cost. Metadata is call-local, with no mutable last-response fields.

| Code | Meaning | Retry hint |
| --- | --- | --- |
| CONFIGURATION_ERROR | Blank API credential | No |
| RATE_LIMIT | HTTP 429 | Yes |
| PROVIDER_TIMEOUT | HTTP operation timed out | Yes |
| PROVIDER_UNAVAILABLE | HTTP 5xx or transport failure | Yes |
| PROVIDER_REJECTED | Other non-2xx response, including redirects/auth failures | No |
| RESPONSE_TOO_LARGE | Decoded response exceeds configured byte limit | No |
| BLOCKED_RESPONSE | Prompt block or candidate policy/filter finish reason | No |
| TRUNCATED_RESPONSE | MAX_TOKENS or CONTINUATION, even if partial JSON parses | No |
| EMPTY_RESPONSE | Empty body, absent candidates or absent final text | No |
| INCOMPLETE_RESPONSE | Missing, unknown or other non-STOP finish reason | No |
| MALFORMED_RESPONSE | Invalid envelope/JSON/parts/provider metadata | No |
| SCHEMA_VALIDATION_ERROR | Valid JSON fails strict ModelTriage validation | No |

These replace the previous combined incomplete/blocked code and distinguish schema
failure from malformed JSON. All failures remain exceptions, never verification labels.
Unknown finish reasons fail closed. Multiple candidates and non-text/tool parts are
rejected. Multiple final text parts are joined; marked thought text is excluded and
opaque thought signatures are discarded. Duplicate JSON keys and non-finite JSON
constants are rejected. No key, raw response, block message or validation detail is
included in error text or module logs. Consumers must avoid logging exception locals,
raw HTTP requests, content or configuration secrets.

`GeminiConfig` already supports explicit model, per-operation timeout, output-token
limit and response-byte limit. Configure these in Python; `from_env()` reads only
GEMINI_API_KEY and GEMINI_MODEL. The backend must supply a total job deadline,
concurrency/quota limits and bounded retry/backoff with jitter. Retryable is a hint,
not automatic permission to retry indefinitely. Timeouts are inactivity limits, not
end-to-end deadlines. There are no new workers, queues, servers or automatic fallbacks.

### Optional live contract check

Offline is the default, including when credentials happen to be present. From backend/,
with valid credentials/model already injected into the environment, explicitly run:

```sh
python -m pytest app/modules/ai/tests/test_gemini_live.py --run-live-gemini -q
```

This sends one synthetic nonpolitical sentence to Gemini and may incur charges.
Missing or invalid configuration fails before any network request. Authentication
validity can only be determined by the provider. Live failures expose only sanitized
codes. The test validates the structured response and presence of total token usage;
it does not measure language/extraction accuracy, privacy suitability or production
readiness. Do not use real submissions for this smoke test.

Transport fields and finish reasons checked against the official API reference on
2026-11-13: https://aistudio.google.com/api-reference/generate-content . Deterministic
unit tests use synthetic HTTP responses, not recorded live or human-reviewed data.


## Standalone language identification (Phase 2)

```python
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.providers.language import GeminiLanguageProvider

language_pipeline = LanguagePipeline(GeminiLanguageProvider(GeminiConfig.from_env()))
language_result = language_pipeline.run(
    TextInput(content_id=uuid4(), text="Dem say voting go start by nine.")
)
```

Architecture: backend-supplied TextInput -> LanguagePipeline -> LanguageProvider.identify
-> existing bounded Gemini transport/envelope parser -> strict LanguageIdentification
-> deterministic review routing -> LanguageResult. The versioned language-only prompt
is `language-identification-v1`. No claim extraction or relevance call occurs. Exact
fixture replay via MockLanguageProvider is the offline test alternative, not inference.
A keyword detector was rejected because shared vocabulary and code-switching need
context; wrapping triage was rejected because it would still perform claim extraction.
No dependencies, runtime infrastructure, or shared backend schemas were added.

The existing Gemini implementation only exposes its current transport and envelope
parsing as internal helpers; request limits, error policies, metadata, and public
triage methods retain their existing behavior. The two task adapters each select their
own prompt and Pydantic response schema. Provider failures propagate as sanitized
ProviderError/GeminiProviderError; they never become a successful `und` classification.
No retries, fallback model, logging, persistence, or publication are added.

The AI-local `language-1.0` result includes original_text (verbatim, including whitespace
and Unicode normalization form), content_id, language, metadata, optional usage, and
review flags. Model output cannot supply or overwrite original_text. Codes remain
`en`, `pcm`, `ha`, `yo`, `ig`, and `und`; mixed classification is represented by
`mixed=true` with multiple distinct entries in `languages` and a `primary` member.
`und` means unknown or outside the supported named-language set, and may represent an
unidentified segment of mixed content. It does not distinguish all unsupported languages.
Invalid codes, duplicate/inconsistent lists, non-finite or out-of-range confidence,
coerced strings/booleans, and extra output fields are rejected.

Confidence is an uncalibrated provider estimate, not factual confidence. Low confidence
(<0.8), unknown segments, conflicting hints, or short input force `uncertain=true`.
Short means at most three whitespace-separated tokens containing Unicode letters;
this conservative heuristic is not linguistic word segmentation. It does not normalize
text or split combining marks. Even a clearly recognizable short greeting requires
review. Numbers, punctuation, emoji or combining marks without letters return `und`
locally, with confidence 0 and local metadata; no provider is called and usage is None.
Other ambiguous content relies on model abstention, with review always required.

Review reasons include `short_input`, `unknown_language`, `low_language_confidence`,
`mixed_language`, `language_hint_conflict`, `uncertain_language`, `mock_output`, and
`no_linguistic_content` when applicable. Every result also carries
`language_quality_unvalidated` and requires_human_review=true until a separately
approved evaluation-backed policy exists. Mixed language alone does not assert that
its identified components are uncertain. Hints never override the detected language.
The original confidence is retained even when deterministic policy adds uncertainty.

Integration assumptions: this is an opt-in AI-local interface, not a replacement for
TextPipeline or the backend assessment contract. Backend owners must approve adoption,
supply authorized text/content IDs, persist results, route review, and enforce job
budgets. Do not invoke both language identification and legacy triage merely to detect
language: the latter still bundles tasks and would incur an additional model call.
No existing consumer is rewired. Translation is now available separately through
TranslationPipeline; evidence verification and Phase 3 remain outside scope.

### Language evaluation still required

`evaluation/fixtures/language.json` is synthetic, not native-reviewed, and exercises
contracts/routing only. Deterministic HTTP responses establish neither live accuracy
nor prompt-injection resistance. No live language schema compatibility, cost, latency,
or calibrated confidence is claimed. Before rollout, native speakers should annotate
an independent held-out set for each supported language, especially Pidgin vs English,
Hausa/Yoruba/Igbo dialect and spelling variation, omitted/combining diacritics, short
names/acronyms, unsupported languages, noisy OCR/transcripts, and intra-/inter-sentence
code-switching. Include prompt injection, misleading language hints, and ambiguous
shared vocabulary. Do not use this test fixture set as the quality holdout.

Report per-language precision/recall/F1 and confusion matrices, mixed-language component
recall, unknown/abstention precision and coverage, false confident predictions, native
reviewer agreement, confidence calibration, and review burden by text length. Establish
acceptance thresholds with reviewers; validate the 0.8/three-token routing heuristics.
Measure schema validity, failure rate, token usage and latency on the configured live
model separately. Until those gates pass, leave production integration disabled.


## Text pipeline execution metadata

Integration assumptions: backend still supplies authorized TextInput, owns persistence
and retries, and chooses exactly one pipeline method for each execution. This additive
AI-local interface does not change shared backend contracts or implement Phase 3.

`TextPipeline.run_with_metadata(TextInput) -> TriageExecution` returns `result`
(the existing TriageResult) and optional `usage` (the existing GeminiUsage shape).
`result.metadata` contains provider, configured model ID, optional resolved model_version,
prompt_version, mock flag and elapsed_ms. `usage.prompt_tokens` is the input token count;
`output_tokens` and `total_tokens` are the provider-reported output and total counts.
Missing usage or individual counts remain None, never inferred or treated as zero.
`mock=false` identifies a provider execution, not proof of live network verification.

```python
execution = pipeline.run_with_metadata(request)
triage_result = execution.result
execution_metadata = triage_result.metadata
token_usage = execution.usage
```

The optional MetadataTextProvider capability uses triage_with_metadata and the existing
GeminiResponse shape; Gemini is called once. Legacy TextProvider implementations use
triage once with unknown usage and their existing model_version. Errors propagate
without fallback or retries. Both methods share source-span validation, abstention and
human-review safeguards. Usage on provider errors remains available on GeminiProviderError
when reported; post-provider span failures still raise ProviderError without usage.

`run()` retains its return schema, provider method and legacy model-version behavior.
Do not call run and run_with_metadata for the same job: each call executes the provider.
No provider state is mutated to carry last-call usage or resolved version.
Persist only approved metadata/usage fields in execution logs: result still contains
the original submitted content and must not be logged wholesale. No credentials or raw
provider payloads are added to execution metadata. Live verification remains pending.


## Multilingual translation (opt-in)

`TranslationPipeline.run(TranslationRequest) -> TranslationResult` supports en, pcm,
ha, yo and ig targets, explicit or automatically detected sources, mixed-language
input and unknown-language abstention. It shares Gemini transport and configuration.
All results require human review; failed preservation checks withhold translated text.
No existing triage or language method is changed or invoked implicitly by triage.
See [TRANSLATION.md](TRANSLATION.md) for public contracts, examples, call counts,
error/metadata handling, limitations and current verification evidence.


## Claim extraction and relevance hardening

The shared triage pipeline now uses `text-triage-v2` with explicit atomic assertion,
reporting-context and viewpoint-neutral electoral relevance rules. Both existing
public methods retain their schemas and single-call behavior. Strict grounding
checks reject invented extracted text/attribution/URLs and inconsistent relevance;
abstention suppresses every claim's verification flag. All results require review.

See [EXTRACTION.md](EXTRACTION.md) for exact behavior changes, integration limits,
validation evidence and the synthetic evaluation metrics. Existing backend
quote-based deduplication and rules fallback still require backend-owner review.
