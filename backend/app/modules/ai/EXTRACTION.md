# Phase 2 claim extraction and relevance hardening

RPI standard feature; research/plan recorded before implementation on 2026-11-16.
Base: `e1e8a2645595e68c4921dc6b73dbd1c32e8e1765`, merged translation PR #18.
Worktree: `/tmp/AI-election-ai-claim-hardening`; branch: `ai/claim-extraction-hardening`.
All previous worktrees and their local changes are preserved. No active ledger
claim overlaps this user-authorized AI task. No commit or publication is authorized.

## Findings and integration assumptions

The existing pipeline returns language, claims and relevance in one Gemini call.
It validates exact source quotations/offsets but not grounding of claim text or
attribution, duplicate extraction, or relevance contradictions. Model responses
from legacy custom providers are less strictly revalidated than Gemini output.
The v1 prompt is too brief to specify atomicity, reporting scope, conditions,
missing context and party-neutral relevance consistently.

Keep `TextPipeline.run(TextInput) -> TriageResult` and
`run_with_metadata(TextInput) -> TriageExecution` unchanged. Reuse all existing
Pydantic fields; no shared schemas, backend contracts or language interfaces change.
Claim `text` will be an extractive assertion contained in its contextual
`original_quote`. Paraphrases are rejected by the hardened pipeline. This deliberate
validation tightening prevents invented names, numbers and citations in claim text.
The provider remains responsible for semantic extraction; local checks cannot prove
completeness, atomicity, scope or meaning. Every output continues to require review.

Model -> strict existing schema -> shared source/context checks -> conservative
review routing -> original result shape (+ optional existing usage envelope).
No second call, translation, external retrieval or Phase 3 assessment is introduced.

Alternatives: prompt-only changes cannot reject fabricated details; a new NLP
dependency or second model call adds unmeasured cost and complexity; changing shared
schemas would amplify integration work. Choose a versioned prompt and small shared
validation helper, with explicit limitations and synthetic metrics.

Backend retains input authorization, persistence, job deadlines/retries and review
permissions. Current `backend/app/services/claim_pipeline.py` stores/deduplicates
`original_quote`, not atomic `text`, and does not use global abstention to filter
claims. When the pipeline abstains (including local contextual uncertainty), all
claims therefore have `requires_verification=false`; no backend implementation is changed.
Two atomic assertions with the same contextual quote can remain distinct in AI
output but collapse during backend persistence. Backend-owner integration review
must resolve this before claiming end-to-end atomic storage.

## Planned scope and acceptance

Modified: prompts.py, orchestrator.py, README.md,
tests/test_text_pipeline.py (prompt version assertion only), tests/test_language.py
(prompt version and deliberate abstention-policy expectation; language fields unchanged).
Added: claim_validation.py, evaluation/extraction_metrics.py,
evaluation/fixtures/extraction.json, evaluation/EXTRACTION.md,
tests/test_extraction.py, tests/test_extraction_metrics.py, this record.
All paths are under backend/app/modules/ai/. Translation code stays unchanged.

| Requirement | Implementation | Validation |
| --- | --- | --- |
| Atomic assertions and contextual quotes | text-triage-v2 prompt | compound, independent, overlapping quote fixtures |
| Attribution/negation/numbers/dates | extractive text, source validation, review | forged attribution, omitted negation, invented facts |
| Conditions, predictions, opinions, satire | prompt and conservative routing | type-specific fixtures and unsafe factual classification |
| Viewpoint-neutral relevance | explicit topic rules, consistency validation | balanced party/candidate/institution and praise/criticism pairs |
| Injection/citations | separate untrusted message, no tools, grounding | instruction override, source/relevance forgery, fabricated URL |
| Compatibility and errors | shared validation on both methods | legacy/metadata providers, full suite, single-call and usage checks |
| Honest evaluation | synthetic fixtures and denominator-aware metrics | negative metric examples; native holdout kept separate |

Security: submitted text and model output are untrusted; only fixed error codes
leave validation failures. No content logging, credentials, privileged tools,
publication or truth verdict is added. False attribution embedded in the input is
not independently authenticatable; even a correctly quoted source remains unverified.
Rollback is to revert this isolated feature before adoption; no persistent changes
or migrations. Live model and human-reviewed evaluation remain release gates.

## Implemented behavior and public compatibility

