# Grounded question answering (AI module)

Status: 2026-11-18, branch `ai/grounded-qa` from `origin/main` `b2f8c97`. AI-owned
and importable. No endpoint, schema migration, frontend or speech code. No shared
backend contract was changed.

| File | Purpose |
|---|---|
| `qa_schemas.py` | Request, retrieval, evidence and response contracts (strict, frozen, `extra="forbid"`) |
| `qa.py` | `QuestionAnsweringPipeline`: `prepare()` then `answer()` |
| `qa_validation.py` | Deterministic checks, clarification prompts and plain-language text |
| `qa_prompts.py` | Versioned prompts `qa-understand-v2` and `qa-answer-v8` |
| `providers/qa.py` | `GeminiQAProvider` (existing bounded Gemini transport) and `MockQAProvider` (fixture replay) |
| `tests/test_qa.py` | 59 behaviour tests |
| `tests/test_qa_production.py` | 39 failure-injection and production tests |
| `QA_PRODUCTION_READINESS.md` | Production review: GO/NO-GO, blockers, SLOs, deployment and rollback |

## Flow

```python
pipeline = QuestionAnsweringPipeline(
    create_gemini_qa_provider(),                 # retries, deadline, concurrency; no mock fallback
    language_pipeline=language_pipeline,         # optional; a user-selected language wins
    translation_pipeline=translation_pipeline,   # optional; English is shown without it
)
plan = pipeline.prepare(QuestionInput(question_id=..., text=..., selected_language="ha",
                                      asked_at=now_utc, correlation_id=request_id))
evidence = backend_search(plan.retrieval) if plan.status == "ready" else []
response = pipeline.answer(plan, evidence)       # QAResponse; never raises for model faults
```

1. **Prepare.**
   - Resolve the language: the user's choice first, then the existing `LanguagePipeline`.
   - Ask the model for intent, topics, entities, ambiguities and English search queries.
   - Check that every entity and ambiguity is copied exactly from the question.
   - Output one of:
     - `needs_clarification` (the question has an ambiguous name, a relative or missing date, a missing location for a results or polling-place question, an unclear language, or an unconfirmed voice transcript);
     - `out_of_scope`;
     - `unavailable`;
     - `ready`, with a `RetrievalRequest`.
2. **Backend retrieval** (not built). Search official sources and published reports. Optionally report matching claims that are still under review.
3. **Answer.**
   - Unreviewed assessments are removed before the model call.
   - Evidence is shown to the model under local IDs (`S1`…`S12`); backend UUIDs never reach it.
   - If the model calls a question that step 1 accepted `out_of_scope`, the outcome becomes `insufficient_evidence` (code `answer_out_of_scope_overruled`): the voter hears that our sources do not cover it yet, not that the question is off-topic.
   - The output is validated, then translated through the existing `TranslationPipeline`. English is always kept.
   - The result is assembled into accessible blocks.

## Safety guarantees (tested)

| Requirement | How |
|---|---|
| Original question and language preserved | `original_question` is byte-identical; `original_language` and `language_source` are recorded; the first retrieval query is the original text |
| Official and published-report retrieval only | `RetrievalRequest.scopes` is fixed to those two; under-review items are status-only |
| Unreviewed is never fact | The model never sees unreviewed items. With nothing else available, the outcome is `under_review` ("still checking… not true or false yet"). An unreviewed item cannot carry a label. A published report cannot be `REVIEW_REQUIRED`. |
| Source IDs on every statement | An empty list gives `MISSING_CITATION`; an unknown ID gives `INVENTED_CITATION`; the response contract rejects unlisted sources |
| Unsupported conclusions rejected | Numbers and mid-sentence names must appear as whole tokens in the cited excerpts. Negation must be present in English or Pidgin excerpts. Verdict words need a cited published report. URLs not in the sources are rejected. Statements under `insufficient_evidence` are rejected. Any rejection gives `unavailable`, never a partial answer. |
| Missing differs from contradictory | `insufficient_evidence` ("does not mean it is false") versus `conflicting_evidence` (named sources, `hold_for_review`). Published reports on the same claim with different findings force a conflict. |
| Outdated evidence | Evidence that is superseded, labelled `OUTDATED`, or older than `stale_after_days` (365 by default) marks the statement "This may be out of date" and adds a caveat. Current evidence is sent first. |
| Clarification | Plain prompts quote the user's own words: “Which person … do you mean by ‘Musa’?” |
| Translation preservation | Numbers and names are passed as protected spans. A translation is used only if its status is `review_required` and names, locations, dates, numbers and negation are all reported preserved. It is all or nothing, so no mixed-language answers. |
| Prompt injection | Questions and excerpts are JSON data under a fixed system prompt. Instructions are flagged. Complying output fails validation. Instructions in evidence give `hold_for_review`. |
| High impact | Results, security, allegations, scams and impersonation add a caveat. An uncertain high-impact answer gives `hold_for_review`. |
| Diagnostics kept apart | Codes, confidence, model and prompt version are only in `diagnostics`; tests check that none appear in `display_text` |

