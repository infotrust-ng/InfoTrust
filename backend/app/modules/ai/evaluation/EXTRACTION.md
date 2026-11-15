# Extraction and relevance evaluation

`fixtures/extraction.json` contains 33 synthetic cases, explicitly marked
`synthetic=true` and `native_reviewed=false`. Expected responses are deterministic
contract fixtures, not collected Gemini predictions or native-speaker ground truth.
Some cases intentionally abstain. Passing fixture replay is not model accuracy.

## Reproduce

From backend/:

```sh
python -m pytest app/modules/ai/tests/test_extraction.py app/modules/ai/tests/test_extraction_metrics.py -q
```

The fixture replay runs through both public triage methods. Coverage includes:
independent/compound assertions, overlapping contextual quotes, direct/indirect
reporting and nested speakers, negation, dates/times/locations, election figures,
conditions, predictions, questions, opinion, satire, calls to action, missing
referents/relative dates, conflicting reports, OCR, mixed en/pcm and yo/en,
diacritics, repeated text at different offsets, and instruction/source/citation
forgery. Four controlled groups cover party allegations, candidate result claims,
institution announcements and political praise/criticism (8 pairwise comparisons).

The negative tests mutate model output while leaving source text fixed, so fabricated
names, figures, attributions and source references cannot accidentally become valid
by modifying their source. Context-check tests exercise clipped reporting scope,
lost negation/modality, nested speakers, speculative factual classification and
suppression of verification flags on abstention. Transport tests inspect separated
system/data messages and single invocations, not live injection resistance.

## Metrics API

Use `app.modules.ai.evaluation.extraction_metrics` with validated Pydantic Claim
and Relevance objects, comparing predicted output to independently annotated data:

```python
from app.modules.ai.evaluation.extraction_metrics import (
    extraction_scores, relevance_scores, relevance_consistency,
)

# expected/predicted below are ModelTriage values for the same submission.
metrics = extraction_scores(source_text, expected.claims, predicted.claims)
relevance = relevance_scores([expected.relevance], [predicted.relevance])
# Group only matched counterfactuals with the same electoral subject matter.
consistency = relevance_consistency({"party_swap": [variant_a.relevance, variant_b.relevance]})
```

| Metric | Definition and limitation |
| --- | --- |
| atomic_exact | Multiset precision/recall/F1 on (text, kind); merging/omission/duplicates lose credit; no semantic matching |
| span_exact | Multiset precision/recall/F1 additionally requiring original_quote/start/end |
| source_span_validity | Fraction of predicted quotes matching exact source offsets; a valid quote can still be non-atomic or misleading |
| attribution accuracy_on_matched_spans | Correct exact attribution (including null) over one-to-one gold-matched spans |
| attribution attributed_coverage | Correct non-null attribution over all non-null gold attributions; exposes omissions hidden by matched-only accuracy |
| relevance accuracy | Exact relevant/null value and topic-set agreement with aligned gold; rationale wording and topic order excluded |
| relevance consistency | Pairwise agreement within controlled swap groups; consistently wrong labels also score perfectly, so report accuracy alongside it |

Every rate includes its denominator; empty denominators return None. Duplicate
predictions do not inflate recall or attribution credit. Exact attribution matching
handles duplicate spans one-to-one without depending on prediction order. These
scores do not validate factual truth or source authenticity. Keep failures and
abstentions in the evaluation population; do not silently drop rejected requests.
Do not average undefined rates as perfect scores. Report schema/validation rejection
and abstention coverage separately from quality on returned claims.

## Human-reviewed data (not included)

Store native-reviewed examples separately from these synthetic fixtures in an
access-controlled, versioned held-out dataset with provenance/consent, reviewer
qualifications, annotation instructions, adjudication and licensing. Do not relabel
these unreviewed cases as human gold. Keep training/prompt-development material
separate from the final holdout.

Before adoption, reviewers should annotate atomic boundaries, sufficient context,
reporting chains, negation/modality, numbers, source spans, missing information,
claim kind and electoral topics for en/pcm/ha/yo/ig and code-switching. Include
matched party/candidate/institution swaps and criticism/praise; inspect disagreements
and differences in abstention/rejection rates by language and viewpoint.

Measure semantic extraction precision/recall, critical meaning-change rate,
attribution correctness/coverage, relevance accuracy and swap consistency, native
reviewer agreement, uncertainty calibration and review burden. Exact-match metrics
here are diagnostic proxies, not substitutes for semantic review. Set thresholds
with reviewers before evaluating the held-out set. Separately measure live Gemini
schema compliance, latency, usage, failure/rejection rates and prompt-injection
behavior. No live or human-reviewed accuracy claim is made by this delivery.
