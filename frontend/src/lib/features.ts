/**
 * Claim submission needs the upload queue and workers behind the API. While they are
 * not running, every way to send a claim is hidden. Set VITE_SUBMISSIONS_OPEN=true in
 * the build to bring them back.
 */
function submissionsOpen(): boolean {
  // `import.meta.env` does not exist under the Node test runner.
  const env = (import.meta as unknown as { env?: { VITE_SUBMISSIONS_OPEN?: string } }).env;
  return env?.VITE_SUBMISSIONS_OPEN === 'true';
}

export const SUBMISSIONS_OPEN = submissionsOpen();
