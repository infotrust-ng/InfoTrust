# Authentication and accounts

Status: implemented; Supabase paths covered by unit tests with a mocked API.
A **live** Supabase project was not available in this environment, so the first
real sign-up/sign-in must be checked on the deployment that holds the project.

## 1. The model

InfoTrust never stores passwords and never issues production tokens itself.
It is a **JWT verifier**:

```
                   ┌──────────────────────────────┐
 browser  ────────►│ identity provider (Supabase) │  sign-up / sign-in / refresh
                   └──────────────┬───────────────┘
                                  │ access token (JWT, RS256/ES256)
                                  ▼
                        Authorization: Bearer …
                                  │
                   ┌──────────────▼───────────────┐
                   │ FastAPI current_principal    │  verify signature via JWKS,
                   │ decode_access_token          │  exp/sub/aud/iss, role claim
                   └──────────────┬───────────────┘
                                  ▼
                 Principal(subject=<sub>, role=public_user|reviewer|admin)
                                  │
                                  ▼
                 users row (implicit projection, status checks)
```

- The **token** decides identity and role. The `users` table is a local
  projection used for ownership, reviewer attribution and notifications; it is
  created on the account's first authenticated write.
- The API enforces `exp`, `sub`, `aud` and `iss` (JWKS path). Production refuses
  dev auth and mock mode.
- `role` values are a closed set. Supabase's `authenticated` database role means
  **`public_user`**; an unknown role is rejected with 401.

## 2. Modes

| Deployment | Sign-in | Registration |
|---|---|---|
| Supabase configured (`VITE_SUPABASE_*` + API JWKS) | Email + password in the Auth dialog; refresh token renews the session before expiry | Real: `signUp` creates the account; if the project requires email confirmation the UI asks the citizen to confirm before signing in |
| Development (`ENABLE_DEV_AUTH=true`) | Server-issued 1-hour demo token for a chosen subject, or the demo citizen | Not a real account (no row until the first write) |
| Production without an identity provider | Operator-issued reviewer/admin token, pasted into the dialog | None; accounts must be created in the identity provider |

The UI only offers a mode the deployment reports: `GET /auth/config` returns
`dev_auth_enabled`, `jwks_configured` and `external_auth_ready`. The Supabase form
requires both a build-time project and an API that verifies Supabase JWTs
(`JWT_AUDIENCE=authenticated`).

## 3. Supabase setup

### Backend (Render)

```
APP_ENV=production
ENABLE_DEV_AUTH=false
JWT_JWKS_URL=https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json
JWT_ISSUER=https://<project-ref>.supabase.co/auth/v1
JWT_AUDIENCE=authenticated
```

The JWKS client is cached process-wide per URL (300 s lifespan), so token
verification does not fetch the keys on every request.

### Frontend (Vercel)

```
VITE_API_URL=https://api.infotrust.ng
VITE_SUPABASE_URL=https://<project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<publishable key sb_publishable_… or legacy anon key>
```

Where to get the two values: Supabase Dashboard → your project → **Connect**
(or **Settings → API Keys**) → copy the **Project URL** and the **publishable
key**. Projects created before the new key system can still use the legacy
`anon` key from the same page. `VITE_SUPABASE_PUBLISHABLE_KEY` is accepted as an
alias and takes precedence. The `apikey` header carries this value; no secret or
service-role key is used anywhere in this project.

The publishable key is public by design; it is not a service-role key. Never put
the Supabase **secret/service-role** key in the frontend.

Confirmation emails are sent by Supabase. Point the project's **Site URL** at
production, allow the deployed origins as redirect URLs, and configure custom SMTP
for an InfoTrust sender: see [EMAIL.md](EMAIL.md). Sign-up now passes
`redirect_to=<current origin>`, and the app consumes the returned session hash.

### Reviewer/admin roles from Supabase

Supabase access tokens carry `role: "authenticated"`, which maps to
`public_user`. To grant a real role, add a **custom claim** named `app_role` in a
Supabase auth hook (server-side, signed by Supabase):

```json
{ "app_role": "reviewer" }
```

With an external JWKS provider configured, the API now ignores the provider's `role`/database-role claim entirely:
**only `app_role` can grant reviewer/admin**, and Supabase's ordinary `authenticated` role maps to `public_user`. An IdP
that allows custom `role` claims therefore cannot escalate an account by accident; grant privileges only through the
namespaced `app_role` claim. The API still rejects any value outside
`public_user | reviewer | admin`. Do not source this claim from user-editable
metadata.

## 4. Token handling in the browser

- Access and refresh tokens are stored in `localStorage`
  (`election_auth_token`, `election_refresh_token`). This is the usual SPA
  trade-off: XSS can read them, so scripts must stay trusted and no third-party
  script should be added without review. No CSP is configured yet.
- An expired access token is refreshed automatically up to 90 s before expiry
  (checked every 30 s); identity validation (`/auth/me`) also refreshes once on a
  401. Individual data requests are not retried automatically — the refreshed
  token is used by subsequent calls, and a failed refresh ends the session
  honestly.
- Operator-issued tokens are not refreshable; they are accepted only after
  `GET /auth/me` confirms them.
- Logout clears both tokens locally and calls Supabase logout best-effort.
- The Supabase project's allowed origins/site URL must include the deployed
  origin (`https://infotrust.ng` and the Vercel previews) or the browser's auth
  requests will be blocked by CORS.

## 5. Account status and rate limits

- A `users` row with `status != "active"` is blocked even while its token is
  still valid:
  - submissions and source administration fail with 403;
  - reviewer reads and decisions fail with 403 (`active_reviewer` dependency);
  - notification preferences already failed closed.
- `POST /auth/dev-token` and `GET /auth/me` are rate-limited per client
  (`RATE_LIMIT_AUTH_PER_MINUTE`, default 30/min). Rate-limit errors now use the
  stable `RATE_LIMITED` code instead of the generic `HTTP_ERROR`.
- JWT keys are cached; `/auth/me` does not trigger a JWKS fetch per request.

## 6. What is not implemented

- **Magic links / OAuth providers** in the UI. Password sign-in/sign-up is
  implemented against Supabase; magic links would need the redirect-token
  handling added (the REST endpoint `/auth/v1/otp` exists).
- **Server-side account provisioning** (a `POST /auth/register`). Supabase owns
  the credential store; InfoTrust creates its local projection on first write.
- **Token revocation beyond account status.** Removing a reviewer requires
  revoking the IdP session or the custom claim; the local status check is an
  immediate, additional stop.
