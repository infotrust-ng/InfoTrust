# Track 1 held-out acceptance set v2

## Authorship
Written by an independent Claude subagent without access to the system's rules, code, tests or earlier evaluation sets; labels are agent-written and NOT human-verified.

All content is synthetic. Parties are fictional ("Party A" to "Party E"); all people are invented. Real Nigerian state, LGA and town names and generic institutions (INEC, "the electoral commission") appear only as setting. No item describes a real event. Hausa, Yoruba, Igbo and Pidgin text was written by the agent and may contain non-native phrasing; items marked `"author_confidence": "low"` are the least certain (label or language).

## triage_heldout.jsonl (150 items)
Fields: `id`, `text`, `language` (en | pcm | ha | yo | ig | mixed), `translation_en` (non-English only), `kind`, `checkworthy`, `electoral_relevant`, `harm_priority`, `call_to_action`, `notes`, `author_confidence`.

- `kind`: factual | opinion | prediction | conditional | satire | hearsay_insufficient_context | question.
- `checkworthy`: true only if the text asserts a specific, verifiable, election-relevant fact. False for opinions, predictions, speculative conditionals, satire, pure questions (including questions that embed a rumour), vague hearsay and non-electoral content.
- `electoral_relevant`: false for sport, prices, weather, religious events and school news.
- `harm_priority` (how fast a fact-checker must look if the claim were false):
  - urgent: could stop people voting or endanger them now (fake postponement/relocation/date, stay-at-home, violence or danger warnings, fake voting methods, claimed cancellation).
  - high: results, rigging, collation, vote buying, ballot secrecy, impersonation of officials, synthetic media of candidates or officials, candidate withdrawal or disqualification.
  - normal: procedural or logistical specifics (opening times, materials arriving, PVC collection, card-reader counts, negated "not moved" claims).
  - low: every non-checkworthy item.
- `call_to_action`: true if the message explicitly tells the reader to do something (go/don't go, forward, come early, etc.).

Counts:
- language: en 45, pcm 30, mixed 20, ha 19, yo 18, ig 18
- kind: factual 100, opinion 9, prediction 9, hearsay_insufficient_context 9, satire 8, question 8, conditional 7
- checkworthy: true 81, false 69
- electoral_relevant: true 131, false 19
- harm_priority: urgent 25, high 33, normal 23, low 69
- call_to_action: true 27, false 123

## matching_heldout.jsonl (100 pairs)
Fields: `id`, `anchor_id` (B1 to B12), `anchor` (English claim assumed previously fact-checked), `candidate`, `candidate_language`, `equivalent`, `variation`, `notes`, `author_confidence`.

- `equivalent`: true only if a fact-check of the anchor would directly answer the candidate with the same verdict.
- `variation`: the main way the candidate differs. Equivalent kinds: paraphrase, typo, abbreviation, word_order, pidgin, hausa, yoruba, igbo, mixed_language. Hard-negative kinds: negation_flip, antonym_flip, different_date, different_number, different_place, different_election_type, different_speaker (speaker or acting party differs), modality_change (possible/planned/expected vs done), unrelated_same_topic, partial_overlap.

Counts:
- equivalent: true 48, false 52; every anchor has 4 equivalent and 4 or 5 non-equivalent candidates (B1, B3, B4, B6 have 9 pairs; others 8)
- candidate_language: en 76, pcm 7, ha 5, yo 5, mixed 5, ig 2
- variation: paraphrase 9, different_place 8, pidgin 7, modality_change 7, abbreviation 6, partial_overlap 6, typo 5, hausa 5, yoruba 5, mixed_language 5, negation_flip 5, different_election_type 5, unrelated_same_topic 5, different_number 5, antonym_flip 5, word_order 4, different_speaker 4, different_date 2, igbo 2

## Integrity
`SHA256SUMS` holds `sha256sum *.jsonl` for this directory.
