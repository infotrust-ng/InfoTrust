# Electoral Verification & Early-Warning Platform — Frontend

A comprehensive, evidence-first Web UI built for the **Electoral Information, Verification and Early-Warning Platform** (Nigerian Elections 2026).

This frontend provides a complete user interface for **all backend API endpoints**, without shortcuts or omissions.

---

## 🚀 Quick Start

From the `frontend/` directory:

```bash
# Install dependencies
npm install

# Start the Vite development server with HMR and API proxy
npm run dev
```

The application runs at **`http://localhost:5173`**.

To create a production build:
```bash
npm run build
npm run preview
```

---

## 🔌 API Endpoint Coverage

Every single FastAPI backend endpoint defined under `backend/app/api/v1/` and `app/main.py` has a dedicated interactive UI:

| Tag | Method | Endpoint | Dedicated UI Component | Features |
|---|---|---|---|---|
| **Health** | `GET` | `/api/v1/health/live` | `HealthView` | Process liveness probe, latency tracking, X-Request-ID |
| **Health** | `GET` | `/api/v1/health/ready` | `HealthView` | PostgreSQL database readiness probe (`SELECT 1`) |
| **Metrics**| `GET` | `/metrics` | `HealthView` | Prometheus telemetry metrics inspector & counters |
| **Auth** | `POST`| `/api/v1/auth/dev-token` | `AuthView` | Development JWT Bearer token generator (public_user, reviewer, admin) |
| **Auth** | `GET` | `/api/v1/auth/me` | `AuthView` | Principal identity inspector & active persona switcher |
| **Feed** | `GET` | `/api/v1/feed` | `FeedView` | Incremental verified reports feed, cursor pagination, topic & location filters, 30-min PWA offline cache |
| **Reports** | `GET` | `/api/v1/reports/{id}` | `ReportView` | Detailed report with 8 verification labels, approved evidence items, uncertainty analysis, canonical hash |
| **Reports** | `GET` | `/api/v1/reports/{id}/versions` | `ReportView` | Immutable version history timeline, change reasons, previous version comparisons |
| **Reports** | `POST`| `/api/v1/reports/{id}/publish` | `ReviewView` | Controlled publication creating immutable version & canonical SHA-256 fingerprint |
| **Submissions** | `POST`| `/api/v1/submissions` | `SubmissionsView` | Submit Text, URL, Image, or PDF (up to 20MB) with `Idempotency-Key` and base64 encoding |
| **Submissions** | `GET` | `/api/v1/submissions/{id}` | `SubmissionsView` | 5-stage async pipeline tracker (`received` &rarr; `validating` &rarr; `queued` &rarr; `processing` &rarr; `awaiting_review` &rarr; `completed`), presigned 300s download link |
| **Submissions** | `GET` | `/api/v1/submissions/{id}/result` | `SubmissionsView` | Stable polling endpoint for verification results |
| **Sources** | `GET` | `/api/v1/sources` | `SourcesView` | Public directory of approved trusted electoral sources |
| **Sources** | `GET` | `/api/v1/admin/sources` | `SourcesView` | Admin registry of all sources including disabled and pending legal review |
| **Sources** | `POST`| `/api/v1/admin/sources` | `SourcesView` | Register source with domain constraints, crawl interval, rate limits, robots/terms compliance |
| **Sources** | `POST`| `/api/v1/admin/sources/seed` | `SourcesView` | One-click button to seed starter Nigerian electoral sources (INEC, Premium Times, TheCable, CDD West Africa, YIAGA Africa) |
| **Sources** | `GET` | `/api/v1/admin/sources/{id}` | `SourcesView` | Detailed source configuration & crawl stats inspector |
| **Sources** | `PATCH`| `/api/v1/admin/sources/{id}` | `SourcesView` | Update allowed domains, intervals, rate limits, and enable/disable state |
| **Sources** | `DELETE`| `/api/v1/admin/sources/{id}` | `SourcesView` | Soft-delete / disable approved source |
| **Sources** | `POST`| `/api/v1/admin/sources/{id}/crawl` | `SourcesView` | Trigger controlled Scrapy crawl worker task (`202 Accepted`) |
| **Review** | `GET` | `/api/v1/review/queue` | `ReviewView` | Pending claim queue for human fact-checkers |
| **Review** | `GET` | `/api/v1/review/claims/{id}` | `ReviewView` | Claim detail with candidate statements, model assessments, and retrieved evidence |
| **Review** | `POST`| `/api/v1/review/assessments/{id}/decision` | `ReviewView` | Approve, Reject, or Request Changes with required audit reason |
| **Review** | `POST`| `/api/v1/review/claims/{id}/corrections` | `ReviewView` | Propose correction creating a new version in the review cycle |
| **Notifications** | `GET` | `/api/v1/notifications` | `NotificationsView` | User in-app notification delivery history linked to published reports |
| **Preferences** | `PUT` | `/api/v1/preferences/notifications` | `NotificationsView` | Upsert topic subscriptions and geographic state scopes |
| **Explorer** | `ALL` | Full API Runner | `ApiExplorerView` | Interactive console to test every endpoint with custom headers, query params, and payloads |
| **Demo Lab** | `ALL` | Section 16 Story | `LiveDemoView` | 7-step interactive demonstration matching the Product Brief requirements |

---

## 🛡️ Special Features

