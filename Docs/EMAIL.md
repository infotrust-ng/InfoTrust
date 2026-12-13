# Auth email: confirmation links and branding

Two separate controls:

1. **Where the link goes** — Supabase Authentication → **URL Configuration**.
2. **Who the email appears to come from** — Supabase Authentication → **SMTP
   Settings** (sender identity), plus **Emails** (subject/body).

A template alone cannot change the sender. With Supabase’s built-in mailer, mail
comes from a Supabase address and carries Supabase branding; a verified custom
SMTP domain is what makes it come from InfoTrust.

## 1. Fix the localhost confirmation link

The link was `http://localhost:…` because a new Supabase project’s **Site URL**
defaults to localhost, and the sign-up request did not ask for a different
redirect.

### Supabase dashboard

**Authentication → URL Configuration**

- **Site URL:** `https://infotrust.ng`
- **Redirect URLs** (one per line):
  ```
  https://infotrust.ng/**
  https://www.infotrust.ng/**
  https://*.vercel.app/**
  http://localhost:5173/**
  ```

The wildcard for Vercel previews is optional but convenient. Any URL not on this
list is replaced by the Site URL — which is exactly how a production email ended
up pointing at localhost.

### Application behaviour

Sign-up now sends `redirect_to=<current origin>` (`frontend/src/services/supabaseAuth.ts`),
so:

- production returns to `https://infotrust.ng/…`,
- local development returns to `http://localhost:5173/…` (still needs to be in the
  allow list).

On return, `ApiContext` reads the Supabase implicit-flow tokens from the URL hash
(`#access_token=…&refresh_token=…`), verifies the session with `GET /auth/me`,
signs the citizen in, and **removes the hash from the address bar** so tokens are
not left in history. An expired/invalid link shows a readable notice in the auth
dialog instead of failing silently.

A confirmation link is single-use and expires. If it is opened on a different
device/browser from the one that registered, the session is created there; the
original device can simply sign in with the email and password.

## 2. Make it come from InfoTrust

### Custom SMTP (required for the sender name/address)

**Supabase → Authentication → SMTP Settings** (older dashboards: Project Settings
→ Auth → SMTP Settings) → enable custom SMTP:

| Field | Value |
|---|---|
| Host | your provider’s SMTP host (e.g. `smtp.resend.com`, `smtp.sendgrid.net`, `smtp.postmarkapp.com`) |
| Port | `465` (SSL) or `587` (STARTTLS), per provider |
| Username | provider SMTP user |
| Password | provider SMTP key/API key |
| Sender email | `no-reply@infotrust.ng` |
| Sender name | `InfoTrust` |

Then verify the sending domain with the provider (SPF + DKIM, usually two or
three DNS records) and use **Send test email** in Supabase. Without verified DNS,
mail is marked spam or rejected even though Supabase accepts the settings.

Supabase’s built-in mailer has a very low rate limit and cannot use your domain;
custom SMTP is required for real users, not just for branding.

### Branded templates

**Authentication → Emails → Confirm signup** (and, if used, Magic Link, Reset
Password, Change Email). Keep Go-template variables unchanged:

- `{{ .ConfirmationURL }}` — the single-use link (do not replace with `{{ .SiteURL }}`)
- `{{ .Email }}` — the address being confirmed
- `{{ .SiteURL }}` — the project Site URL

**Subject**

```
Confirm your InfoTrust account
```

**Body (HTML)**

```html
<div style="margin:0;padding:0;background:#f6f7f5;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#111827">
  <div style="max-width:560px;margin:0 auto;padding:32px 20px">
    <div style="text-align:center;margin-bottom:22px">
      <div style="font-size:22px;font-weight:800;letter-spacing:-0.02em;color:#065f46">infoTrust</div>
      <div style="font-size:11px;color:#6b7280;letter-spacing:.08em;text-transform:uppercase;margin-top:4px">
        Nigerian election verification
      </div>
    </div>
    <div style="background:#ffffff;border:1px solid #e5e7eb;border-radius:16px;padding:28px 24px">
      <h1 style="font-size:18px;line-height:1.35;margin:0 0 12px;color:#111827">Confirm your InfoTrust account</h1>
      <p style="font-size:14px;line-height:1.6;color:#374151;margin:0 0 8px">Hello,</p>
      <p style="font-size:14px;line-height:1.6;color:#374151;margin:0 0 16px">
        Confirm <strong>{{ .Email }}</strong> so you can submit claims and follow their review.
      </p>
      <p style="text-align:center;margin:24px 0">
        <a href="{{ .ConfirmationURL }}"
           style="display:inline-block;background:#047857;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;padding:12px 22px;border-radius:10px">
          Confirm email
        </a>
      </p>
      <p style="font-size:12px;line-height:1.6;color:#6b7280;margin:0 0 8px">
        If the button does not work, copy this link into your browser:
      </p>
      <p style="font-size:12px;line-height:1.6;margin:0 0 16px;word-break:break-all">
        <a href="{{ .ConfirmationURL }}" style="color:#047857">{{ .ConfirmationURL }}</a>
      </p>
      <p style="font-size:12px;line-height:1.6;color:#6b7280;margin:0">
        This link expires. If you did not create an InfoTrust account, you can ignore this email.
      </p>
    </div>
    <p style="font-size:11px;line-height:1.5;color:#9ca3af;text-align:center;margin-top:18px">
      InfoTrust · infotrust.ng · automated security email
    </p>
  </div>
</div>
```

Notes:

- Use a **text wordmark** (as above) or a hosted PNG; many email clients block or
  strip SVG and external images, so the text version is safest.
- Never put the confirmation token anywhere except the button/link.
- The same styling can be reused for “Reset password” with copy like “Choose a new
  password” and for “Magic link” with “Sign in to InfoTrust”.
- After changing templates, send a real test to Gmail and a phone client, and
  check the sender name, subject and link host.

## 3. Checklist

- [ ] Site URL is `https://infotrust.ng` (not localhost)
- [ ] Production, www, Vercel previews and localhost:5173 are in Redirect URLs
- [ ] Custom SMTP enabled with `no-reply@infotrust.ng` / `InfoTrust`
- [ ] Domain SPF + DKIM verified; Supabase test email received
- [ ] Confirm-signup template updated; test link opens the production host
- [ ] Clicking the link signs the citizen in and the URL hash disappears
- [ ] Expired link shows the in-app notice, not a blank page

Related: [AUTH.md](AUTH.md) for the account/role model, [DEPLOYMENT.md](DEPLOYMENT.md)
for the rest of the deployment.
