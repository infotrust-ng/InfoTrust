import { test, expect } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

// Deep links and Back/Forward for the public report view (previously every path
// rendered the portal and a refresh discarded the view).
const REPORT_ID = 'a0000001-0000-0000-0000-000000000001'

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

test('a shared report link renders the report view directly', async ({ page }) => {
  await page.goto(`/reports/${REPORT_ID}`)
  // The report screen renders its own heading; the generic portal helper expects
  // the portal hero h1, so check the route shell instead.
  await expect(page.locator('#root')).not.toBeEmpty({ timeout: 15_000 })
  await expect(page.getByText('Cryptographic Audit View')).toBeVisible()
  expect(new URL(page.url()).pathname).toBe(`/reports/${REPORT_ID}`)
})

test('Back from a report returns to the portal', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  await page.goto(`/reports/${REPORT_ID}`)
  await expect(page.getByText('Cryptographic Audit View')).toBeVisible()
  await page.goBack()
  await expect(page.getByText('PROTECT THE VOTE.', { exact: false })).toBeVisible()
  expect(new URL(page.url()).pathname).toBe('/')
})

test('an unknown deep link is normalised to the portal home', async ({ page }) => {
  await page.goto('/not-a-real-page')
  await expectAppRendered(page)
  await expect(page.getByText('PROTECT THE VOTE.', { exact: false })).toBeVisible()
  expect(new URL(page.url()).pathname).toBe('/')
})
