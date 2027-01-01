import { test, expect } from '@playwright/test'
import {
  buildIdOf,
  cacheSnapshot,
  expectAppRendered,
  loadedScriptSrc,
  setHost,
  stubApi,
  stubFont,
  waitForActiveBuild,
  waitForActiveWorker,
  waitForServiceWorkerControl,
  waitForWorkerNetwork,
  watchErrors,
} from './support/helpers'

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
  await stubFont(context)
})

test.describe('service worker and application shell', () => {
  test('first visit renders, installs the worker and precaches a consistent shell', async ({ page }) => {
    const watch = watchErrors(page)
    await page.goto('/')
    await expectAppRendered(page)
    await waitForActiveWorker(page, 'infotrust-shell-')

    const caches = await cacheSnapshot(page)
    const shellKey = Object.keys(caches).find((k) => k.startsWith('infotrust-shell-'))!
    const assetKey = Object.keys(caches).find((k) => k.startsWith('infotrust-assets-'))!
    expect(caches[shellKey]).toEqual(['/index.html'])
    for (const src of await loadedScriptSrc(page)) expect(caches[assetKey]).toContain(src)
    expect(Object.keys(caches)).not.toContain('verify-v1')
    expect(watch.mimeErrors()).toEqual([])
    expect(watch.uncaught()).toEqual([])
  })

  test('repeated refreshes keep rendering (returning visitor)', async ({ page }) => {
    const watch = watchErrors(page)
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    for (let i = 0; i < 4; i++) {
      await page.reload()
      await expectAppRendered(page)
    }
    await waitForServiceWorkerControl(page)
    expect(watch.mimeErrors()).toEqual([])
    expect(watch.uncaught()).toEqual([])
  })

  test('returning after a new deployment loads the new build without MIME errors', async ({ page, request }) => {
    const watch = watchErrors(page)
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    const before = await loadedScriptSrc(page)

    await setHost(request, { build: 'B' }) // build A's assets no longer exist on the host
    await page.reload()
    await expectAppRendered(page)
    const after = await loadedScriptSrc(page)
    expect(after).not.toEqual(before)
    expect(after[0]).toContain('-next')

    // The new worker installs and retires build A's caches; offline still works on build B.
    await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.update())
    await waitForActiveBuild(page, buildIdOf('B'))
    await page.context().setOffline(true)
    await page.reload()
    await expectAppRendered(page)
    expect((await loadedScriptSrc(page))[0]).toContain('-next')
    await page.context().setOffline(false)
    expect(watch.mimeErrors()).toEqual([])
  })

  test('an open page is told about a new deployment, and a page that loaded it is not', async ({ page, request }) => {
    const watch = watchErrors(page)
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    await expectAppRendered(page)
    await expect(page.getByTestId('new-version-notice')).toHaveCount(0)

    await setHost(request, { build: 'B' })
    // The deploy is noticed when the new service worker takes over this open page.
    await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.update())
    const notice = page.getByTestId('new-version-notice')
    await expect(notice).toContainText('New version available', { timeout: 30_000 })
    await notice.getByRole('button', { name: 'Refresh' }).click()
    await expectAppRendered(page)
    expect((await loadedScriptSrc(page))[0]).toContain('-next')
    await page.waitForTimeout(1500)
    await expect(notice).toHaveCount(0)
    expect(watch.mimeErrors()).toEqual([])
    expect(watch.uncaught()).toEqual([])
  })

  test('the new version notice can be dismissed', async ({ page, request }) => {
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    await setHost(request, { build: 'B' })
    await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.update())
    const notice = page.getByTestId('new-version-notice')
    await expect(notice).toBeVisible({ timeout: 30_000 })
    await notice.getByRole('button', { name: 'Dismiss the new version notice' }).click()
    await expect(notice).toHaveCount(0)
    expect((await loadedScriptSrc(page))[0]).not.toContain('-next') // nothing reloaded behind the user's back
  })

  test('offline returning visitor gets the cached shell paired with its own assets after a deploy', async ({ page, request }) => {
    const watch = watchErrors(page)
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    await setHost(request, { build: 'B' })
    await page.context().setOffline(true)
    await page.reload()
    await expectAppRendered(page)
    expect((await loadedScriptSrc(page))[0]).not.toContain('-next') // consistent cached build A
    await page.context().setOffline(false)
    await waitForWorkerNetwork(page)
    await page.reload()
    await expectAppRendered(page)
    expect((await loadedScriptSrc(page))[0]).toContain('-next')
    expect(watch.mimeErrors()).toEqual([])
  })

  test('upgrades from the legacy worker with a poisoned cache and recovers', async ({ page, request }) => {
    await setHost(request, { build: 'legacy', rewrite: 'legacy' })
    await page.goto('/')
    await page.waitForFunction(async () => (await caches.keys()).includes('verify-v1'), null, { timeout: 20_000 })
    // Reproduce the production poisoning: the legacy worker caches the SPA fallback HTML under a JS URL.
    const poisoned = await page.evaluate(async () => {
      await fetch('/assets/index-REMOVED.js')
      await new Promise((r) => setTimeout(r, 500))
      const hit = await caches.match('/assets/index-REMOVED.js')
      return hit?.headers.get('content-type') ?? null
    })
    expect(poisoned).toContain('text/html')

    const watch = watchErrors(page)
    await setHost(request, { build: 'B', rewrite: 'fixed' })
    await page.reload()
    await expectAppRendered(page)
    // The new worker installs in the background and is promoted by the running page.
    await expect
      .poll(() => page.evaluate(async () => (await caches.keys()).includes('verify-v1')), { timeout: 30_000 })
      .toBe(false)
    await waitForActiveWorker(page, 'infotrust-shell-')
    await page.reload()
    await expectAppRendered(page)
    await page.context().setOffline(true)
    await page.reload()
    await expectAppRendered(page)
    await page.context().setOffline(false)
    expect(watch.mimeErrors()).toEqual([])
  })

  test('a missing asset is never answered or cached as HTML, even if the host falls back to index.html', async ({ page, request }) => {
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    await setHost(request, { rewrite: 'legacy' }) // emulate the old catch-all rewrite
    await page.reload()
    await waitForServiceWorkerControl(page)
    const result = await page.evaluate(async () => {
      const res = await fetch('/assets/index-DOESNOTEXIST.js')
      return { status: res.status, type: res.headers.get('content-type'), cached: !!(await caches.match('/assets/index-DOESNOTEXIST.js')) }
    })
    expect(result.status).toBe(404)
    expect(result.type ?? '').not.toContain('text/html')
    expect(result.cached).toBe(false)
  })

  test('host errors on navigation fall back to the cached shell', async ({ page, request }) => {
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    await setHost(request, { navigationStatus: 503 })
    await page.reload()
    await expectAppRendered(page)
  })

  test('the fixed host rewrite returns 404 for missing assets and API paths', async ({ request }) => {
    expect((await request.get('/assets/index-DOESNOTEXIST.js')).status()).toBe(404)
    expect((await request.get('/api/v1/health/live')).status()).toBe(404)
    const deepLink = await request.get('/reports/some-id')
    expect(deepLink.status()).toBe(200)
    expect(deepLink.headers()['content-type']).toContain('text/html')
    const asset = (await (await request.get('/')).text()).match(/\/assets\/[^"]+\.js/)![0]
    expect((await request.get(asset)).headers()['cache-control']).toContain('immutable')
  })
})

