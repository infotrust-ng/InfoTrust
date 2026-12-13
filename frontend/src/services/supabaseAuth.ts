/**
 * Supabase Auth (GoTrue) REST client for the browser.
 *
 * The deployment already verifies Supabase access tokens against the project's
 * JWKS; this module supplies the missing half: creating an account and signing
 * in. It deliberately uses plain `fetch` instead of pulling the Supabase SDK in,
 * so the auth surface is small, auditable and testable without a live project.
 *
 * Configuration (build-time Vite variables):
 *   VITE_SUPABASE_URL       e.g. https://abcdefgh.supabase.co
 *   VITE_SUPABASE_ANON_KEY  the project's public anon key (safe in the bundle)
 *
 * When they are absent the auth UI falls back to operator-issued tokens and the
 * dev persona flow. Nothing here runs unless it is configured.
 */

export interface ExternalSession {
  access_token: string;
  refresh_token: string | null;
  expires_in: number | null;
  user_id: string | null;
  email: string | null;
}

export interface SignUpOutcome {
  /** Present when the project does not require email confirmation. */
  session: ExternalSession | null;
  /** True when Supabase created the user but expects an email confirmation. */
  needsConfirmation: boolean;
}

export class ExternalAuthError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = 'ExternalAuthError';
    this.code = code;
    this.status = status;
  }
}

interface Env {
  VITE_SUPABASE_URL?: string;
  /** Publishable key (sb_publishable_…) or a legacy anon key. */
  VITE_SUPABASE_ANON_KEY?: string;
  /** Preferred name for new projects; used before VITE_SUPABASE_ANON_KEY. */
  VITE_SUPABASE_PUBLISHABLE_KEY?: string;
}

function env(): Env {
  try {
    return ((import.meta as unknown as { env?: Env }).env ?? {}) as Env;
  } catch {
    return {};
  }
}

export interface SupabaseConfig {
  url: string;
  anonKey: string;
}

// Test seam: `import.meta.env` does not exist under the Node test runner, so
// tests (and only tests) can inject a project configuration here.
let testConfig: SupabaseConfig | null | undefined;

export function __setSupabaseConfigForTests(config: SupabaseConfig | null): void {
  testConfig = config;
}

/** The configured project, or null when real account auth is not enabled. */
export function supabaseConfig(): SupabaseConfig | null {
  if (testConfig !== undefined) return testConfig;
  const values = env();
  const url = (values.VITE_SUPABASE_URL || '').trim().replace(/\/+$/, '');
  const anonKey = (
    values.VITE_SUPABASE_PUBLISHABLE_KEY ||
    values.VITE_SUPABASE_ANON_KEY ||
    ''
  ).trim();
  if (!url || !anonKey) return null;
  if (!/^https:\/\/[^\s]+$/i.test(url)) return null;
  return { url, anonKey };
}

export function externalAuthConfigured(): boolean {
  return supabaseConfig() !== null;
}

function sessionFrom(body: Record<string, unknown>): ExternalSession | null {
  const source =
    body.session && typeof body.session === 'object'
      ? (body.session as Record<string, unknown>)
      : body;
  const access = source.access_token;
  if (typeof access !== 'string' || !access) return null;
  const user = (source.user ?? body.user) as Record<string, unknown> | undefined;
  return {
    access_token: access,
    refresh_token: typeof source.refresh_token === 'string' ? source.refresh_token : null,
    expires_in: typeof source.expires_in === 'number' ? source.expires_in : null,
    user_id: typeof user?.id === 'string' ? user.id : null,
    email: typeof user?.email === 'string' ? user.email : null,
  };
}

function errorFrom(body: unknown, status: number): ExternalAuthError {
  const payload = (body ?? {}) as Record<string, unknown>;
  const message =
    (typeof payload.msg === 'string' && payload.msg) ||
    (typeof payload.message === 'string' && payload.message) ||
    (typeof payload.error_description === 'string' && payload.error_description) ||
    (typeof payload.error === 'string' && payload.error) ||
    `Sign-in failed (HTTP ${status}).`;
  const code =
    (typeof payload.error_code === 'string' && payload.error_code) ||
    (typeof payload.error === 'string' && payload.error) ||
    'EXTERNAL_AUTH_ERROR';
  return new ExternalAuthError(message, code, status);
}

