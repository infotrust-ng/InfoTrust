import { readFileSync } from 'node:fs'
import { expect, type BrowserContext, type Page, type APIRequestContext } from '@playwright/test'

export type Deployment = 'A' | 'B' | 'legacy'

export async function setHost(request: APIRequestContext, state: { build?: Deployment; rewrite?: 'fixed' | 'legacy'; navigationStatus?: number }) {
  const res = await request.post('/__e2e/state', { data: state })
  expect(res.ok()).toBeTruthy()
}

/** Records console errors and uncaught exceptions so tests can assert a clean boot. */
export function watchErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
  page.on('console', (m) => { if (m.type() === 'error') errors.push(`console: ${m.text()}`) })
  return {
    errors,
    mimeErrors: () => errors.filter((e) => /MIME type|module script/i.test(e)),
    uncaught: () => errors.filter((e) => e.startsWith('pageerror')),
  }
}

/** Stubs the backend for this context. The production runtime itself never mocks data. */
export async function stubApi(context: BrowserContext, mode: 'down' | 'html' | 'healthy' = 'healthy', overrides: Record<string, { status: number; body: unknown }> = {}) {
  await context.route(/\/api\/v1\//, async (route) => {
    const url = new URL(route.request().url())
    const override = overrides[url.pathname]
    if (override) return route.fulfill({ status: override.status, contentType: 'application/json', body: JSON.stringify(override.body) })
    if (mode === 'down') return route.abort('connectionrefused')
    if (mode === 'html') return route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html></html>' })
    if (url.pathname.endsWith('/health/live')) return route.fulfill({ json: { status: 'ok' } })
    if (url.pathname.endsWith('/health/ready')) return route.fulfill({ json: { status: 'ready' } })
    if (url.pathname.endsWith('/saved-answers/common')) return route.fulfill({ json: { data: { answers: [] } } })
    if (url.pathname.endsWith('/saved-answers/check')) return route.fulfill({ json: { data: { gone: [], changed_at: null, now: new Date().toISOString() } } })
    if (url.pathname.endsWith('/feed')) return route.fulfill({ json: { data: { items: [], next_cursor: null, updated_since: null } } })
    return route.fulfill({ status: 404, json: { error: { code: 'NOT_FOUND', message: 'not found' } } })
  })
}

/** An empty font style sheet, at once. Google's server is no part of what these tests check, and can be slow. */
export async function stubFont(context: BrowserContext) {
  await context.route('https://fonts.googleapis.com/**', (route) => route.fulfill({ contentType: 'text/css', body: '' }))
}

export async function expectAppRendered(page: Page) {
  await expect(page.locator('#root')).not.toBeEmpty({ timeout: 15_000 })
  // Viewport-independent: some navigation/footer elements are hidden on small screens.
  await expect(page.locator('#root h1').first()).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('infoTrust could not start')).toHaveCount(0)
  await expect(page.getByTestId('app-error')).toHaveCount(0)
}

export async function waitForServiceWorkerControl(page: Page) {
  await page.waitForFunction(() => navigator.serviceWorker?.controller !== null && navigator.serviceWorker?.controller !== undefined, null, { timeout: 20_000 })
}

/**
 * Waits for the first worker without asking for its registration. Asking while Chrome is storing it
 * makes Chrome overlook it on the next page load (9 of 84 quick visits, and 0 of 167 without asking).
 * The website itself never asks.
 */
export const firstWorkerReady = (page: Page) =>
  page.waitForFunction(() => navigator.serviceWorker.ready.then((reg) => reg.active?.state === 'activated'), null, { timeout: 30_000 })

export async function waitForActiveWorker(page: Page, scriptContains?: string) {
  await firstWorkerReady(page)
  await page.waitForFunction(async (needle) => {
    const reg = await navigator.serviceWorker.getRegistration()
    if (!reg?.active || reg.active.state !== 'activated' || reg.installing || reg.waiting) return false
    if (!needle) return true
    return (await caches.keys()).some((k) => k.includes(needle))
  }, scriptContains, { timeout: 30_000 })
}

export async function cacheSnapshot(page: Page) {
  return page.evaluate(async () => {
    const out: Record<string, string[]> = {}
    for (const key of await caches.keys()) {
      const cache = await caches.open(key)
      out[key] = (await cache.keys()).map((r) => new URL(r.url).pathname)
    }
    return out
  })
}

export async function loadedScriptSrc(page: Page) {
  return page.evaluate(() => [...document.querySelectorAll('script[type="module"]')].map((s) => new URL((s as HTMLScriptElement).src).pathname))
}

/** Waits until requests made through the service worker reach the network again. */
export async function waitForWorkerNetwork(page: Page) {
  await expect
    .poll(() => page.evaluate(async () => {
      try {
        return (await fetch(`/__e2e/state?probe=${Math.random()}`)).status
      } catch {
        return 0
      }
    }), { timeout: 15_000 })
    .toBe(200)
}

/** Build id stamped into a prepared deployment's service worker. */
export function buildIdOf(deployment: Deployment): string {
  const sw = readFileSync(`e2e/.builds/${deployment}/sw.js`, 'utf8')
  return sw.match(/"id":"([0-9a-f]+)"/)![1]
}

/** Waits until the registration's active worker is the given build and nothing is pending. */
export async function waitForActiveBuild(page: Page, buildId: string) {
  await firstWorkerReady(page)
  await expect
    .poll(() => page.evaluate(async () => {
      const reg = await navigator.serviceWorker.getRegistration()
      const worker = reg?.active
      if (!worker || worker.state !== 'activated' || reg.installing || reg.waiting) return null
      return new Promise<string | null>((resolve) => {
        const channel = new MessageChannel()
        channel.port1.onmessage = (event) => resolve(event.data?.buildId ?? null)
        worker.postMessage({ type: 'GET_BUILD_ID' }, [channel.port2])
        setTimeout(() => resolve(null), 1000)
      })
    }), { timeout: 30_000 })
    .toBe(buildId)
}
