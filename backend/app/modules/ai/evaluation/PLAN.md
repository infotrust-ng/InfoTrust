# Evaluation design and acceptance

Phase 1: define architecture, contracts, candidate scope and benchmark protocol.
Phase 2: deterministic local tests validate orchestration and parsing. Live inference
quality is unmeasured. Initial candidates: en, pcm, ha, yo, ig; also mixed/unknown.
Raw images/PDF/audio/video, translation execution and evidence assessment are deferred.

Build a versioned annotated dataset with content ID, provenance/license, original text,
language and code-switch spans, atomic claims/source spans/attribution, relevance,
uncertainty, expected abstention/review reasons, annotators and adjudication rationale.
Use native-language reviewers. Split by underlying claim/source/time before prompt
work, to prevent translations or paraphrases leaking into holdout. Freeze holdout.
Never use the synthetic fixture replay cases as an accuracy benchmark.

Include electoral notices, procedural rumors, unrelated politics, allegations, satire,
questions, opinions, missing dates, ambiguous attribution, prompt injection, OCR noise,
code-switching, negation and competing statements. Later evidence fixtures include
missing/conflicting/stale evidence; no Phase 3 assessment behavior is implemented now.

Metrics by language: language accuracy, mixed-language recall, relevance precision/
recall/F1, claim precision/recall, atomicity, attribution/negation preservation, source
span correctness, abstention appropriateness, human-review agreement. Measure schema
failure rate, provider errors, p50/p95 latency and billed cost separately. Schema success
is not factual correctness. Compare deterministic rules and a fixed Gemini configuration.

Local gates: all contract tests pass; preserved original content; zero accepted invented
source spans, verdict fields or publication fields; all outputs require review; all
provider failures are explicit; no backend files modified. Live quality thresholds must
be agreed with reviewers from representative data before public enablement. No invented
numeric accuracy targets. Record sample counts, versions and failure examples.

## JEV experiment specification (Phase 4 execution only)

Official reference: https://docs.typesafe.ai/introduction/quickstart
JEV uses state and typed questions; do not assume the existing backend placeholder
HTTP request is the real service contract. Obtain access/version/auth/limits from official
docs before implementation. No JEV dependency or API call is introduced here.
Evaluate a bounded relevance or review-routing Choice task against deterministic rules
and Gemini on identical held-out inputs. Report accuracy/F1, schema compliance,
concurrent-load behavior, timeouts/failures, p50/p95 latency and cost. Include incomplete
and adversarial content. Predefine a minimum meaningful benefit and acceptable quality
regression with the team. Retain only if measured benefit justifies complexity; otherwise
defer. Never make ingestion depend on JEV or use it as a truth authority.
