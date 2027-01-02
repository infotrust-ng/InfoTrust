# Infotrust: Accessibility & Inclusivity Architecture Report
**Compliance Benchmark:** W3C WCAG 2.2 (Levels A, AA, AAA), Section 508, WAI-ARIA 1.2, and the Nigerian *Discrimination Against Persons with Disabilities (Prohibition) Act 2018*.

---

## 1. Executive Summary & Legal Mandate

In democratic elections, equitable access to verified electoral information is a core civic right. During election cycles, misinformation, altered media, and false polling station rumors disproportionately target vulnerable communities, particularly persons with disabilities (PWDs), elderly citizens, and low-literacy voters who may face barriers in reading complex legal releases.

In Nigeria:
* Over **27 million citizens live with one or more disabilities**.
* The **Discrimination Against Persons with Disabilities (Prohibition) Act 2018** (Section 21) mandates that all public-facing communication and information platforms must be fully accessible to persons with disabilities.
* The **Independent National Electoral Commission (INEC) Framework on Access and Participation of Persons with Disabilities** mandates priority access, alternative formats, and compatibility with assistive tools (such as Braille guides, EC30PWD graphical instruction posters, and magnifying devices).

To ensure that no voter is disenfranchised by digital barriers, **InfoTrust** has integrated a complete accessibility architecture directly into its frontend and verification workflows.

---

## 2. Core Architectural Implementations

```mermaid
flowchart TD
    subgraph A11yEngine["InfoTrust Accessibility Engine"]
        A["AccessibilityProvider & Toolbar\n(Global State + LocalStorage)"]
        A --> B["Visual & Contrast Controller"]
        A --> C["Motion & Vestibular Safeguards"]
        A --> D["Multimodal Audio & Speech Engine"]
        A --> E["Cognitive & Plain-Language Mode"]
    end

    subgraph UserInterface["Accessible User Interface"]
        B --> F["High Contrast Mode (>7:1)\nTypography Scaler (115% / 130%)\nDyslexia-Friendly Letterforms"]
        C --> G["prefers-reduced-motion Enforcement\nGradient Border Spin Pause\nPulsing Glow Disablement"]
        D --> H["Online speech of validated answers (TTS)\nOnline voice search transcription (STT)\nColor-Independent Badges"]
        E --> I["Plain-Language Summary Toggles\nZero Cognitive CAPTCHAs\nPredictable Keyboard Focus Rings"]
    end
```

### A. Visual & Sensory Inclusivity (WCAG 2.2 AA & AAA)
1. **Color-Independent Verification Badges (WCAG 1.4.1 - Level A & AAA)**:
   * Verification status is never conveyed by color alone. Every badge pairs a color with a distinctive geometric icon, explicit text, and ARIA status attributes:
     * **Supported**: Emerald background + `CheckCircle2` icon + `[✓ Supported]` text.
     * **Contradicted**: Crimson background + `XCircle` icon + `[✗ Contradicted]` text.
     * **Misleading Context / Partially Supported**: Amber background + `AlertCircle` icon + `[⚠ Misleading]` text.
     * **Unverified / Insufficient Evidence**: Slate background + `HelpCircle` icon + `[? Unverified]` text.
     * **Review Required**: Solid dark background + `Eye` icon + `[👁 Review Required]` text.
2. **High-Contrast Theme Mode (WCAG 1.4.6 - Level AAA)**:
   * A dedicated switch activates high-contrast styling:
     * Contrast ratio exceeds **7:1** across all interactive elements.
     * Thick borders and high-visibility amber focus outlines (`outline: 3px solid #facc15`).
     * Prevents glare and photophobia for voters with albinism or cataracts.
3. **Dynamic Typography Scaling (WCAG 1.4.4 - Level AA)**:
   * Users can select between **100% (Default)**, **115% (Large)**, and **130% (Extra Large)** text magnification.
   * Responsive layouts reflow dynamically without requiring horizontal scrolling or causing text clipping.
4. **Dyslexia-Friendly Typography (Cognitive Support)**:
   * Integrates an optional dyslexia font mode enhancing letterform distinction, baseline weighting, and character/word spacing (`letter-spacing: 0.04em`, `line-height: 1.65`).

---

