# Translation evaluation boundary

`../fixtures/translation.json` contains only synthetic, unreviewed contract
replays, including deliberately wrong translations. A passing replay measures
software behavior, never linguistic correctness or prompt-injection resistance.
The prompt-injection replay deliberately retains source text; it is not a gold
translation. Do not train/tune against a final quality holdout.

Keep future native-reviewed data in a separate, access-controlled dataset with
version, consent/provenance, reviewer qualifications, adjudication and licensing.
No human-reviewed data is included in this repository or implied by these tests.

Before production use, native speakers must independently review each direction
for en/pcm/ha/yo/ig, including cross-language pairs, dialects, code-switching,
missing/combining diacritics, ambiguous idioms, OCR noise and unsupported languages.
Review names, locations, dates, vote counts, numerical roles, negation, attribution,
modality, completeness, hallucinated details and allegations vs asserted facts.
Include invented names/parties and avoid implying real election outcomes.

Record per-direction semantic adequacy, critical meaning-change rate, omission
and addition rates, abstention coverage/precision, review agreement and burden.
Separately measure schema failures, timeouts, token use and latency with the
configured live model. Set acceptance thresholds with reviewers before evaluating
the held-out set; there are no measured quality thresholds or accuracy claims here.

Literal checks intentionally reject some harmless format changes. They cannot
detect swapped numerical roles, all names, translated number words, attribution
changes or double negation across languages. Model self-checks may be wrong.
Every result requires review, regardless of self-reported confidence.

Run synthetic checks from backend/:
`python -m pytest app/modules/ai/tests/test_translation.py -q`.
Live provider/schema validation and native evaluation remain release gates.
