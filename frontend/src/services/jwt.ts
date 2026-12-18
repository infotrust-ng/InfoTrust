/**
 * Read-only JWT helpers. The client never verifies a token (the server does);
 * it only reads `exp` to avoid sending a token that is already expired and to
 * refresh before it lapses. No signature or claim is trusted for authorisation.
 */

export interface TokenPayload {
  sub?: string;
  role?: string;
  app_role?: string;
  exp?: number;
  iat?: number;
  aud?: string | string[];
  iss?: string;
  email?: string;
  user_metadata?: { full_name?: unknown; name?: unknown };
}

function decodeBase64Url(value: string): string {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/');
  const padding = padded.length % 4 === 0 ? '' : '='.repeat(4 - (padded.length % 4));
  const binary = globalThis.atob(padded + padding);
  try {
    return decodeURIComponent(
      Array.from(binary)
        .map((char) => `%${char.charCodeAt(0).toString(16).padStart(2, '0')}`)
        .join('')
    );
  } catch {
    return binary;
  }
}

/** Decode the payload segment, or null when the token is not a well-formed JWT. */
export function decodeJwtPayload(token: string | null | undefined): TokenPayload | null {
  if (!token) return null;
  const parts = token.split('.');
  if (parts.length !== 3 || !parts[1]) return null;
  try {
    const parsed = JSON.parse(decodeBase64Url(parts[1]));
    return parsed && typeof parsed === 'object' ? (parsed as TokenPayload) : null;
  } catch {
    return null;
  }
}

/** Expiry as epoch milliseconds, or null when absent/unreadable. */
export function tokenExpiresAt(token: string | null | undefined): number | null {
  const exp = decodeJwtPayload(token)?.exp;
  return typeof exp === 'number' && Number.isFinite(exp) ? exp * 1000 : null;
}

/** True when the token is expired or expires within `skewSeconds`. */
export function isTokenExpired(
  token: string | null | undefined,
  skewSeconds = 30,
  now = Date.now()
): boolean {
  const expiresAt = tokenExpiresAt(token);
  if (expiresAt === null) return false; // unknown expiry: let the server decide
  return expiresAt <= now + skewSeconds * 1000;
}

/** Seconds until expiry, or null when unknown. */
export function secondsUntilExpiry(token: string | null | undefined, now = Date.now()): number | null {
  const expiresAt = tokenExpiresAt(token);
  return expiresAt === null ? null : Math.max(0, Math.round((expiresAt - now) / 1000));
}

const UUID_PATTERN = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/**
 * Human-readable label for the signed-in account: name, then email. Display
 * only: the claims are unverified and must never drive authorisation. A raw
 * account UUID is never shown.
 */
export function accountDisplayName(subject: string, token: string | null | undefined): string {
  const claims = decodeJwtPayload(token);
  // Ignore a token that belongs to a different account than the confirmed one.
  if (claims?.sub === subject) {
    for (const value of [claims.user_metadata?.full_name, claims.user_metadata?.name, claims.email]) {
      if (typeof value === 'string' && value.trim()) return value.trim();
    }
  }
  return UUID_PATTERN.test(subject) ? 'Signed-in user' : subject;
}