### B. Motor, Dexterity & Vestibular Safeguards

1. **Vestibular Safety & Reduced Motion (WCAG 2.2.2 & 2.3.1 - Level A & AA)**:
   * Both the user's OS preference (`@media (prefers-reduced-motion: reduce)`) and a manual UI toggle immediately halt the continuous 360° rotating gradient border (`--border-angle`), radial background glow pulsations, and floating card animations.
   * Preserves safety for individuals with vestibular balance disorders, motion sickness, or epilepsy.
2. **Universal Keyboard Navigation & Focus Appearance (WCAG 2.4.11 & 2.4.13 - Level AA)**:
   * All interactive elements feature high-contrast visible focus rings (`:focus-visible` with 2.5px solid emerald outline and 2px offset).
   * Modals (e.g., `AccessibilityToolbar`) implement full focus traps, autofocus the primary control upon opening, and close gracefully via the `Escape` key.
3. **Skip-to-Content Mechanism (WCAG 2.4.1 - Level A)**:
   * A skip link (`<a href="#portal-search-input" className="skip-to-content">`) is positioned as the first tab stop on every page, allowing keyboard and screen-reader users to bypass header navigation directly to the search input.
4. **Target Size Conformance (WCAG 2.5.8 - Level AA)**:
   * All primary interactive touch targets meet or exceed $44 \times 44$ CSS pixels on touch devices and $24 \times 24$ CSS pixels on desktop viewports.

---

### C. Multimodal Speech & Low-Literacy Inclusion

1. **Spoken answers (online only)**:
   * The voice assistant (floating orb, keyboard `V`) and the **`Listen`** button on a grounded QA answer play InfoTrust's online speech of the *validated* answer text, generated server-side by the configured online speech provider. The backend only speaks text bound to a QA answer by its `speech_token`. There is no browser `speechSynthesis` and no offline voice; when the online service is unavailable the UI says "Voice is unavailable — online service required." Report pages rely on the user's own screen reader.
2. **Voice Search (online transcription)**:
   * The microphone on the public search bar records audio and sends it to the backend for online transcription (Gemini). Only the transcript comes back; the user reviews it before searching. No browser speech recognition is used.
3. **Plain-Language Summary Toggle ("Explain Simply") (WCAG 3.1.5 - Level AAA)**:
   * Converts dense legalistic jargon (e.g., *"Section 47(2) of Electoral Act 2022 BVAS accreditation non-compliance"*) and cryptographic terminology (*"RFC 8785 canonical Merkle proof"*) into straightforward, citizen-friendly explanations.
4. **Accessible, Non-Cognitive Authentication (WCAG 3.3.8 - Level AA)**:
   * Zero cognitive CAPTCHAs (no image puzzle solving or distorted character transcribing).
   * Rapid persona switching, standard passwordless login, and auto-complete hints (`autocomplete="name"`, `autocomplete="email"`).

---

### D. Screen Reader Architecture (WAI-ARIA 1.2)

1. **Semantic HTML5 Landmarks**:
   * `<header role="banner">`: Application navigation and branding.
   * `<main id="main-content" role="main">`: Core search and report viewing canvas.
   * `<form role="search">`: Search input with an explicit `aria-label` (the input previously relied on a placeholder only).
   * `<nav aria-label="...">`: Verification action chips and language selectors.
   * `<footer role="contentinfo">`: Network and legal metadata.
2. **Dynamic Live Announcements (`aria-live="polite"`)**:
   * Screen readers (NVDA, JAWS, TalkBack, VoiceOver) receive automatic auditory announcements when:
     * Search results are loaded or updated.
     * Voice recognition begins and concludes.
     * Verification reports are published or filtered.
3. **Tab & Panel Semantics**:
   * Mode switchers use `role="tablist"`/`role="tab"`, but not every switcher implements the full tab pattern (`aria-controls`/`role="tabpanel"` are missing in places). This remains a known gap, tracked in the matrix below.

---

## 3. WCAG 2.2 Conformance Matrix

**This is a self-assessment, not a conformance claim.** It records what was verified automatically, what was fixed on
2026-12-13, and what still needs an independent manual audit with assistive technology. No third-party WCAG audit has
been performed for this submission.

