# Complete short answers for InfoTrust Reader

**Backend owner review requested.** The current QA builder emits an ordered `display` array. A headline can introduce several statements, while caveats and sources appear later. The Reader plays the full array at M1.

Add an optional top-level `short_answer` object to the serialized QA response. Keep `display`, its order and its existing roles intact. Old clients continue reading `display`. New clients play all of it when `short_answer` is absent, null or invalid.

| Proposed field | Meaning |
| --- | --- |
| `short_answer.block_indices` | Strictly increasing, unique, zero-based positions in this response's final `display`. Includes the complete answer and every necessary qualifier, translation notice and source. |
| `short_answer.evidence_indices` | Ordered subset of those positions whose role is `source`. References the same exact source lines, including dates and replacement notices. |

For a structural example, consider roles [headline, statement, statement, caveat, source, source]. If the first statement stands alone, the caveat applies and the first source is its complete evidence, the builder may return `{"block_indices":[1,3,4],"evidence_indices":[4]}`. The client reads those blocks verbatim. The original six blocks remain visible and available to read in full.

The backend owner would compute the indices after final formatting using statement-to-evidence IDs and explicit caveat applicability. Require at least one substantive answer and all its cited sources. Preserve the full applicable language pair when a translation qualifies a statement. Omit the field for unresolved scope, conflicting evidence, missing provenance, hold-for-review outcomes or an answer that would become misleading in isolation. Duration alone never determines membership.

Proposed pytest coverage includes legacy responses, the example above, shared caveats across statements, multiple sources, superseded records, translations, missing evidence and indices invalidated by a reordered display. Client tests should exercise absent metadata, invalid roles, duplicated/out-of-range indices and the full-sequence fallback. The owner still needs to approve naming and decide which backend representation can prove caveat applicability.
