import { execFileSync } from 'node:child_process'

export default function globalSetup(): void {
  // Several runs at once (each with its own E2E_PORT) share the builds one of them prepared.
  if (process.env.E2E_PREPARED) return
  execFileSync(process.execPath, ['e2e/support/prepare-builds.mjs'], { stdio: 'inherit' })
}