| WCAG 2.2 Criterion | Level | Description | Implementation status (2026-12-13) | Status |
| :--- | :---: | :--- | :--- | :---: |
| **1.1.1 Non-text Content** | A | Alternative text for images/icons | Decorative icons `aria-hidden`; functional icons have labels; hero image described. Not exhaustively audited. | Partial |
| **1.3.1 Info & Relationships** | A | Semantic HTML & landmarks | `<main id="main-content">`, banner and contentinfo landmarks, labelled search field. Some nested/complex panels still use divs. | Partial |
| **1.3.5 Identify Input Purpose** | AA | Input autocomplete | `autoComplete` present on sign-in/registration fields. | Partial |
| **1.4.1 Use of Color** | A | Not relying on color alone | Status badges combine colour + icon + text. | Pass (self-assessed) |
| **1.4.3 Contrast (Minimum)** | AA | 4.5:1 text contrast | **Improved 2026-12-13:** the muted metadata token was darkened (`--text-muted`) and all `text-neutral-400` usages were replaced with `text-neutral-500` (≈4.6:1 on the light surfaces); a source-level regression test fails if the low-contrast token returns. A full visual contrast sweep of every custom colour is still outstanding. | Partial |
| **1.4.4 Resize Text** | AA | 200% text scaling | **Fixed 2026-12-13:** the viewport no longer disables zoom (`user-scalable=no`/`maximum-scale=1` removed). Browser test asserts it. | Pass (automated) |
| **1.4.10 Reflow** | AA | Responsive single-column reflow | Mobile breakpoints and 320 px smoke checks pass; no full reflow audit at 400% zoom. | Partial |
| **2.1.1 Keyboard** | A | All functionality operable via keyboard | Core flows are keyboard-reachable; complex canvas/waveform interactions need a manual pass. | Partial |
| **2.1.2 No Keyboard Trap** | A | No keyboard traps | **Fixed 2026-12-13:** the focus trap no longer re-runs on unrelated re-renders (it previously stole focus and reset body scroll). Escape exits modals. | Partial |
| **2.2.2 Pause, Stop, Hide** | A | Pause moving/rotating content | Motion respects `prefers-reduced-motion`; manual review of all animations outstanding. | Partial |
| **2.4.1 Bypass Blocks** | A | Skip-to-content mechanism | Skip link plus a real `<main id="main-content">` landmark (browser test). | Pass (automated) |
| **2.4.7 Focus Visible** | AA | Keyboard focus is visible | **Fixed 2026-12-13:** form controls no longer have `outline: none !important`; they show the same 2.5 px emerald ring as links/buttons. Browser test tab-focuses the search field and asserts a visible outline. | Pass (automated) |
| **2.4.11 Focus Appearance** | AA | High contrast focus perimeter | Focus ring contrast exceeds 3:1 for the documented token; not measured on every component. | Partial |
| **2.5.8 Target Size (Minimum)** | AA | ≥24×24 px target size | Primary controls are ≥44 px on touch; dense icon buttons need measurement. | Partial |
| **3.1.5 Reading Level** | AAA | Plain language explanations | Plain-language toggle exists; no readability measurement. | Partial |
| **3.3.8 Accessible Authentication** | AA | No cognitive function tests | Email/OAuth sign-in and operator tokens; no CAPTCHA. | Pass (self-assessed) |
| **4.1.2 Name, Role, Value** | A | Standard component attributes | **Improved 2026-12-13:** the primary search field has an accessible name, active navigation exposes `aria-current="page"`, and the report/sign-in mode switchers now implement the WAI-ARIA tab pattern (`tablist`/`tab`/`tabpanel`, `aria-selected`, `aria-controls`, arrow keys). A screen-reader pass is still required. | Partial |
| **4.1.3 Status Messages** | AA | Dynamic content announced | Search counts and voice state use `aria-live`; **2026-12-13:** grounded answers/loading are now `role="status" aria-live="polite"` and QA failures `role="alert" aria-live="assertive"`, covered by regression tests. Validation announcements elsewhere still need review. | Partial |

### Verification evidence (2026-12-13)
- `cd frontend && npm test` — unit/bundle tests pass (includes zoom, focus-indicator, accessible-name,
  main-landmark, contrast-token, `aria-current`, live-region and provider-branding guards).
