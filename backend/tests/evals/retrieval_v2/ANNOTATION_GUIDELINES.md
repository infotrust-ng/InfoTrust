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


## 9. Reviewer recruitment and qualifications

Minimum qualifications per role:

| Role | Requirements |
|---|---|
| Lead reviewer | Nigerian electoral-process knowledge (INEC procedures, election calendar, PVC/BVAS basics); fluent English; has read this document and completed a calibration set of 5 cases with the lead annotator; no conflict of interest with a political party/campaign. |
| Reviewer | Same domain/English requirements; independent of the dataset author; can justify every label with a verbatim quote. |
| Native-language reviewer (pcm/ha/yo/ig) | Native or professionally fluent speaker; translates/validates the question and the evidence quote; native-speaker sign-off is mandatory for any label in that language. A non-native reviewer may be a second reviewer but cannot be the only sign-off. |
| Adjudicator | Lead reviewer or domain expert not involved in the disputed label; final decision recorded with reason. |
| Technical reviewer | Reproduces the runner and quality checks; does not label cases. |

Training: each reviewer completes a calibration set (≥5 cases covering answerable/unanswerable/temporal/citation) with
agreement measured against the lead; below 80% agreement triggers a guideline clarification before production labelling.
Reviewers must not see model output while authoring/labelling. Conflicts of interest are declared in writing.

## 10. Double-review allocation

- **Minimum:** ≥20% of all cases double-reviewed (two independent annotators).
- **Mandatory 100% double review:** every case tagged `temporal_conflict`, `outdated_source`,
  `contradictory_evidence`, `correction_history`, every low-resource-language case (`pcm`, `ha`, `yo`, `ig`), and every
  case whose first review was marked ambiguous.
- **Sampling of the remainder:** random stratified sample by slice/language, seed recorded; do not let reviewers choose
  which cases get a second look.
- **Citations:** ≥20% of citation-labelled claims double-labelled; 100% of claims labelled `supported=false` second-checked
  for the reason/quote.
- Allocation is tracked in the manifest (`inter_annotator_agreement`) and the quality checker fails a genuine dataset that
  violates the minimum or leaves high-risk cases single-reviewed.

## 11. Adjudication procedure

1. Both annotators record independent labels before discussion; the worksheet keeps both IDs.
2. Any disagreement on question, expected evidence, answerability, outcome or citation support goes to the adjudicator.
3. The adjudicator re-reads the primary evidence (not the model output), prefers the label that a verbatim quote supports,
   and records: disputed field, reviewer A label, reviewer B label, final label, reason.
4. If the evidence is insufficient to resolve the disagreement, the case is **retired** (excluded from the dataset with a
   reason) rather than assigned a forced label. Retirements are logged and reported.
5. Unresolved disagreements are never resolved by majority vote of model outputs or by score optimisation.
6. Final labels are committed with `agreement` set (e.g. `2/2`, `2/3 adjudicated`) and adjudication notes.

## 12. Quality checks against fabricated, unsupported or ambiguous labels

Run `python tests/evals/retrieval_v2/review_quality.py --dataset … --manifest … --corpus …` before scoring. It checks:

- every case is `human_reviewed` with real annotator IDs and timestamps;
- expected evidence exists in the supplied genuine corpus (synthetic/test contamination fails);
- every span quote appears verbatim in its evidence and the offsets match;
- citation sources are among expected evidence; unsupported labels carry a reason;
- no duplicate/near-duplicate questions;
- double-review minimum and high-risk allocation;
- distribution warnings (all-supported labels, too few unanswerable cases, single-language coverage, low-resource cases
  without a native-review note).

Manual audit after the mechanical checks: the lead reviewer re-labels a random 10% blind subset; if agreement with the
dataset is below 80%, the dataset is returned for revision. Reviewers must not use the system's own output as labels.
Any label that cannot be tied to a public evidence quote is removed, not guessed. Ambiguity is recorded, not hidden.

## 13. Dataset completion and owner approval

The dataset is complete only when: ≥40 reviewed answer cases (target ≥200 retrieval cases); citation labels present;
≥20% double review (plus all mandatory cases) with agreement recorded; quality checker `ready`; owner approval of the
evidence licence and reviewer panel recorded in `OWNER_APPROVAL_CHECKLIST.md`. Until then no benchmark numbers may be
cited.
