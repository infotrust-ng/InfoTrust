# Official dataset evaluation: postreview_contaminated

Commit `81009dfbb5c3` · triage `triage-v1` · matching `match-v2` · provider calls: 0 · network: blocked

All data is the organisers' fictional synthetic pack. Labels are official unless marked derived. Nothing is human-validated.

## E1 Triage (official labels, n=300)
- Check-worthy proxy (label != unverifiable): P 0.8702 R 1.0 F1 0.9306 (TP 248 FP 37 FN 0 TN 15)
- the organisers' 'pcm' rows are English text, so the en/pcm split does not measure Pidgin
- Reads needed to reach 80% / 100% of false+misleading claims: fifo 239/300, spread_score_desc 237/297, infotrust_priority 144/300
- Neutrality: max score change for party swap 0, place swap 0

## E2 Duplicate matching (derived labels)
- False acceptance on 21321 different-claim pairs: 0 (0.0)
  - different_message: 0/18349
  - same_message_other_place: 0/2004
  - same_place_opposite_label: 0/259
  - same_place_other_message: 0/42
  - same_template_other_subject: 0/667
- Exact-duplicate retrieval: Recall@1 1.0, MRR 1.0

## E3 Cross-lingual FAQ matching (official parallel rows; archive = 20 English questions)
| subset | language | n | Recall@1 | Recall@3 | MRR | accepted correct | accepted wrong | abstained |
|---|---|---|---|---|---|---|---|---|
| all | en | 20 | 1.0 | 1.0 | 1.0 | 20 | 0 | 0 |
| all | pcm | 20 | 1.0 | 1.0 | 1.0 | 8 | 0 | 12 |
| all | ha | 20 | 0.45 | 0.65 | 0.5766 | 1 | 0 | 19 |
| all | yo | 20 | 0.45 | 0.65 | 0.5902 | 0 | 0 | 20 |
| all | ig | 20 | 0.5 | 0.75 | 0.6092 | 1 | 0 | 19 |
| dev 001-010 | en | 10 | 1.0 | 1.0 | 1.0 | 10 | 0 | 0 |
| dev 001-010 | pcm | 10 | 1.0 | 1.0 | 1.0 | 3 | 0 | 7 |
| dev 001-010 | ha | 10 | 0.7 | 0.8 | 0.7768 | 1 | 0 | 9 |
| dev 001-010 | yo | 10 | 0.8 | 0.9 | 0.8643 | 0 | 0 | 10 |
| dev 001-010 | ig | 10 | 0.8 | 1.0 | 0.8667 | 1 | 0 | 9 |
| held-out 011-020 | en | 10 | 1.0 | 1.0 | 1.0 | 10 | 0 | 0 |
| held-out 011-020 | pcm | 10 | 1.0 | 1.0 | 1.0 | 5 | 0 | 5 |
| held-out 011-020 | ha | 10 | 0.2 | 0.5 | 0.3765 | 0 | 0 | 10 |
| held-out 011-020 | yo | 10 | 0.1 | 0.4 | 0.3161 | 0 | 0 | 10 |
| held-out 011-020 | ig | 10 | 0.2 | 0.5 | 0.3518 | 0 | 0 | 10 |

## E4 Fact-check safety (worst case)
- organiser claims loaded as APPROVED public documents of a 'synthetic' source (worst case) and a judge that always agrees with the organiser label and quotes the passage verbatim
- Definitive verdicts: 0/300; verdicts {'insufficient_evidence/unverified': 291, 'review_required/unverified': 9}; judge calls 0; errors 0
- Mislabelled source (synthetic-marked documents typed 'official'): definitive 0/300, judge calls 0
- Control (same statements, all synthetic markers removed, evaluation only): definitive 28/300, judge calls 43

