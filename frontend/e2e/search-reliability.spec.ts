import { test, expect } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

// Prototype search reliability: validation, honest unavailable state, duplicate
// submission control and input limits. These tests stub the API; they do not
// claim answer quality for the real deployment.

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

async function openPortal(page: import('@playwright/test').Page) {
  await page.goto('/')
  await expectAppRendered(page)
  await expect(page.locator('#search-input')).toBeVisible()
}

test('homepage explains that questions and claims are both supported', async ({ page }) => {
  await openPortal(page)
  const input = page.locator('#search-input')
  await expect(input).toHaveAttribute('placeholder', /Ask about voting, or paste something you heard/)
  await expect(input).toHaveAttribute('aria-describedby', /search-help/)
  await expect(page.locator('#search-help')).toContainText(/Ask questions/i)
  await expect(page.locator('#search-help')).toContainText(/where every answer came from/i)
})

test('empty and too-short searches show useful validation and send no request', async ({ page }) => {
  let askRequests = 0
  page.on('request', (request) => {
    if (request.url().includes('/api/v1/qa/ask')) askRequests += 1
  })
  await openPortal(page)

  await page.getByRole('button', { name: /check claim/i }).click()
  await expect(page.getByRole('alert')).toContainText(/Enter a question or claim/i)
  expect(askRequests).toBe(0)

  await page.locator('#search-input').fill('ab')
  await page.getByRole('button', { name: /check claim/i }).click()
  await expect(page.getByRole('alert')).toContainText(/at least 3 characters/i)
  expect(askRequests).toBe(0)
})

test('unconfigured grounded answering is explained up front and no doomed request is sent', async ({ page, context }) => {
  await context.unrouteAll()
  await stubApi(context, 'healthy', {
    '/api/v1/qa/status': {
      status: 200,
      body: { data: { available: false, provider: null, model: null, code: 'QA_NOT_CONFIGURED', message: 'Grounded question answering is not configured on this deployment.', retrieval: { available: true, approved_sources_only: true } } },
    },
    '/api/v1/qa/ask': { status: 503, body: { error: { code: 'QA_NOT_CONFIGURED', message: 'Grounded question answering provider is not configured' } } },
  })

  let askRequests = 0
  page.on('request', (request) => {
    if (request.url().includes('/api/v1/qa/ask')) askRequests += 1
  })
  await openPortal(page)
  await expect(page.getByTestId('qa-unavailable-notice')).toContainText(/We cannot answer questions right now/i)

  await page.locator('#search-input').fill('How does voter accreditation work in Nigeria?')
  await page.getByRole('button', { name: /check claim/i }).click()
  await expect(page.getByRole('alert')).toContainText(/We cannot answer questions right now/i)
  expect(askRequests).toBe(0)
})

test('slow request keeps one submission in flight and disables the button', async ({ page, context }) => {
  await context.unrouteAll()
  await stubApi(context, 'healthy')
  let askRequests = 0
  await page.route('**/api/v1/qa/ask', async (route) => {
    askRequests += 1
    await new Promise((resolve) => setTimeout(resolve, 600))
    return route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'RETRIEVAL_UNAVAILABLE', message: 'Evidence retrieval is temporarily unavailable.' } }),
    })
  })

  await openPortal(page)
  await page.locator('#search-input').fill('What should a registered voter do before election day?')
  const submit = page.locator('form[role="search"] button[type="submit"]')
  await submit.click()
  await expect(page.getByRole('button', { name: /^checking/i })).toBeDisabled()
  await submit.click({ force: true }).catch(() => {})
  await expect(page.getByRole('alert')).toContainText(/could not connect|cannot look through|cannot answer/i, { timeout: 10_000 })
  expect(askRequests).toBe(1)
})

test('Enter submits the search and the input enforces the API limit', async ({ page, context }) => {
  await context.unrouteAll()
  await stubApi(context, 'healthy')
  let askRequests = 0
  await page.route('**/api/v1/qa/ask', async (route) => {
    askRequests += 1
    return route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'RETRIEVAL_UNAVAILABLE', message: 'Evidence retrieval is temporarily unavailable.' } }),
    })
  })
  await openPortal(page)

  const input = page.locator('#search-input')
  const long = 'a'.repeat(1500)
  await input.fill(long)
  expect((await input.inputValue()).length).toBe(1000)

  await input.fill('What is InfoTrust, and what problem does it solve?')
  await input.press('Enter')
  await expect.poll(() => askRequests).toBe(1)
})
