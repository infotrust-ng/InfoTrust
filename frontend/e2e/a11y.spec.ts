import { test, expect } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

// Browser-level evidence for the WCAG 2.2 AA fixes made on 2026-12-13. These are
// the exact regressions that shipped: a zoom-disabling viewport, form inputs with
// no focus indicator, an unnamed search field and a missing main landmark.
test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

test('the built page allows pinch-zoom and text scaling (WCAG 1.4.4)', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  const viewport = await page.locator('meta[name="viewport"]').getAttribute('content')
  expect(viewport).not.toBeNull()
  expect(viewport!.toLowerCase()).not.toContain('user-scalable=no')
  expect(viewport!.toLowerCase()).not.toContain('maximum-scale=1.0')
})

test('keyboard focus on the primary search field is visible (WCAG 2.4.7)', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  const search = page.locator('#search-input')
  await expect(search).toBeVisible()
  await search.focus()
  const style = await search.evaluate((el) => {
    const computed = getComputedStyle(el)
    return {
      outlineStyle: computed.outlineStyle,
      outlineWidth: parseFloat(computed.outlineWidth || '0'),
      boxShadow: computed.boxShadow,
    }
  })
  expect(style.outlineStyle).not.toBe('none')
  expect(style.outlineWidth).toBeGreaterThanOrEqual(2)
})

test('the primary search field has an accessible name (WCAG 4.1.2)', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  const ariaLabel = await page.locator('#search-input').getAttribute('aria-label')
  expect(ariaLabel && ariaLabel.trim().length).toBeGreaterThan(0)
})

test('the portal exposes a main landmark (WCAG 1.3.1/2.4.1)', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  await expect(page.locator('main#main-content')).toHaveCount(1)
})

test('security headers are served by the production host configuration', async ({ page }) => {
  const response = await page.goto('/')
  expect(response).not.toBeNull()
  const headers = response!.headers()
  expect(headers['x-content-type-options']).toBe('nosniff')
  expect(headers['x-frame-options']).toBe('DENY')
  expect(headers['referrer-policy']).toBe('strict-origin-when-cross-origin')
  expect(headers['permissions-policy']).toContain('microphone=(self)')
})