### 1. Dual Execution Modes: Live Backend vs. Mock / Demo Mode
- **Live API Mode**: Connects directly to the FastAPI backend through Vite proxy (`/api` &rarr; `http://localhost:8000`), automatically injecting `Authorization: Bearer <token>` and `Idempotency-Key` headers.
- **Mock / Demo Mode**: Fully functional offline/demo simulation pre-populated with realistic Nigerian electoral datasets (INEC circulars, BVAS claims, voter registration guidelines). Every action mutates state and recalculates SHA-256 digests in real-time.

### 2. Cryptographic Tamper Verification Sandbox
Implements Section 11 & Section 16 of the Product Requirements Document:
- Computes SHA-256 over canonical UTF-8 JSON bytes (`sort_keys=True, separators=(",", ":")`).
- Features a **"Simulate Malicious Tampering"** button that alters 1 character in the report payload.
- Immediately demonstrates cryptographic failure: the recalculated hash diverges from the ledger-anchored fingerprint, triggering an alert banner!

### 3. Role-Based Access Control (RBAC) Quick Switcher
Easily switch between test personas directly in the navigation bar:
- **Public Citizen** (`citizen-kemi@lagos.ng`, role: `public_user`)
- **Fact-Check Reviewer** (`reviewer-amina@elections.ng`, role: `reviewer`)
- **Platform Administrator** (`admin-chidi@inecnigeria.org`, role: `admin`)

### 4. 30-Minute PWA Offline Cache
Complies with `BACKEND.md` §1 offline target:
- Previously synchronized feed items and report payloads are stored in `localStorage`.
- Real-time online/offline network detection displays an offline indicator while keeping previously loaded reports readable.

---

## 📁 Architecture

```
frontend/src/
├── types/
│   └── api.ts                   # Complete TypeScript schemas matching Pydantic backend models
├── services/
│   ├── api.ts                   # ApiClient HTTP service wrapper for all 18+ endpoints
│   ├── crypto.ts                # Canonical JSON serializer and SHA-256 web crypto engine
│   └── mockData.ts              # Nigerian electoral seed data and test case presets
├── context/
│   └── ApiContext.tsx           # Global state, auth, live/mock mode switcher, and actions
├── components/
│   ├── layout/
│   │   ├── Navbar.tsx           # Health pill, mode switcher, persona dropdown, online status
│   │   ├── Sidebar.tsx          # Grouped navigation across all endpoint domains
│   │   └── Footer.tsx           # Guiding principles and statutory disclosures
│   ├── common/
│   │   ├── LabelBadge.tsx       # 8 verification labels with colors and tooltips
│   │   ├── StatusBadge.tsx      # Submission & crawl state machine badges
│   │   ├── EndpointPill.tsx     # HTTP method & path tags (e.g., POST /api/v1/submissions)
│   │   └── CodeBlock.tsx        # Syntax-highlighted JSON viewer with copy functionality
│   └── endpoints/
│       ├── FeedView.tsx         # Incremental public feed (GET /api/v1/feed)
│       ├── ReportView.tsx       # Report inspector & tamper sandbox (GET /api/v1/reports/{id})
│       ├── SubmissionsView.tsx  # Ingestion studio & tracker (POST /submissions, GET /{id})
│       ├── ReviewView.tsx       # Reviewer workspace & publication gate (/review/*, /publish)
│       ├── SourcesView.tsx      # Source directory & crawler admin (/sources, /admin/sources/*)
│       ├── NotificationsView.tsx# Delivery history & preferences (/notifications, /preferences)
│       ├── AuthView.tsx         # Dev token generator & identity tokens (/auth/*)
│       ├── HealthView.tsx       # Probes & Prometheus metrics (/health/*, /metrics)
│       ├── LiveDemoView.tsx     # 7-step Section 16 demonstration story
│       └── ApiExplorerView.tsx  # Interactive API console for all endpoints
├── App.tsx                      # Main layout and tab routing
├── main.tsx                     # React root mount
└── index.css                    # Tailwind CSS v4 styling & custom scrollbars
```

### M3 wake word

Enable **Start when I say “InfoTrust”** in the accessibility menu. The browser loads
the local model and listens for the full name. The search-field mic (Talk) also
starts a turn directly. Local speech recognition handles spoken commands and acts
as the wake fallback during model startup or failure. Typing remains available.

The v2 classifier, `infotrust.onnx`, was trained on 60 real utterances of “InfoTrust”.
The original 11 speakers contributed one each, and 36 new recordings supplied 49 more.
The detector uses 16 kHz mono audio and scores a frame every 80 ms. The recommended
defaults are `VITE_WAKE_THRESHOLD=0.8`, `VITE_WAKE_PATIENCE=3` (three consecutive
scores above threshold), and `VITE_WAKE_COOLDOWN_MS=2000` (a 2-second cool-down).
To override them, set the values in `.env.local` before starting Vite or building.
The three models are served from `public/`. The two
feature models are from [openWakeWord v0.5.1](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1).

Each v2 recording batch was left out of training when testing detection on that batch.
False wakes were measured separately on a 130-minute stream of synthetic speech,
silence, and noise.

| Model | Threshold | Patience | Wakes detected | False wakes per hour |
| --- | ---: | ---: | ---: | ---: |
| **v2 (recommended)** | **0.8** | **3** | **73%** | **0.9** |
| v2 | 0.7 | 3 | 76% | 2.3 |
| v2 | 0.9 | 3 | 66% | 0.5 |
| v1 (new voices) | 0.8 | 3 | 53% | 2.8 |

The false-wake rate in real Nigerian conversation remains unmeasured. Use the Talk
button as backup for demos. At the recommended settings, v2 still falls short of
the launch targets of under 5% missed wakes and under 0.5 false wakes per hour.
