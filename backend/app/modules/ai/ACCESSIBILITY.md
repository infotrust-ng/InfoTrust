# AI accessibility support

Status: 2026-11-18, branch `ai/accessibility-hardening` (from `origin/main` `b2f8c97`).
Follows the AI-owned items in the accessibility audit (`ACCESSIBILITY_AUDIT.md`, branch
`ai/accessibility-audit`). Nothing here changes a shared API contract, the backend,
or the frontend. No speech-to-text or text-to-speech service was added.

## What changed

| Change | File |
|---|---|
| Reviewer summary lists high-impact topics in sorted order. Same input, same sentence, under any `PYTHONHASHSEED`. Wording and facts unchanged. | `handoff.py` |
| Plain-English citizen message catalogue covering every reason, error and flag code the AI module emits. | `accessibility.py`, `accessibility_messages.en.json` |
| Proposed typed accessibility metadata (`AccessibleText`, `AccessibleTranslationView`). Not wired into any shared contract. | `accessibility.py` |
| Five synthetic Hausa and Igbo extraction fixtures (3 `ha`, 2 `ig`, one of them mixed `ha`/`en`), all `native_reviewed: false`. | `evaluation/fixtures/extraction.json` |
| Tests | `tests/test_accessibility.py`, `tests/test_extraction_hausa_igbo.py` |

## Two audiences, kept apart

| For reviewers and the backend (unchanged) | For citizens (new) |
|---|---|
| `review_reasons`, `ReviewEscalationReason`, error codes, `TranslationFailure.code` | `CitizenMessage.text` |
| `confidence`, language codes, topic slugs | No codes, scores, percentages or language codes. `CitizenMessage` rejects them at construction. |
| `escalation_summary`: English diagnostic text that can say "confidence: 0.62" | `messages_for_escalation()` ignores `escalation_summary` entirely |

Unknown codes map to the general review message (`review_pending`), so a new internal
code can never be shown raw. A test scans the module source for every literal reason
and error code and fails if one has no message.

## Using the catalogue

Backend (Python):

```python
from app.modules.ai.accessibility import messages_for_triage, messages_for_translation

messages = messages_for_triage(triage_result)        # list[CitizenMessage]
[m.model_dump() for m in messages]
# {"catalogue_version": "citizen-messages-1.1", "key": "high_impact",
#  "category": "status", "language": "en", "text": "This is about a serious ..."}
```

### Message contexts

The same code can mean different things to a citizen depending on where they are, so
resolution takes a context. The default is `submission`, so existing calls are unchanged.

| Context | Used for | Unknown code falls back to | Review message always added |
|---|---|---|---|
| `submission` (default) | Triage, translation and assessment of a submitted message; a person always reviews it | `review_pending` | Yes |
| `question_answer` | Grounded question answering; no reviewer, no submission | `answer_limited` | No |
| `voice` | Voice input (design only); unclear transcripts go back to the user | `answer_unavailable` | No |

```python
citizen_messages(response.diagnostics.codes, context="question_answer")
citizen_message("low_transcription_confidence", context="voice")
```

Question-answering and voice messages never promise human review or mention a saved
submission; a test enforces this. For question answering, `QAResponse.display` remains the
primary text. These messages only explain diagnostic codes.

Every code is declared in a typed registry next to the code that emits it. Tests check
two things: every registered code has an explicit message in its context, and a source
scan finds no literal code missing from a registry. The registries are
`GEMINI_ERROR_CODES`, `LANGUAGE_REVIEW_REASONS`, `LANGUAGE_ERROR_CODES`, `JEV_ERROR_CODES`,
`JEV_FALLBACK_CODES`, `QA_PROVIDER_CODES`, `QA_VALIDATION_ERRORS`, `QA_VALIDATION_NOTES`,
`QA_PIPELINE_CODES`, `GROUNDING_CODES`, `VOICE_SAFETY_CODES` and the `ClarificationReason`
literal.

Frontend: `accessibility_messages.en.json` has these keys:
- `messages`: key → category and text;
- `codes`: code → key, for the submission context;
- `translation_status`: status → key;
- `fallback`;
- `contexts`: each context's `codes`, `fallback`, `always` and `prefixes`.

A test keeps it identical to the Python catalogue.

- `category: "error"` is suitable for `role="alert"`. `status` and `notice` are suitable for
  `role="status"` / `aria-live="polite"`.
- Messages come back deduplicated and in a fixed priority order. In the `submission`
  context `review_pending` is always last and always present, because every submission
  requires human review. Other contexts add nothing.
- These messages describe review state. They are not verdicts and must not be shown
  as one.
- Hausa, Yoruba, Igbo and Pidgin versions need native-speaker wording. Do not
  machine-translate them. When written, add `accessibility_messages.<lang>.json` with the
  same keys.

## Proposal: accessibility metadata (needs backend approval)

`AccessibleText` describes one piece of text for assistive technology:

```json
{
  "schema_version": "accessible-text-0.1",
  "role": "translation",
  "text": "Amina ta ce ba a sanar da sakamakon ba.",
  "lang": "ha",
  "languages": ["ha"],
  "mixed_language": false,
  "language_certain": true,
  "machine_translated": true,
  "translated_from": "en",
  "requires_human_review": true
}
```

- `lang` is a BCP 47 tag that can go straight into an HTML `lang` attribute. It is
  `und` whenever the language estimate is uncertain (confidence below 0.8, flagged
  uncertain, or undetermined). A screen reader then uses its default voice instead of
  mispronouncing a wrong guess.
- No confidence score is carried.
- `role` and `machine_translated` let the page label "Original" and "Translation".
- `AccessibleTranslationView` always has the original, has a translation only when one
  was produced and differs from the original, and includes the citizen messages.

Builders: `accessible_original(TriageResult | LanguageResult)` and
`accessible_translation(TranslationResult)`.

To adopt this, the backend would add these objects, or just `lang` plus `role`, to the
public report and the submission result. That is a shared-contract change and needs
backend approval.

## Known limits

- Extraction checks selected written negation cues in five languages. An omitted
  Hausa frame or Standard Igbo marked verb can trigger a context-loss failure.
  Modality and attribution checks retain their English/Pidgin scope. Native
  evaluation of negation scope, dialects, and translation accuracy is pending.
- All fixtures are synthetic and not native-reviewed. Tests check contracts, not
  language quality or readability.
- No audio path exists. A transcript can be submitted as text, but nothing marks it
  as a transcript.
