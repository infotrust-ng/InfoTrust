import { test, expect } from '@playwright/test'
import { expectAppRendered, loadedScriptSrc, setHost, stubApi, waitForActiveWorker, waitForWorkerNetwork, watchErrors } from './support/helpers'

// Real wall-clock soak tests. Opt-in: SOAK=1 npx playwright test e2e/soak.spec.ts --project=<name>
test.skip(!process.env.SOAK, 'set SOAK=1 to run the long-duration soak tests')

const MINUTE = 60_000
const minutes = (n: number) => n * MINUTE * Number(process.env.SOAK_SCALE || 1)

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

test('refresh after 5, 15 and 30 minutes, with a deployment in between', async ({ page, request }) => {
  test.setTimeout(minutes(32) + 5 * MINUTE)
  const watch = watchErrors(page)
  const t0 = Date.now()
  await page.goto('/')
  await waitForActiveWorker(page, 'infotrust-shell-')

  for (const [at, deploy] of [[5, false], [15, true], [30, false]] as const) {
    await page.waitForTimeout(Math.max(0, t0 + minutes(at) - Date.now()))
    if (deploy) await setHost(request, { build: 'B' })
    await page.reload()
    await expectAppRendered(page)
    console.log(`[soak] refresh at ${at} min: ok, bundle ${(await loadedScriptSrc(page))[0]}`)
  }
  expect((await loadedScriptSrc(page))[0]).toContain('-next')
  expect(watch.mimeErrors()).toEqual([])
  expect(watch.uncaught()).toEqual([])
})

test('offline PWA operation for 30 minutes, then reconnect', async ({ page }) => {
  test.setTimeout(minutes(31) + 5 * MINUTE)
  const watch = watchErrors(page)
  await page.goto('/')
  await waitForActiveWorker(page, 'infotrust-shell-')
  await page.reload()
  await page.context().setOffline(true)

  const t0 = Date.now()
  for (let at = 0; at <= 30; at += 5) {
    await page.waitForTimeout(Math.max(0, t0 + minutes(at) - Date.now()))
    await page.reload()
    await expectAppRendered(page)
    console.log(`[soak] offline reload at ${at} min: ok`)
  }
  await page.context().setOffline(false)
  await waitForWorkerNetwork(page)
  await page.reload()
  await expectAppRendered(page)
  expect(watch.uncaught()).toEqual([])
})
