# Translation: design and integration record

Base: origin/main `9ccdcf3` (PR #12), 2026-11-15. RPI standard feature.
Branch: `ai/multilingual-translation-review`; isolated worktree:
`/tmp/AI-election-ai-translation-review`. Existing development and translation
worktrees have local changes and are preserved. No active coordination claim
overlaps this AI-owned module. The user explicitly authorized this translation
task and new AI-local contracts; existing shared interfaces are unchanged.

## Research and plan before implementation

The module already provides LanguagePipeline, strict structured Gemini parsing,
bounded HTTP transport, sanitized errors and call-local usage. Triage and
language contracts remain unchanged. Translation must be opt-in and separate
from claim extraction. A combined triage/translation call would couple tasks;
a new transport would duplicate established limits. Reuse the existing transport
and add a small translation adapter and pipeline instead.

Backend-authorized text -> TranslationRequest -> optional LanguagePipeline once
-> unknown abstention / same-language identity / one translation request
-> strict schema and preservation checks -> review-required result or typed failure.

Planned files (all under this module): translation_schemas.py,
translation_prompts.py, translation.py, providers/translation.py,
tests/test_translation.py, evaluation/fixtures/translation.json,
evaluation/translation/README.md, TRANSLATION.md. Minimal edits to __init__.py,
README.md and the Gemini transport's request type annotation are permitted.

Assumptions: backend supplies content IDs and authorized text, handles persistence,
total job deadlines, retries, reviewer permissions and publication. Explicit
source selection is authoritative caller input, not independent detection.
Mixed inputs may contain supported languages; any unidentified segment causes
abstention. Native evaluation is absent, so every output requires human review.
Confidence is an uncalibrated model estimate. No Phase 3 work or infrastructure.

| Requirement | Implementation | Planned verification |
| --- | --- | --- |
| Five languages, mixed, automatic/explicit source | schemas, pipeline, adapters | synthetic direction fixtures; call counts |
| Unknown abstention and identity | pipeline | zero translation calls, original bytes retained |
| Preserve electoral meaning | prompt, required model checks, deterministic literal checks | digits, names, dates, attribution, negation, ambiguity |
| Safe model/provider failures | strict parser, typed failure result | malformed output, HTTP failures, metadata omissions |
| Usage and model attribution | call-local provider envelope | absent/partial counts, resolved version, isolation |
| Existing pipelines compatible | additive exports and adapter | full AI suite, Ruff, Python 3.12, whitespace |

Threat boundary: content and model output are untrusted. Content cannot set
system policy, overwrite the original input, trigger tools or grant publication.
Prompts contain text and literal preservation spans, not credentials. Errors
contain fixed codes; no logging is added. Character/output/transport limits
bound requests. No automatic retries or fallback translations are introduced.

Deterministic checks cannot prove semantic equivalence. Model self-checks are
also fallible. Missing or failed preservation reports fail closed; uncertainty
escalates to review. Even passing checks never produce a verified translation.
Reviewers must compare the original and translated text before use.

Release: local implementation only, no live calls or production adoption.
Rollback: leave the new opt-in interface unwired; no migrations or persistent
state need reversal. Stop release on failing required checks or absent native
review. Schema and transport references inspected on 2026-11-15:
[structured output](https://aistudio.google.com/docs/structured-output) and
[generateContent](https://aistudio.google.com/api-reference/generate-content).
Configured model/schema compatibility still requires a live contract check.

## Public interface and backend integration

```python
from uuid import UUID
from app.modules.ai import TranslationPipeline, TranslationRequest
from app.modules.ai.config import GeminiConfig
from app.modules.ai.language import LanguagePipeline
from app.modules.ai.providers.language import GeminiLanguageProvider
from app.modules.ai.providers.translation import GeminiTranslationProvider

config = GeminiConfig.from_env()
pipeline = TranslationPipeline(
    GeminiTranslationProvider(config),
    language_pipeline=LanguagePipeline(GeminiLanguageProvider(config)),
)
request = TranslationRequest(
    content_id=UUID("00000000-0000-0000-0000-000000000001"),
    original_text="Amina said they did not win.",
    source_language="en",  # Omit/use None for automatic identification.
    target_language="pcm",
    protected_spans=["Amina"],
)
result = pipeline.run(request)  # Explicit provider access; no live call made in tests.
```

Request JSON (use `TranslationRequest.model_validate_json` for strict JSON parsing;
Python construction uses a UUID object):

```json
{
  "schema_version": "translation-1.0",
  "content_id": "00000000-0000-0000-0000-000000000001",
  "original_text": "Amina said they did not win.",
  "source_language": "en",
  "target_language": "pcm",
  "protected_spans": ["Amina"]
}
```

Illustrative synthetic response; neither this text nor its score is a quality claim:

```json
{
  "schema_version": "translation-1.0",
  "content_id": "00000000-0000-0000-0000-000000000001",
  "original_text": "Amina said they did not win.",
  "source_language": "en",
  "target_language": "pcm",
  "translated_text": "Amina talk say dem no win.",
  "status": "review_required",
  "confidence": 0.92,
  "uncertain": false,
  "ambiguity_flags": [],
  "preservation": {
    "names": "preserved", "locations": "preserved", "dates": "preserved",
    "numbers": "preserved", "negation": "preserved", "attribution": "preserved",
    "modality": "preserved", "no_added_information": "preserved"
  },
  "preservation_failures": [],
  "metadata": {
    "provider": "fixture", "model": "translation-fixture-v1", "mock": true,
    "model_version": "1", "prompt_version": "multilingual-translation-v1",
    "elapsed_ms": 0.5
  },
  "usage": null,
  "language_detection": null,
  "failure": null,
  "requires_human_review": true,
  "review_reasons": [
    "translation_quality_unvalidated", "semantic_preservation_requires_review", "mock_output"
  ],
  "verification_performed": false
}
```

The original text is always taken from the validated caller input, never echoed
back by the model. Whitespace and Unicode normalization form remain unchanged.
Targets are exactly en/pcm/ha/yo/ig. Source adds `mixed`, `und`, and None (detect).
A model or detector reporting an unknown segment causes whole-input abstention;
partial translations are not returned. Explicit source selection skips detection
and does not prove that the selection is correct. A model-reported conflict
abstains. No language-quality or target-language classifier is added.

| Status | Translation text | Meaning |
| --- | --- | --- |
| review_required | Present | Checks passed or uncertain; compare with original before use |
| unchanged | Exact original | Source equals target; no translation call |
| abstained | Null | Unknown segment, unsupported/conflicting source, or model abstention |
| failed | Null | Provider/schema/language mismatch/preservation failure; see failure |

All statuses require human review, including consequential electoral statements.
This intentionally avoids a fallible new classifier deciding which statements
can bypass review. There is no verified or publishable status. `uncertain=false`
means no additional uncertainty signal fired; it does not remove the review gate.
Confidence below 0.8, model uncertainty, ambiguity flags, uncertain self-checks or
uncertain detected language force `uncertain=true`. The 0.8 threshold is a routing
heuristic, not a calibrated probability. Unknown/identity outputs have null
translation confidence rather than invented certainty.

`preservation` holds eight required model self-checks. Literal checks independently
compare numerical-token multisets, uppercase ASCII acronyms, and exact occurrence
counts of caller-provided `protected_spans`. Written negation-cue counts
are compared for named source and target languages (en/pcm/ha/yo/ig). Mixed
source text requires contextual review. Any mismatch or model-reported
failed check produces `PRESERVATION_FAILED` with no translated text. Protected
spans must already occur in the original; use them for known names, parties,
locations and date literals. They are never invented or extracted by this module.

These checks do not prove semantic preservation, identify every entity, detect
swapped numerical roles, or validate attribution/negation across all languages.
Dates written in words need protected spans for exact deterministic preservation.
Literal formatting/case changes may cause conservative false rejections. Model
self-reports can miss errors. Native review must compare the full texts.

### Calls, failures, usage and privacy

- Explicit supported source: one translation call; same-language or explicit
  `und`: zero provider calls. No automatic retry, fallback or back-translation.
- Automatic source: one existing language call then at most one translation call.
  Nonlinguistic input can abstain locally without either call. A detection failure
  returns `failed`, never successful unknown-language classification.
- Provide explicit source if an upstream stage already identified it; callers are
  responsible for carrying mixed/unknown status correctly. Do not call the provider
  separately and then call the pipeline for the same job.
- On successful detection, `language_detection` retains its original LanguageResult,
  prompt/model metadata and usage. Top-level `usage` covers translation only. On
  detection failure it covers that failed call and `failure.stage` identifies it;
  top-level prompt metadata then names the language prompt. Counts are never summed.
- Missing model version, usage or individual counts remain null. Invalid reported
  metadata fails validation. Provider HTTP/unparseable failures may have unknown
  usage; unknown is not zero cost. Resolved model version belongs to that call.
- `failure` carries a fixed code, stage and retryable hint. Existing Gemini codes
  remain unchanged. Added codes include LANGUAGE_MISMATCH, PRESERVATION_FAILED,
  MOCK_FIXTURE_MISSING and PROVIDER_ERROR (sanitized unknown custom-provider code).
  A missing detector in automatic mode yields CONFIGURATION_ERROR. Malformed model
  output yields MALFORMED_RESPONSE or SCHEMA_VALIDATION_ERROR. No errors are mapped
  to evidence verdicts. Unexpected programming exceptions still fail the job.
- Invalid caller inputs raise Pydantic ValidationError before provider access;
  backend must sanitize these errors because validation details may contain input.
  Adapters are lower-level interfaces; use the pipeline to apply preservation and
  review policy. Provider implementations must honor the ProviderError protocol.
- Existing per-operation timeout, response-byte cap, output-token cap, no-redirect
  policy and credential handling are reused unchanged. A per-operation timeout is
  not a total job deadline. Long inputs may hit the output cap and fail closed.
  No server, persistence, cache, queue, logging or privileged tools are introduced.

Backend integration remains opt-in and owner-controlled: authorize/minimize text,
supply UUIDs and optional protected spans, choose one invocation path, set total
job deadlines and quotas, persist approved fields, route review and enforce
publication permissions. Never log full requests/results, HTTP traffic, exception
locals or raw validation errors. The model receives the request JSON (including
text, language choices, UUID and protected spans), not credentials in the prompt.
Existing TextPipeline.run/run_with_metadata and LanguagePipeline.run signatures
and contracts are unchanged. No evidence assessment or Phase 3 is implemented.

## Remaining evaluation gates

19 synthetic fixture cases cover the eight English-to/from-local directions,
mixed input, negation, attribution, synthetic candidates/parties, dates/results,
counts, ambiguity, diacritics, OCR noise, unknown input and injection-shaped text.
Mock routing additionally covers all 25 supported source/target pairs, including
identity. This is software contract coverage, not accuracy evidence.
Human-reviewed data is kept separate as described in
[evaluation/translation/README.md](evaluation/translation/README.md).

No live Gemini call, live translation schema compatibility, latency/load/cost
benchmark, native-speaker evaluation, backend deployment or service integration
has been performed. Before public adoption, native speakers must evaluate held-out
material in every direction and adjudicate critical meaning changes. Account/model
compatibility, privacy suitability, thresholds and review workload remain open.

## Delivery evidence — 2026-11-15

Locally verified; not approved for production use. Base remains `9ccdcf3`.
No commit, push, PR, merge or backend wiring was performed. Primary checkout,
`ai-engineer-dev` and the pre-existing translation worktree retain their original
Git status entries. All 11 changed files are AI-owned:

| Path relative to this module | Change |
| --- | --- |
| __init__.py | Add translation exports; retain existing exports |
| providers/gemini.py | Generalize internal request annotation to BaseModel; no transport behavior change |
| translation_schemas.py | Strict request, model, provider, failure and public result contracts |
| translation_prompts.py | multilingual-translation-v1 policy |
| providers/translation.py | Gemini adapter and deterministic fixture replay |
| translation.py | Source routing, literal checks, abstention, errors and review policy |
| tests/test_translation.py | 151 new deterministic cases |
| evaluation/fixtures/translation.json | 19 synthetic fixture cases |
| evaluation/translation/README.md | Separate native evaluation plan and limitations |
| README.md | Link the new public interface and update deferred scope |
| TRANSLATION.md | Design, assumptions, examples and delivery evidence |

Verification from this worktree's backend directory, after final code edits:

```sh
PYTHONDONTWRITEBYTECODE=1 /tmp/ai-translation-tools/bin/python -m pytest -p no:cacheprovider app/modules/ai/tests -q
PYTHONDONTWRITEBYTECODE=1 /tmp/ai-translation-py312/bin/python -m pytest -p no:cacheprovider app/modules/ai/tests -q
/tmp/ai-translation-tools/bin/ruff check --no-cache app/modules/ai
git diff --check
```

| Check | Observed result |
| --- | --- |
| Full AI suite, Python 3.14.4 | 404 passed, 0 failed, 1 skipped; 0.99 seconds |
| Full AI suite, Python 3.12.16 | 404 passed, 0 failed, 1 skipped; 1.12 seconds |
| Ruff 0.14.3 (prior module baseline) | Passed |
| Tracked Git whitespace check | Passed |
| Git no-index whitespace checks on every new file | Passed; no whitespace diagnostics |
| Changed-file ownership check | All 11 paths under backend/app/modules/ai/ |
| Documented request/response JSON | Both validate against public Pydantic contracts |

Both runtimes used Pydantic 2.14.3, httpx 0.28.1 and pytest 9.2.0. The only skip
is the existing opt-in live Gemini test. No network inference was performed.
The existing 253 AI cases and all 151 added cases pass; triage, execution metadata
and language pipelines remain compatible under their regression tests.

An initial Ruff 0.17.5 run enabled additional checks and flagged six pre-existing
import blocks outside this feature. New-file findings were corrected; unrelated
files were preserved. The final full-module check uses the same Ruff version as
the prior module verification record. No dependency manifests were changed.
A test-check helper initially treated Git no-index's normal difference exit code
as failure; rerunning with its documented difference semantics and checking all
whitespace diagnostics confirmed no whitespace issues.

The final run has no pytest warnings. A regression test confirms that malformed
custom-provider objects are revalidated without serialization warnings containing
content. Full backend/service tests and schema migrations were not run because no
backend contracts, database code or infrastructure changed.

Next action: owner review of this local implementation, followed by separately
approved native-speaker evaluation and backend adoption. This delivery does not
claim production translation quality or authorization to publish translations.