test.describe('offline and connectivity', () => {
  test('disconnection and restoration keep the app usable', async ({ page }) => {
    const watch = watchErrors(page)
    await page.goto('/')
    await waitForActiveWorker(page, 'infotrust-shell-')
    await page.reload()
    await waitForServiceWorkerControl(page)

    await page.context().setOffline(true)
    for (let i = 0; i < 3; i++) {
      await page.reload()
      await expectAppRendered(page)
    }
    await page.context().setOffline(false)
    await page.reload()
    await expectAppRendered(page)
    expect(watch.uncaught()).toEqual([])
  })

  test('first visit while offline shows an offline page, not a blank screen', async ({ page }) => {
    await page.context().setOffline(true)
    await page.goto('/').catch(() => undefined)
    // Without a worker the browser shows its own offline page; it is never a blank app shell.
    expect(await page.locator('#root').count()).toBe(0)
    await page.context().setOffline(false)
  })
})

test.describe('API and session failures do not blank the page', () => {
  test('backend unreachable', async ({ page, context }) => {
    await context.unrouteAll()
    await stubApi(context, 'down')
    const watch = watchErrors(page)
    await page.goto('/')
    await expectAppRendered(page)
    expect(watch.uncaught()).toEqual([])
  })

  test('API path answered with HTML (missing VITE_API_URL / SPA fallback)', async ({ page, context }) => {
    await context.unrouteAll()
    await stubApi(context, 'html')
    const watch = watchErrors(page)
    await page.goto('/')
    await expectAppRendered(page)
    expect(watch.uncaught()).toEqual([])
  })

  test('expired session clears the token and continues anonymously', async ({ page, context }) => {
    await context.unrouteAll()
    await stubApi(context, 'healthy', { '/api/v1/auth/me': { status: 401, body: { error: { code: 'UNAUTHORIZED', message: 'Token expired' } } } })
    await page.addInitScript(() => {
      if (sessionStorage.getItem('seeded')) return
      sessionStorage.setItem('seeded', '1')
      localStorage.setItem('election_auth_token', 'expired.token.value')
      localStorage.setItem('election_current_user', JSON.stringify({ subject: 'reviewer@example.org', role: 'reviewer' }))
      localStorage.setItem('elec_a11y_font_size', 'large')
    })
    await page.goto('/')
    await expectAppRendered(page)
    await expect.poll(() => page.evaluate(() => localStorage.getItem('election_auth_token'))).toBeNull()
    expect(await page.evaluate(() => localStorage.getItem('elec_a11y_font_size'))).toBe('large') // preferences kept
  })

  test('corrupted stored identity is ignored', async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem('election_current_user', 'null')
    })
    await page.goto('/')
    await expectAppRendered(page)
    await page.evaluate(() => localStorage.setItem('election_current_user', '{"subject":5}'))
    await page.reload()
    await expectAppRendered(page)
  })

  test('blocked storage (strict privacy settings) does not prevent boot', async ({ page }) => {
    await page.addInitScript(() => {
      const deny = () => { throw new DOMException('The operation is insecure.', 'SecurityError') }
      Storage.prototype.getItem = deny
      Storage.prototype.setItem = deny
      Storage.prototype.removeItem = deny
    })
    const watch = watchErrors(page)
    await page.goto('/')
    await expectAppRendered(page)
    expect(watch.uncaught()).toEqual([])
  })

  test('malformed feed data shows a recoverable section error instead of a blank page', async ({ page, context }) => {
    await context.unrouteAll()
    await stubApi(context, 'healthy', { '/api/v1/feed': { status: 200, body: { data: { items: null, next_cursor: null, updated_since: null } } } })
    await page.goto('/')
    await expect(page.getByTestId('section-error').or(page.getByTestId('app-error'))).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('button', { name: /try again|reload/i }).first()).toBeVisible()
  })
})

test.describe('boot failures show a recovery panel', () => {
  test('application script blocked (e.g. shields or network failure)', async ({ browser }) => {
    const context = await browser.newContext({ serviceWorkers: 'block' })
    const page = await context.newPage()
    await context.route(/\/assets\/.*\.js$/, (route) => route.abort('blockedbyclient'))
    await page.goto('/')
    await expect(page.getByText('infoTrust could not start')).toBeVisible({ timeout: 10_000 })
    await expect(page.getByRole('button', { name: 'Reload', exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: /clear offline copy/i })).toBeVisible()
    await context.close()
  })

  test('application script served as HTML (stale cache poisoning)', async ({ browser }) => {
    const context = await browser.newContext({ serviceWorkers: 'block' })
    const page = await context.newPage()
    await context.route(/\/assets\/.*\.js$/, (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><html></html>' }))
    await page.goto('/')
    await expect(page.getByText('infoTrust could not start')).toBeVisible({ timeout: 10_000 })
    await context.close()
  })
})
