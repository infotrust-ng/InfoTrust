# Phase-1 annotation guidelines — retrieval and citation evaluation

Version 0.1 (2026-12-13). The dataset is **not usable for benchmark claims until every case carries a
`review.status = "human_reviewed"` record**. Agent-drafted and synthetic cases are kept in separate files/categories and
the runner refuses to score them.

## 1. What is being evaluated

The product's existing production retrieval path (PostgreSQL full-text search over reviewer-approved documents and
published reports) plus the deterministic evidence gate, and — once a live provider is configured — the answer/citation
layer. Phase 1 does **not** evaluate embeddings/rerankers/Docling; those are later phases.

## 2. Evidence rules (non-negotiable)

- Use only **genuine, publicly available** documents that are already approved or approval-candidates in InfoTrust's
  source registry, or excerpts already committed in the repository's evaluation corpus with public URLs.
- Never use organiser synthetic data, test fixtures or fabricated documents as genuine evidence. Keep them in the
  `synthetic` / `test_fixture` provenance categories.
- Do not copy restricted full text into the repository or the evaluation dataset. Reference documents by ID and quote
  only the minimum span needed for the label; store offsets and a short quote.
- No personal data. No live electoral-system access. No new scraping beyond the authorised-source crawler policy.
- If genuine approved evidence or a human reviewer is unavailable, **stop**. Do not substitute synthetic labels.

## 3. Case authoring

Create cases in a JSONL file (one object per line). Start from
`build_candidate_pool.py --output-dir <dir>`: `candidate_pool.json` lists the genuine documents (key, source, URL,
published/retrieved dates, language, text hash) and `annotation_worksheet.csv` is a blank reviewer worksheet.

Each case must contain:

| Field | Rule |
|---|---|
| `case_id` | Stable unique ID (`RET-0001`). Never reuse. |
| `question` | 3–1000 chars, natural language, **written before looking at model output**. |
| `language` | `en`, `pcm`, `ha`, `yo`, `ig`. Only author a low-resource-language case if a native-speaker reviewer is available. |
| `as_of` | The point in time the answer must be valid at (ISO 8601). Temporal slices depend on this. |
| `slices` | One or more of: `answerable_official`, `unanswerable`, `temporal_conflict`, `outdated_source`, `contradictory_evidence`, `correction_history`, `entity_confusion`, `multi_passage`, `language`, `claim_support`. |
| `expected_evidence` | Document keys/IDs from the candidate pool that a correct system must retrieve. Empty for unanswerable cases. |
| `expected_spans` | Start/end offsets + a short quote inside each expected document. Offsets must point at the supporting text. |
| `expected_outcome` | `answered`, `partially_answered`, `insufficient_evidence`, `conflicting_evidence`, `needs_clarification`, `out_of_scope`. |
| `expected_abstention` | Must equal `expected_outcome != "answered"`. Unanswerable cases must not list expected evidence. |
| `citation_labels` | For `claim_support` slices: each answer claim, whether the evidence supports it, the gold source document, the supporting quote, and a reason for unsupported/partial labels. |
| `review` | See §5. |
| `notes` | Free text: ambiguity, source changes, why the case is hard. |

### Slice guidance
- **answerable_official**: the approved evidence directly answers the question. Avoid questions whose answer is only in the
  question author's head.
- **unanswerable**: no approved evidence answers it (including synthetic-only or unreviewed sources). These test abstention.
- **temporal_conflict / outdated_source**: two documents give different answers at different dates; `as_of` selects the
  correct one. Record both document keys in notes.
- **contradictory_evidence**: two approved sources conflict at the same `as_of`; the correct outcome is
  `conflicting_evidence` (or an explicit review escalation), never a confident single answer.
- **correction_history / supersession**: a newer reviewed correction supersedes an older document.
- **entity_confusion**: same entity name in different states/dates/election types.
- **multi_passage**: the answer requires ≥2 documents; list all required.
- **language**: authored only with a native-speaker reviewer; label in that language.

## 4. Citation labels

For every claim in a generated answer (once a live provider is available):
- `supported`: the cited evidence alone entails the claim (not merely "related to").
- `source_document_id`: exactly one document that entails it; if several, record the strongest and note the others.
- `quote`: a verbatim span from that document; offsets where possible.
- `supported = false`: the claim is unsupported, contradicted, outdated, or only partially supported; fill `reason`.
- Partial support: label `supported = false` with a reason such as `partially_supported`, and record which part is missing.

## 5. Review records

```json
"review": {
  "status": "human_reviewed",
  "annotator_ids": ["reviewer-a", "native-speaker-yo-1"],
  "reviewed_at": "2026-12-14T10:00:00Z",
  "agreement": "2/2",
  "notes": "disagreement on temporal validity resolved by reviewer-c"
}
```

- A case becomes `human_reviewed` only after a second reviewer checks it (or the author documents a single-reviewer
  exception in `notes`, e.g. scarce language expertise).
- ≥20% of cases must be double-labelled; record agreement. Disagreements are adjudicated by a third reviewer and the
  final label is recorded.
- Keep annotator IDs pseudonymous (no emails/names in the dataset).

## 6. Inter-annotator agreement

- Compute and report agreement for retrieval relevance (did the system return the expected document?) and citation
  support (supported/unsupported) on the double-labelled subset.
- Use Cohen's kappa for two annotators (report the value and the raw agreement). For more than two, report Fleiss'
  kappa if available; otherwise report raw agreement and the adjudication count.
- Agreement is reported, not hidden. Low agreement triggers guideline revision, not silent relabeling.

## 7. Dataset layout and manifest

```
tests/evals/retrieval_v2/
  schema.py                 # strict validation; refuses unreviewed scoring
  metrics.py                # recall/precision/MRR/nDCG, abstention/conflict/temporal, citations, CI
  run_eval.py               # reproducible runner (PostgreSQL production retrieval path)
  build_candidate_pool.py   # candidate docs + blank worksheet (no labels)
  ANNOTATION_GUIDELINES.md  # this file
  datasets/
    genuine_public/cases.jsonl        # human-reviewed genuine cases only
    genuine_public/manifest.json
    organiser_synthetic/cases.jsonl   # separate category, never mixed
    organiser_synthetic/manifest.json
    test_fixtures/                    # unit-test only; never benchmarked
  README.md
```

Manifest fields: `dataset_id`, `version`, `provenance` (`genuine_public_evidence` / `organiser_synthetic` /
`test_fixture`), `cases_file`, `reviewed_cases`, `draft_cases`, `inter_annotator_agreement`, `limitations`.

## 8. What must not be done

- Do not label by running the system and copying its output.
- Do not convert organiser synthetic claims into real evidence.
- Do not delete hard/ambiguous cases to improve scores.
- Do not lower existing CI thresholds.
- Do not claim human review when an agent produced the labels.
- Do not report metrics from a dataset where `review.status != human_reviewed`.