async function request<T extends Record<string, unknown>>(
  path: string,
  body: Record<string, unknown>,
  accessToken?: string
): Promise<T> {
  const config = supabaseConfig();
  if (!config) {
    throw new ExternalAuthError(
      'Account sign-in is not configured on this deployment.',
      'AUTH_NOT_CONFIGURED',
      0
    );
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15_000);
  let response: Response;
  try {
    response = await fetch(`${config.url}${path}`, {
      method: 'POST',
      headers: {
        apikey: config.anonKey,
        // GoTrue's signup/token endpoints authenticate the *project* with the
        // apikey header. Only send a bearer token when there is a real access
        // token; a publishable key is not a JWT and must not be sent as one.
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (error) {
    throw new ExternalAuthError(
      error instanceof DOMException && error.name === 'AbortError'
        ? 'The sign-in service took too long to respond.'
        : 'Could not reach the sign-in service.',
      'NETWORK_ERROR',
      0
    );
  } finally {
    clearTimeout(timer);
  }
  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }
  if (!response.ok) throw errorFrom(parsed, response.status);
  return (parsed ?? {}) as T;
}

/** Register an email/password account. May require email confirmation. */
export async function signUpWithPassword(
  email: string,
  password: string,
  /** Where Supabase should send the confirmation link after sign-up. */
  redirectTo?: string
): Promise<SignUpOutcome> {
  const query = redirectTo ? `?redirect_to=${encodeURIComponent(redirectTo)}` : '';
  const body = await request<Record<string, unknown>>(`/auth/v1/signup${query}`, {
    email,
    password,
  });
  const session = sessionFrom(body);
  return { session, needsConfirmation: session === null };
}

/** Sign in with an existing email/password account. */
export async function signInWithPassword(email: string, password: string): Promise<ExternalSession> {
  const body = await request<Record<string, unknown>>('/auth/v1/token?grant_type=password', {
    email,
    password,
  });
  const session = sessionFrom(body);
  if (!session) {
    throw new ExternalAuthError(
      'The sign-in service returned no session.',
      'MALFORMED_SESSION',
      502
    );
  }
  return session;
}

/** Exchange a refresh token for a fresh access token. */
export async function refreshExternalSession(refreshToken: string): Promise<ExternalSession> {
  const body = await request<Record<string, unknown>>('/auth/v1/token?grant_type=refresh_token', {
    refresh_token: refreshToken,
  });
  const session = sessionFrom(body);
  if (!session) {
    throw new ExternalAuthError('The session could not be refreshed.', 'MALFORMED_SESSION', 502);
  }
  return session;
}

/** Best-effort server-side logout; local state is cleared regardless. */
export async function signOutExternal(accessToken: string): Promise<void> {
  if (!supabaseConfig()) return;
  try {
    await request('/auth/v1/logout', {}, accessToken);
  } catch {
    // A failed remote logout must never keep the local session alive.
  }
}

export interface UrlSessionResult {
  session: ExternalSession | null;
  /** Supabase error text from the redirect, when the link was invalid/expired. */
  error: string | null;
}

/**
 * Read a Supabase implicit-flow redirect: confirmation, magic link or recovery
 * links arrive as `#access_token=…&refresh_token=…&type=…`. The caller should
 * apply the session and then remove the hash so tokens are not left in the URL
 * (and therefore in history or a shared screenshot).
 */
export function consumeSessionFromUrl(href: string): UrlSessionResult {
  let parsed: URL;
  try {
    parsed = new URL(href);
  } catch {
    return { session: null, error: null };
  }
  const raw = parsed.hash.startsWith('#') ? parsed.hash.slice(1) : '';
  if (!raw) return { session: null, error: null };
  const params = new URLSearchParams(raw);
  const error = params.get('error_description') || params.get('error');
  if (error) return { session: null, error };
  const access = params.get('access_token');
  if (!access) return { session: null, error: null };
  const expires = Number(params.get('expires_in'));
  return {
    session: {
      access_token: access,
      refresh_token: params.get('refresh_token'),
      expires_in: Number.isFinite(expires) && expires > 0 ? expires : null,
      user_id: null,
      email: null,
    },
    error: null,
  };
}
