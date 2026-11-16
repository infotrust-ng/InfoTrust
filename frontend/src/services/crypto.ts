/**
 * Canonical JSON serialization matching Python's:
 * json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
 */
export function stringifyCanonical(obj: any): string {
  if (obj === null || typeof obj !== 'object') {
    return JSON.stringify(obj);
  }

  if (Array.isArray(obj)) {
    return '[' + obj.map(item => stringifyCanonical(item)).join(',') + ']';
  }

  const sortedKeys = Object.keys(obj).sort();
  const pairs = sortedKeys.map(key => {
    return JSON.stringify(key) + ':' + stringifyCanonical(obj[key]);
  });
  return '{' + pairs.join(',') + '}';
}

/**
 * Calculates SHA-256 over canonical JSON UTF-8 bytes matching backend canonical_hash()
 */
export async function calculateCanonicalHash(payload: Record<string, any>): Promise<string> {
  const jsonStr = stringifyCanonical(payload);
  const encoder = new TextEncoder();
  const data = encoder.encode(jsonStr);
  const hashBuffer = await crypto.subtle.digest('SHA-256', data);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  return hashArray.map(b => b.toString(16).padStart(2, '0')).join('');
}

/**
 * Calculates the blockchain report fingerprint:
 * SHA-256("ELECTION_REPORT:v1" || 0x00 || RFC-8785-compatible JSON bytes).
 */
export async function calculateReportHash(manifest: Record<string, unknown>): Promise<string> {
  const encoder = new TextEncoder();
  const domain = encoder.encode('ELECTION_REPORT:v1');
  const canonical = encoder.encode(stringifyCanonical(manifest));
  const input = new Uint8Array(domain.length + 1 + canonical.length);
  input.set(domain, 0);
  input[domain.length] = 0;
  input.set(canonical, domain.length + 1);
  const digest = await crypto.subtle.digest('SHA-256', input);
  const hex = Array.from(new Uint8Array(digest))
    .map(byte => byte.toString(16).padStart(2, '0'))
    .join('');
  return `0x${hex}`;
}

function base64UrlEncode(bytes: Uint8Array): string {
  let binary = '';
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary)
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

/**
 * Generates an HS256 JWT matching the backend's create_dev_token / decode_access_token
 * for local development and reviewer/admin authentication.
 */
export async function createLocalDevJwt(
  subject: string,
  role: string,
  secret: string = 'change-me-for-local-development',
  audience: string = 'election-api',
  durationSeconds: number = 3600
): Promise<string> {
  const header = { alg: 'HS256', typ: 'JWT' };
  const now = Math.floor(Date.now() / 1000);
  const payload = {
    sub: subject,
    role,
    aud: audience,
    iat: now,
    exp: now + durationSeconds,
  };

  const enc = new TextEncoder();
  const headerB64 = base64UrlEncode(enc.encode(JSON.stringify(header)));
  const payloadB64 = base64UrlEncode(enc.encode(JSON.stringify(payload)));
  const data = enc.encode(`${headerB64}.${payloadB64}`);

  const key = await crypto.subtle.importKey(
    'raw',
    enc.encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );

  const signature = await crypto.subtle.sign('HMAC', key, data);
  const sigB64 = base64UrlEncode(new Uint8Array(signature));
  return `${headerB64}.${payloadB64}.${sigB64}`;
}
