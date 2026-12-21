import { test, expect, type Page, type APIRequestContext } from '@playwright/test'
import { setHost } from './support/helpers'

/** The "new version" notice on phones and desktop: placement, size and tap targets. */

async function showNotice(page: Page, request: APIRequestContext) {
  await page.goto('/')
  await page.waitForFunction(async () => (await navigator.serviceWorker.getRegistration())?.active?.state === 'activated', null, { timeout: 30_000 })
  await setHost(request, { build: 'B' })
  await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.update())
  const notice = page.getByTestId('new-version-notice')
  await expect(notice).toBeVisible({ timeout: 30_000 })
  // Let entry settle before measuring.
  await page.waitForTimeout(300)
  return notice
}

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Viewports are set per test')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

for (const width of [320, 360, 390]) {
  test(`phone ${width}px: one line, at the bottom above the Talk button, nothing hidden`, async ({ page, request }) => {
    await page.setViewportSize({ width, height: 740 })
    const notice = await showNotice(page, request)
    const box = (await notice.boundingBox())!
    expect(box.x).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width).toBeLessThanOrEqual(width)
    expect(box.y).toBeGreaterThan(740 / 2) // thumb reach, clear of the header
    expect(box.height).toBeLessThanOrEqual(width < 360 ? 72 : 64)

    const launcher = (await page.locator('.voice-launcher').boundingBox())!
    expect(box.y + box.height).toBeLessThanOrEqual(launcher.y) // never covers the Talk button

    for (const name of ['Refresh', 'Dismiss the new version notice']) {
      const target = (await notice.getByRole('button', { name }).boundingBox())!
      expect(target.height, name).toBeGreaterThanOrEqual(44)
      expect(target.width, name).toBeGreaterThanOrEqual(44)
    }
    const text = (await notice.locator('p').boundingBox())!
    // One line from 360 px; the smallest phones may wrap it onto two.
    expect(text.height).toBeLessThanOrEqual(width < 360 ? 44 : 24)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/notice-${width}.png` })
  })
}

test('desktop: top centre, clear of the bottom-right Talk button', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  const notice = await showNotice(page, request)
  const box = (await notice.boundingBox())!
  expect(box.y).toBeLessThan(40)
  expect(Math.abs(box.x + box.width / 2 - 640)).toBeLessThan(2)
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/notice-1280.png` })
})
