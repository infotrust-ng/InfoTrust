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
