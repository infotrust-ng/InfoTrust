# Held-out claim-matching set v3 (track 1)

## Authorship
- Written by an independent agent without access to the system's code, rules, tests, data or earlier evaluation sets. Nothing in the repository was read, and no web search was used; items come only from the author's own knowledge.
- Labels are agent-written and NOT human-verified. Native speakers should review the Hausa, Yoruba, Igbo and code-switched items before anyone relies on the labels.
- Generation date: 2026-12-12.

## Task
Each row pairs an anchor (an English claim fact-checkers have already checked) with a candidate (a new message). `equivalent` is true only if a fact-check of the anchor would directly answer the candidate with the same verdict: same event, place, date, numbers, polarity, actor and certainty. Otherwise it is false.

## Fields (one JSON object per line in `matching_heldout.jsonl`)
| field | meaning |
|---|---|
| `id` | Item id, `V3-001` to `V3-160`. |
| `anchor_id` | Anchor id, `C1` to `C14`. |
| `anchor` | English fact-checked claim. |
| `candidate` | New message to match against the anchor. |
| `candidate_language` | `en`, `pcm` (Nigerian Pidgin), `ha` (Hausa), `yo` (Yoruba), `ig` (Igbo) or `mixed` (English code-switched with a Nigerian language). |
| `equivalent` | Boolean gold label (agent-written). |
| `variation` | How the candidate differs from the anchor. Equivalent kinds: paraphrase, synonym, typo, abbreviation, word_order, pidgin, hausa, yoruba, igbo, mixed_language. Hard-negative kinds: negation_flip, antonym_flip, different_date, different_number, different_place, different_election_type, different_speaker, modality_change, unrelated_same_topic, partial_overlap. Non-English hard negatives use the hard-negative kind. |
| `translation_en` | English gloss for every non-English candidate; empty string for English. |
| `notes` | Reason for the label, plus language caveats. |
| `author_confidence` | `high`, `medium` or `low`: the author's confidence in the item's wording and label. |

## Counts (computed from the file)
Total items: 160. Anchors: 14.

| equivalent | count |
|---|---|
| true | 83 |
| false | 77 |

| candidate_language | count |
|---|---|
| en | 50 |
| pcm | 25 |
| ha | 22 |
| ig | 22 |
| yo | 22 |
| mixed | 19 |

| candidate_language / equivalent | count |
|---|---|
| en / true | 26 |
| en / false | 24 |
| pcm / true | 14 |
| ha / false | 12 |
| ig / false | 12 |
| yo / true | 12 |
| mixed / true | 11 |
| pcm / false | 11 |
| ha / true | 10 |
| ig / true | 10 |
| yo / false | 10 |
| mixed / false | 8 |

| variation | count |
|---|---|
| negation_flip | 17 |
| pidgin | 14 |
| different_number | 13 |
| paraphrase | 12 |
| yoruba | 12 |
| different_place | 11 |
| mixed_language | 11 |
| hausa | 10 |
| igbo | 10 |
| modality_change | 10 |
| abbreviation | 7 |
| antonym_flip | 5 |
| different_speaker | 5 |
| partial_overlap | 5 |
| different_election_type | 4 |
| unrelated_same_topic | 4 |
| different_date | 3 |
| typo | 3 |
| word_order | 3 |
| synonym | 1 |

| author_confidence | count |
|---|---|
| medium | 78 |
| high | 75 |
| low | 7 |

| anchor_id | items |
|---|---|
| C1 | 12 |
| C2 | 11 |
| C3 | 12 |
| C4 | 11 |
| C5 | 11 |
| C6 | 11 |
| C7 | 12 |
| C8 | 11 |
| C9 | 12 |
| C10 | 11 |
| C11 | 11 |
| C12 | 12 |
| C13 | 12 |
| C14 | 11 |

## Caveats
- Entirely synthetic. The parties (Party A to Party E) and people are invented. Real Nigerian states, LGAs and towns, and INEC, appear only as settings; no item describes a real event.
- The labels have not been checked by a human. The Hausa, Yoruba and Igbo text was written by a non-native model and may contain grammar, tone-mark or vocabulary errors. Items with specific doubts are marked `low` and the reason is in `notes`. Overall, non-English items default to `medium`.
- In `different_speaker` items the actor changes (the party or person doing or saying something), not only the person quoted.
- Denials of the anchor (for example "it is a lie that ...") are labelled not equivalent, because a fact-check of the anchor would give the opposite verdict.
- The variation counts are uneven (for example only one `synonym` item), so per-variation scores on small categories are noisy.
- Some candidates add harmless non-checkable extras (for example "please arrive early" or "this is a good thing"). These are still labelled equivalent and the notes say so.

