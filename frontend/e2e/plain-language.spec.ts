import AxeBuilder from '@axe-core/playwright'
import { test, expect, type Page } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

const ANSWER = 'You need a Permanent Voter Card (PVC), which is checked on the BVAS.'
const JARGON = /merkle|RFC 8785|canonical|arbitrum|cryptograph|evidentiary|multimodal|ingestion|deterministic|abstention/i

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy', {
    '/api/v1/qa/status': { status: 200, body: { data: { available: true, provider: 'x', model: 'x' } } },
    '/api/v1/qa/ask': {
      status: 200,
      body: {
        data: {
          outcome: 'answered', original_question: 'What do I need to vote?',
          headline: { text: ANSWER, language: 'en' },
          statements: [{ text: { text: ANSWER, language: 'en' }, source_ids: ['e1'], outdated: false, translation: null }],
          sources: [{ evidence_id: 'e1', url: 'https://www.inecnigeria.org/', publisher: 'INEC', kind: 'official_source', superseded: false }],
          caveats: [], clarifications: [], speech: null, diagnostics: {},
        },
      },
    },
  })
})

async function toggle(page: Page) {
  const menu = page.getByRole('button', { name: 'Toggle mobile menu' })
  if (await menu.isVisible()) {
    await menu.click()
    await page.getByRole('button', { name: 'Accessibility Preferences' }).last().click()
  } else {
    await page.getByRole('button', { name: /accessibility/i }).first().click()
  }
  const control = page.getByRole('switch', { name: 'Technical wording' })
  await control.click()
  const state = await control.getAttribute('aria-checked')
  await page.keyboard.press('Escape')
  return state
}

test('simple wording is the default, and the technical wording is one switch away and remembered', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  await expect(page.locator('h1')).toContainText('CHECK WHAT YOU HEARD')
  await expect(page.locator('#how-it-works')).toContainText('We pick out the facts')
  expect(await page.locator('#root').evaluate((el) => (el as HTMLElement).innerText)).not.toMatch(JARGON)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1)

  expect(await toggle(page)).toBe('true')
  await expect(page.locator('h1')).toContainText('VERIFY ANY ELECTION CLAIM')
  await expect(page.locator('#how-it-works')).toContainText('Atomic Claim Extraction')

  await page.reload()
  await expect(page.locator('h1')).toContainText('VERIFY ANY ELECTION CLAIM')

  expect(await toggle(page)).toBe('false')
  await expect(page.locator('h1')).toContainText('CHECK WHAT YOU HEARD')
})

test('an answer keeps its exact words and gets an explanation beside it', async ({ page }) => {
  await page.goto('/')
  await expectAppRendered(page)
  await page.locator('#search-input').fill('What do I need to vote?')
  await page.locator('form[role="search"] button[type="submit"]').click()
  await expect(page.getByText(ANSWER).first()).toBeVisible()
  await expect(page.getByTestId('words-explained')).toContainText('the card INEC gives you so that you can vote')
  await expect(page.getByTestId('words-explained')).toContainText('BVAS')
  const scan = await new AxeBuilder({ page }).include('#search-results-section').withTags(['wcag2a', 'wcag2aa']).analyze()
  expect(scan.violations.map((v) => `${v.id}: ${v.nodes[0].html}`)).toEqual([])
})
