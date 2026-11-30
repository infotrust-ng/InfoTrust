import { execFileSync } from 'node:child_process'

export default function globalSetup(): void {
  execFileSync(process.execPath, ['e2e/support/prepare-builds.mjs'], { stdio: 'inherit' })
}