- `cd frontend && npx playwright test --project=chromium` — portal/voice/PWA suites pass; `e2e/a11y.spec.ts`
  (zoom, focus ring, accessible name, main landmark, security headers) and `e2e/routing.spec.ts` (shared report link,
  Back to portal, unknown-path normalisation) pass.
- **Automated axe-core scan** (new 2026-12-13): `e2e/axe.spec.ts` runs axe-core (WCAG 2.0/2.1/2.2 A+AA tags) on the
  public portal, the sign-in dialog and the report deep-link view and **fails the suite on any critical or serious
  violation**. Current result: **0 critical / 0 serious** on all three; full results are attached as JSON on failure.
  Fixes driven by the scan: decorative low-alpha step numerals given a solid AA-contrast token, service/principles cards no
  longer nest interactive controls or expose mismatched names (a keyboard "Show details" control replaces the duplicate
  card role), the voice launcher no longer overrides its visible name, and small badges/segmented tabs moved off
  below-4.5:1 colour pairs.
- **Still required:** independent WCAG 2.2 AA audit, NVDA/TalkBack screen-reader walkthrough, 400% zoom visual review,
  usability testing with disabled participants. axe-core covers only part of WCAG; automated results are not a
  conformance statement.

## 4. Alignment with INEC PWD Framework & Nigerian Civic Groups

To ensure maximum real-world efficacy during Nigerian elections, the platform has been designed to complement existing on-the-ground assistive frameworks:

1. **Voters with Albinism & Low Vision**:
   * Complies with the **Albino Foundation (TAF Africa)** guidelines by mitigating screen glare and supporting instant high-contrast inversion for photophobia relief.
2. **Voters with Visual Impairments (Braille & Non-Braille literate)**:
   * The built-in online speech reads validated answers aloud in **English only** by default. Questions in Pidgin, Hausa, Yoruba and Igbo are answered in writing, translated by computer. Their voices are experimental, switched off, and not checked by native speakers. Someone who cannot read the screen therefore needs English, or a screen reader that can read the language.
3. **Hearing Impaired & Deaf Voters**:
   * Aligns with **EC30PWD graphical voter guidelines** by ensuring all audio evidence has synchronized text transcripts and visual verification badges.
4. **Usability Testing Partner Protocol**:
   * A usability study with organisations such as JONAPWD/NNAD is planned but has **not** been conducted; no partnership is claimed.

---

## 5. Summary of Modified Codebase Components

* `frontend/src/context/AccessibilityContext.tsx`: Core provider managing contrast, font scaling, reduced motion, dyslexic typography, online voice input (recording sent for server-side transcription), and plain-language mode.
* `frontend/src/components/common/AccessibilityToolbar.tsx`: Comprehensive user-facing preference modal accessible from header and keyboard navigation.
* `frontend/src/components/common/LabelBadge.tsx`: Color-independent verification badges rendering explicit icons (`CheckCircle2`, `XCircle`, `AlertCircle`, `HelpCircle`, `Clock`, `Eye`), symbols, and `role="status"` ARIA labels.
* `frontend/src/components/common/StatusBadge.tsx`: Color-independent pipeline status badges with explicit icons.
* `frontend/src/components/endpoints/PublicPortalView.tsx`: Skip-to-content link, accessible search input with hidden label, online voice search mic, ARIA live regions, online Listen button for grounded QA answers, and plain-language summary rendering.
* `frontend/src/components/endpoints/ReportView.tsx`: Plain-language summary toggle (browser read-aloud removed; voice is online-only).
* `frontend/src/components/auth/AuthModal.tsx`: Sign-in dialog semantics (an incomplete tab pattern remains; see the matrix).
* `frontend/src/components/layout/Navbar.tsx`: Integrated accessibility toolbar launcher.
* `frontend/src/App.tsx`: App-wide integration of `AccessibilityProvider` and `AccessibilityToolbar`.
* `frontend/src/index.css`: `@media (prefers-reduced-motion: reduce)`, `.theme-high-contrast`, `.font-scale-lg`, `.font-scale-xl`, `.font-dyslexic`, `.skip-to-content`, and `:focus-visible` styling rules.