Both public pipeline signatures and all existing Pydantic field sets remain
unchanged; language and translation implementations are untouched. The Gemini
transport and provider APIs are unchanged. `text-triage-v2` is now used for triage.
One provider call per method invocation remains the rule; metadata-aware providers
are not retried through the legacy method. Usage remains call-local and absent
counts remain unknown. Source input is retained verbatim, including Unicode and
whitespace. Schema validation is strict on both legacy and metadata-aware paths,
including constructed Pydantic objects; serialization warnings do not leak content.

Behavior deliberately tightens: `claim.text` must be an exact token-aligned extract
within its original_quote. Attribution must occur as a whole expression within
that quote. Overlapping quotes and distinct atomic text sharing the same context
are allowed; identical repeated claim/span triples fail. Repeated text at different
source positions remains distinct. This does not preserve permissive v1 acceptance
of paraphrases, invented source details, coerced field types or contradictory
relevance labels; custom providers must adopt the v2 prompt/validation rules.

Removing a recognized negation cue from a contextual quote triggers
`NEGATION_CONTEXT_LOSS`. The checks cover English, Nigerian Pidgin and bounded
patterns in Hausa, Yorùbá and Standard Igbo. A clipped source span that omits
a recognized cue in adjacent sentence context triggers review. Modality checks
cover English/Pidgin. Simple reporting links are checked conservatively; nested reporting or
unclear speaker roles escalate to review. Missing attribution, clipped context,
conditional statements, visibly misclassified questions/opinions/predictions/satire,
unclear claims and unknown relevance cause abstention. Model uncertainties also
cause abstention. Unknown language segments and existing low-language-confidence
policy remain conservative. On any abstention, all returned claims retain their
source fields and kind but have requires_verification=false. This prevents the
current backend candidate filter from treating abstained output as verification
work. It does not authenticate speakers or classify factual truth.

Relevance policy accepts true only with electoral topics, false only with
political_commentary/unrelated, and normalizes ambiguous relevant/null or unknown
combinations to relevant=null/topics=[unknown]. Duplicate/contradictory topic sets
fail. No party or candidate identity is used by deterministic routing. Explicit
SUPPORTED/CONTRADICTED tokens in the generated relevance rationale fail closed;
quoted source text containing those tokens remains untrusted data. New URLs in
model-generated fields are rejected; URLs present in input trigger an unverified
source-reference review reason and are never retrieved or treated as evidence.

New fixed ProviderError codes:

- UNGROUNDED_CLAIM_TEXT: blank, unanchored or partial-token extracted text.
- UNGROUNDED_ATTRIBUTION: source attribution absent from the contextual quotation.
- DUPLICATE_CLAIM: same assertion and source span returned twice.
- NEGATION_CONTEXT_LOSS / MODALITY_CONTEXT_LOSS: a monitored marker was dropped.
- FABRICATED_SOURCE_REFERENCE: model-generated HTTP(S) URL absent from input.
- INCONSISTENT_RELEVANCE: contradictory topics/flag, duplicate topics or blank rationale.
- UNEXPECTED_VERDICT: a verification label was inserted into the relevance rationale.

Existing INVALID_SOURCE_SPAN and SCHEMA_VALIDATION_ERROR remain fixed, sanitized
errors. No retry or evidence verdict results from an error. As before, post-provider
validation errors do not carry usage; successful run_with_metadata output does.
Input-validation exceptions can contain submitted data; consumers must sanitize
exceptions and avoid logging requests, results or exception locals.

## Integration limits and release risks

- Schema/API compatibility is retained, but stricter rejection and abstention
  intentionally change which claims can proceed. Both pipelines apply the same rules.
- Backend fallback after ProviderError can still create rules-based candidates.
  Backend owners must review that behavior and quote-based deduplication before
  claiming these AI safeguards govern every downstream candidate.
- Context checks use bounded written cues.
  They can reject valid multi-clause quotes, reporting constructions or negation
  scoped to a different assertion. Mixed-language extraction considers cues in reported languages. Meaning,
  scope and correct language labels still require review.
- Exact substrings can still omit essential context, bind a source incorrectly,
  or contain fabricated information supplied by the user. The checks do not prove
  atomicity, completeness, correct attribution, truth, fairness or source authenticity.
  Non-URL invented citations/claims in free-form rationale are not fully detectable.