These are literal checks. They cannot prove an answer is correct or a translation
faithful. Negation and verdict word lists cover English and Pidgin only. The first
word of each sentence is not name-checked. `answer_reviewed_by_human` is always
`False`.

## Backend integration handoff

1. **Retrieval service** taking `RetrievalRequest`:
   - Search `scopes` only.
   - Return `QAEvidence` with the backend's own `evidence_id`, `kind` and `review_status`:
     - an approved-registry source is `official_source` / `approved_source`;
     - a published `ReportVersion` is `published_report` / `published` with the published `final_label`;
     - pending claims are `unreviewed_assessment` / `unreviewed` with no label. Their excerpt is never sent to the model or shown.
   - Also return `published_at`, `retrieved_at`, `superseded`, `claim_id` and `language`.
   - Never pass model-only labels as `report_label`.
2. **Storage and audit.** Persist `QuestionPlan`, the evidence IDs supplied, and `QAResponse` including diagnostics. Do not log question text where policy forbids.
3. **Display policy** is yours. `display_recommendation` is advice:
   - `hold_for_review` means a person decides;
   - `show_with_caveats` means show all caveats.
   - To explain diagnostic codes to a citizen, use
     `citizen_messages(codes, context="question_answer")`. Never use the default
     submission context, which promises human review.
4. **Configuration.** Use `create_gemini_qa_provider()`, which fails fast without configuration. Fixture providers are refused unless `allow_mock=True`, and they always carry a "test data" caveat and `diagnostics.mock=True`.
5. **Approval needed.** The fix for the unreviewed `verdict` in `GET /submissions/{id}/result` still stands; question answering must not read from it.

## Frontend and voice handoff

- **Reading order** is the `display` blocks: headline, clarifications, then each statement followed by its translation, then caveats, then sources.
  - Every block has a `lang` tag; use it on the element.
  - Use `role="alert"` only for `unavailable`. Everything else suits a polite live region.
  - Show each source's publisher, date and link. `report_finding` is plain wording, never the raw label.
- **Clarification** means showing the prompts and letting the user edit the original question. Never rewrite it for them.
- **Voice** (the design in `ai/voice-assistant-design`):

  | Voice contract | Question-answering field |
  |---|---|
  | `VoiceQuery.original_transcript` | `QuestionInput.text`, with `entered_by="voice"` |
  | `VoiceQuery.user_confirmed_transcript` | `transcript_confirmed` (unconfirmed gives a `confirm_transcript` clarification) |
  | Speech text | `QAResponse.display_text`, the same string as the screen |
  | `AnswerBasis` | Derived from `outcome` and source kinds: `official_procedure` or `published_report` sources, `under_review`, and `insufficient_evidence` as `no_evidence` |

  Speech synthesis should take `display_text` verbatim.

## Remaining blockers

1. The backend retrieval service does not exist yet.
2. Headlines, caveats and clarification prompts are English only. Hausa, Yoruba, Igbo and Pidgin wording needs native review. Translated statements appear under an English frame.
3. Hausa, Yoruba and Igbo negation is not checked literally; translation relies on the model's self-report plus protected spans.
4. No live Gemini run has been made for these prompts (no approved key in this checkout), and there is no quality evaluation set.
5. The unreviewed-verdict API exposure is still open in the backend.

## Backup provider

With `GROQ_API_KEY` set, a transient Gemini failure (rate limit, timeout, outage) on an
**English** question is retried once on Groq (`providers/groq.py`). The backup gets the same
prompts and approved evidence, and its output passes the same validation. It is never used
because Gemini abstained, refused or returned an invalid answer, and not for Hausa, Yoruba,
Igbo or Pidgin, where it has not been evaluated. Voice and translation have no backup.
`diagnostics.model_versions` shows `groq/<model>` whenever the backup replied.

Privacy: the question and the public evidence excerpts go to Groq (United States). Turn on
Zero Data Retention in the Groq console before setting the key.

## When every model is down

A plain question about how to vote can be answered without a model. If Gemini and the
backup both fail, `qa.py` searches with fixed English queries and shows the numbered
steps from an approved, current official page word for word (`source_steps.py`). No
other question is answered this way. Without such a page the outcome is `unavailable`.
The failure code stays in the diagnostics, and the log records `qa.answer.steps_without_ai`.
