import { test, expect, type Page, type Route } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

// What a person sees while an answer takes long, and when it does not come. The API is stubbed
// and the page's clock is moved by hand, so no test waits for real.

const QUESTION = 'When is the presidential election?'
const text = (words: string) => ({ text: words, lang: 'en' })
const reply = (outcome: string, headline: string) => ({
  data: {
    question_id: '00000000-0000-4000-8000-000000000001', outcome, original_question: QUESTION, original_language: 'en',
    headline: text(headline), display: [], statements: [], sources: [], conflicts: [], clarifications: [], caveats: [],
    suggested_actions: [], speech: null, diagnostics: { correlation_id: 'x', codes: [] },
  },
})
const ANSWERED = reply('answered', 'Here is what our sources say.')

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

/** Asks the question. ``answers`` says what happens to the first request, the second, and so on. */
async function ask(page: Page, ...answers: ((route: Route) => unknown)[]) {
  const sent: string[] = []
  await page.route('**/api/v1/qa/ask', (route) => {
    sent.push(route.request().postData() || '')
    return answers[sent.length - 1]?.(route)
  })
  await page.clock.install()
  await page.goto('/')
  await expectAppRendered(page)
  await page.locator('#search-input').fill(QUESTION)
  // From here on time passes only in runFor, however busy the computer is.
  await page.clock.pauseAt(Date.now() + 3_600_000)
  await page.locator('#search-input').press('Enter')
  await expect.poll(() => sent.length).toBe(1)
  return sent
}

const never = () => undefined
const answered = (route: Route) => route.fulfill({ json: ANSWERED })
const again = (page: Page) => page.getByRole('button', { name: 'Try again', exact: true })

test('after three seconds the page says that it is still checking, until the answer comes', async ({ page }) => {
  let held: Route | undefined
  await ask(page, (route) => { held = route })
  const waiting = page.getByRole('status').filter({ hasText: /Searching verified|Still checking/ })
  await expect(waiting).toContainText('Searching verified election information')
  await page.clock.runFor(2_500)
  await expect(waiting).not.toContainText('Still checking')
  await page.clock.runFor(1_000)
  await expect(waiting).toContainText('Still checking…')
  await expect(waiting).toContainText('You do not need to ask again')
  await answered(held!)
  await expect(page.getByText('Here is what our sources say.')).toBeVisible()
  await expect(waiting).toHaveCount(0)
  await expect(again(page)).toHaveCount(0)
})

test('nobody waits longer than 30 seconds, and one tap asks the same question again', async ({ page }) => {
  const sent = await ask(page, never, answered)
  await page.clock.runFor(29_000)
  await expect(page.getByText('Still checking…')).toBeVisible()
  await page.clock.runFor(1_500)
  await expect(page.getByRole('alert')).toContainText('Sorry, this is taking too long. We did not guess an answer. Please try again.')
  await page.locator('#search-input').fill('something else, not sent yet')
  await again(page).click()
  await expect(page.getByText('Here is what our sources say.')).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(sent).toHaveLength(2)
  expect(JSON.parse(sent[1])).toEqual(JSON.parse(sent[0]))
})

test('the second wait starts from the beginning', async ({ page }) => {
  await ask(page, never, never)
  await page.clock.runFor(30_500)
  await again(page).click()
  await expect(page.getByText('Searching verified election information...')).toBeVisible()
  await page.clock.runFor(3_500)
  await expect(page.getByText('Still checking…')).toBeVisible()
  await page.clock.runFor(27_000)
  await expect(again(page)).toBeVisible()
})

test('a busy server, a lost connection and a failed AI service all offer another try', async ({ page }) => {
  await ask(
    page,
    (route) => route.fulfill({ status: 503, json: { error: { code: 'PROVIDER_BUSY', message: 'busy' } } }),
    (route) => route.abort('connectionrefused'),
    (route) => route.fulfill({ json: reply('unavailable', 'We could not answer this safely right now.') }),
    answered,
  )
  await expect(page.getByRole('alert')).toContainText('many people are asking right now. Please try again in a few seconds.')
  await again(page).click()
  await expect(page.getByRole('alert')).toContainText('We could not connect')
  await again(page).click()
  await expect(page.getByText('We cannot answer right now', { exact: true })).toBeVisible()
  await expect(page.getByText('Insufficient Official Evidence')).toHaveCount(0)
  await again(page).click()
  await expect(page.getByText('Here is what our sources say.')).toBeVisible()
})

test('no second try is offered where it cannot help yet', async ({ page }) => {
  await ask(page, (route) => route.fulfill({
    status: 429, headers: { 'Retry-After': '20', 'Access-Control-Expose-Headers': 'Retry-After' },
    json: { error: { code: 'RATE_LIMITED', message: 'slow down' } },
  }))
  await expect(page.getByRole('alert')).toContainText('Too many questions right now.')
  await expect(again(page)).toHaveCount(0)
})

test('another try keeps the language that the person has picked', async ({ page }) => {
  const which = reply('needs_clarification', 'We need to check something with you first.')
  Object.assign(which.data, { clarifications: [{ kind: 'language', prompt: text('Which language is this?') }] })
  const sent = await ask(page, (route) => route.fulfill({ json: which }), never, answered)
  await page.getByRole('button', { name: 'Hausa', exact: true }).click()
  await expect.poll(() => sent.length).toBe(2)
  await page.clock.runFor(30_500)
  await again(page).click()
  await expect(page.getByText('Here is what our sources say.')).toBeVisible()
  expect(JSON.parse(sent[2])).toEqual(JSON.parse(sent[1]))
  expect(JSON.parse(sent[2]).selected_language).toBe('ha')
})
