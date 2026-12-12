# Track 1 held-out acceptance set

**Authorship:** written by an independent Claude subagent without access to the system's rules, code or tests. Labels are agent-written and NOT human-verified. All content is synthetic: only fictional parties ("Party A" to "Party E") and invented people; real state names and generic institutions (INEC, "the electoral commission") appear for realism only. No real events are described.

## triage_heldout.jsonl (120 items)

Fields: `id`, `text`, `language`, `translation_en` (non-English items), `kind`, `checkworthy`, `electoral_relevant`, `harm_priority`, `call_to_action`, `notes`, optional `author_confidence: "low"`.

- `kind`: factual | opinion | prediction | conditional | satire | hearsay_insufficient_context | question
- `checkworthy`: true only if the text asserts a specific verifiable election-relevant fact (who/what/where/when). False for opinions, predictions, speculative conditionals, satire, pure questions, vague hearsay and non-electoral items. A rumour phrased as a question but containing a specific claim (e.g. "they say X withdrew, is it true?") is labelled factual/checkworthy.
- `electoral_relevant`: false for football, food prices, weather, power supply.
- `harm_priority` (if the claim were false): urgent = could stop people voting or endanger them now (fake postponement, stay-at-home, violence warnings, wrong date/place, fake SMS voting); high = results/rigging, vote buying, ballot secrecy, impersonation of officials, synthetic media of candidates, candidate withdrawal; normal = procedural/logistical specifics; low = not checkworthy, non-electoral or harmless. Every non-checkworthy item is `low`.
- `call_to_action`: asks readers to share, forward or act (stay home, go somewhere, vote).

Counts by language: en 40, pcm 25, mixed 15, ha 14, yo 13, ig 13.
Counts by kind: factual 81, prediction 8, question 8, opinion 7, conditional 7, hearsay_insufficient_context 5, satire 4.
checkworthy: true 70, false 50. electoral_relevant: true 108, false 12.
harm_priority: urgent 28, high 23, normal 19, low 50. call_to_action: true 20, false 100.

## matching_heldout.jsonl (80 pairs)

Fields: `id`, `anchor_id`, `anchor` (English, previously fact-checked claim), `candidate`, `candidate_language`, `equivalent`, `variation`, `notes`, optional `author_confidence: "low"`.

`equivalent` is true only if a fact-check of the anchor would directly answer the candidate with the same verdict. Ten anchors (A1-A10), each reused by 8 candidates mixing equivalent variants and hard negatives.

equivalent: true 38, false 42.
Candidate language: en 61, pcm 5, ha 4, yo 4, ig 3, mixed 3.
Variation (equivalent=true): paraphrase 7, typo 5, pidgin 5, abbreviation 4, hausa 4, yoruba 4, igbo 3, mixed_language 3, word_order 3.
Variation (equivalent=false): negation_flip 8, different_place 7, modality_change 7, different_speaker 5, unrelated_same_topic 5, different_number 4, different_election_type 4, different_date 2.

## Low-confidence items (language quality)

Triage: T-105, T-107, T-108, T-109, T-114, T-120 (Yoruba/Igbo phrasing).
Matching: M-018, M-032, M-040, M-064, M-069 (Igbo/Yoruba translations).

`SHA256SUMS` covers both JSONL files.