- Model language labels can be wrong. A provider can misclassify implicit satire,
  hypothetical statements, OCR errors or topic relevance. Human review remains
  mandatory for every output, even when no local uncertainty signal fires.
- Existing 40-claim/2,000-character quote and provider output limits may prevent
  complete extraction from long documents. The prompt requests explicit uncertainty
  for incomplete extraction; no automatic chunking or extra model calls were added.
- No live Gemini quality/latency/cost test or human-reviewed evaluation was run.
  Synthetic replay confirms contracts, not improved real-world model accuracy.
  Existing backend/service integration tests require their separate dependencies
  and infrastructure; only the full AI suite is required and run for this change.

See [evaluation/EXTRACTION.md](evaluation/EXTRACTION.md) for reproducible coverage,
metric definitions, denominators, and native-reviewed evaluation requirements.

## Verification and delivery record — 2026-11-16

Status: VERIFIED LOCALLY; native/live quality gates remain open. No commit, push,
PR, backend wiring or deployment performed. Primary checkout retains its original
local instruction changes; other worktrees were not modified.

Clean baseline on this base: **404 passed, 0 failed, 1 skipped**, Ruff passed.
After final implementation changes: **568 passed, 0 failed, 1 skipped** on
Python **3.12.16**, pytest **9.2.0**, Pydantic **2.14.3**, httpx **0.28.1**.
The only skipped test is the explicitly opt-in live Gemini smoke test. All
164 added cases passed alongside the existing regression suite. Final pytest run
completed in 2.35 seconds without warnings. No live model call was made.

Commands from this worktree's backend directory:

```sh
PYTHONDONTWRITEBYTECODE=1 /tmp/ai-translation-py312/bin/python -m pytest -p no:cacheprovider app/modules/ai/tests -q
/tmp/ai-translation-tools/bin/ruff check --no-cache app/modules/ai
git diff --check
```

Ruff **0.14.3** (the existing module baseline) passed. Git whitespace checks passed
for tracked changes and every untracked new file using `git diff --no-index --check`.
Credential-pattern and changed-path checks passed; all 12 files are under the AI
module. No dependencies, backend-owned code or shared schema fields changed.
Existing language/translation implementation files and Gemini transport match HEAD.

The 33 fixture replays produced 37 exact atomic matches and 37 valid source spans,
23 matching non-null attributions, 33 matching relevance labels/topic sets, and
8 agreeing viewpoint-swap pairs. These are **exact fixture replays**, not model
predictions: perfect replay agreement establishes plumbing only. Negative metric
tests independently demonstrate penalties for merging, omissions, duplicate output,
wrong spans, lost attribution and viewpoint inconsistency, including the danger
of consistently wrong relevance labels scoring perfectly on agreement alone.

Two existing tests were updated intentionally: the text-pipeline prompt-version
assertion now expects v2; the language/triage compatibility test expects v2 and
verifies unchanged language/relevance/source fields plus suppressed verification
flags on its uncertain fixture. Old synthetic fixtures and all other existing
regression tests were preserved.

Changed files (relative to backend/app/modules/ai/):

| File | Purpose |
| --- | --- |
| prompts.py | text-triage-v2 extraction/relevance policy |
| claim_validation.py | grounding, context and relevance checks |
| orchestrator.py | strict shared validation and abstention routing |
| evaluation/extraction_metrics.py | extraction/span/attribution/relevance metrics |
| evaluation/fixtures/extraction.json | 38 unreviewed synthetic cases (33 original; 5 Hausa/Igbo added 2026-11-18) |
| evaluation/EXTRACTION.md | reproducibility, metrics and separate native-review plan |
| tests/test_extraction.py | positive, adversarial and compatibility behavior |
| tests/test_extraction_metrics.py | denominator and failure-sensitive metric checks |
| tests/test_language.py | explicit v2 safety-policy compatibility expectation |
| tests/test_text_pipeline.py | prompt-version expectation |
| README.md | current prompt version and hardening entry point |
| EXTRACTION.md | research, design, behavior, risks and this evidence record |

Next step: user review of these uncommitted changes. Production adoption still
requires representative native-reviewed evaluation and backend-owner review of
shared-quote persistence/deduplication and error fallback behavior. Rollback before
adoption is to leave this branch unmerged; no migration or persisted state changed.
