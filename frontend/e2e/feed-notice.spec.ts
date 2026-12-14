import { test, expect } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

// A published-report feed failure is a partial degradation, not a page failure. The
// notice must appear in the content flow (after the hero), be announced, offer retry
// and dismissal, and never displace the brand/header/hero.
const malformedFeed = {
  '/api/v1/feed': { status: 200, body: { data: { items: null, next_cursor: null, updated_since: null } } },
}

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

test('feed failure renders below the hero, not above the header', async ({ page, context }) => {
  await context.unrouteAll()
  await stubApi(context, 'healthy', malformedFeed)
  await page.goto('/')
  await expectAppRendered(page)

  const alert = page.getByTestId('section-error')
  await expect(alert).toBeVisible({ timeout: 15_000 })
  await expect(page.getByRole('heading', { name: /published reports are temporarily unavailable/i })).toBeVisible()
  await expect(page.getByRole('button', { name: /try again/i })).toBeVisible()
  await expect(page.getByRole('button', { name: /dismiss/i })).toBeVisible()

  const heroBox = await page.locator('#root h1').first().boundingBox()
  const alertBox = await alert.boundingBox()
  expect(heroBox).not.toBeNull()
  expect(alertBox).not.toBeNull()
  // The notice must be in the content flow below the hero, never at the very top.
  expect(alertBox!.y).toBeGreaterThan(heroBox!.y + 40)
})

test('dismissing the feed notice keeps the product usable', async ({ page, context }) => {
  await context.unrouteAll()
  await stubApi(context, 'healthy', malformedFeed)
  await page.goto('/')
  await expectAppRendered(page)
  const alert = page.getByTestId('section-error')
  await expect(alert).toBeVisible({ timeout: 15_000 })

  await page.getByRole('button', { name: /dismiss/i }).click()
  await expect(alert).toHaveCount(0)
  await expect(page.locator('#search-input')).toBeVisible()
  await expect(page.getByText('PROTECT THE VOTE.', { exact: false })).toBeVisible()
})

test('retrying recovers the feed and removes the notice', async ({ page, context }) => {
  await context.unrouteAll()
  await stubApi(context, 'healthy', malformedFeed)
  await page.goto('/')
  await expectAppRendered(page)
  const alert = page.getByTestId('section-error')
  await expect(alert).toBeVisible({ timeout: 15_000 })

  await context.unrouteAll()
  await stubApi(context, 'healthy')
  await page.getByRole('button', { name: /try again/i }).click()
  await expect(alert).toHaveCount(0, { timeout: 15_000 })
})
