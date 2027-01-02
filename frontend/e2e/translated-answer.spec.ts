import { readFileSync } from 'node:fs'
import { expect, test, type BrowserContext, type Locator, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { expectAppRendered, setHost, stubApi, stubFont, waitForActiveWorker } from './support/helpers'

// The card of an answer in Pidgin, Hausa, Yoruba or Igbo: the translation is the main text, the
// English stands under it, and the small words around them are in the same language. The server is
// a stand-in. The texts are InfoTrust's prepared answers, joined to make them long.

interface Words { question: string; said: string[]; headline?: string; caveats?: string[]; labels?: Record<string, string> }
const FIVE = JSON.parse(readFileSync(new URL('./fixtures/five-languages.json', import.meta.url), 'utf8')) as Record<string, Words>
const TRANSLATED = ['pcm', 'ha', 'yo', 'ig'] as const
const ENGLISH = FIVE.en.said
const NOTICES = ['This is a serious election matter. Check the official source before acting on it.', 'This answer was translated automatically and may not be exact. The English version is shown too.']
const SOURCES = ['s1', 's2'].map((evidence_id, i) => ({ evidence_id, kind: 'official_source', publisher: 'Independent National Electoral Commission (INEC)', url: `https://www.inecnigeria.org/page-${i + 1}`, published_at: null, retrieved_at: '2026-12-18T13:00:00Z', superseded: false, version_number: 1 }))

const speech = (language: string) => ({ text: 'x', language, speech_token: 't' })

function answerIn(language: string, more: Record<string, unknown> = {}) {
  const { said, headline, caveats, labels, question } = FIVE[language]
  const english = language === 'en'
  return {
    schema_version: 'qa-0.1', question_id: 'q', original_question: question, original_language: language, language_source: 'detected', outcome: 'answered',
    headline: { text: 'According to official sources', lang: 'en' },
    statements: ENGLISH.map((text, i) => ({ text: { text, lang: 'en' }, translation: english ? null : { text: said[i], lang: language }, source_ids: [SOURCES[i].evidence_id], outdated: false })),
    sources: SOURCES, display: [], speech: english ? speech('en') : null,
    caveats: (english ? NOTICES.slice(0, 1) : NOTICES).map((text, i) => ({ key: ['high_impact', 'machine_translation'][i], text: { text, lang: 'en' } })),
    local: english ? null : { language, headline, clarifications: [], caveats, answer: said.join(' '), labels },
    ...more,
  }
}

async function serve(context: BrowserContext, answer: unknown, common: unknown[] = []) {
  const server = { offline: false }
  await stubApi(context, 'healthy')
  await stubFont(context)
  await context.route('**/api/v1/qa/ask', (route) => route.fulfill({ json: { data: answer } }))
  await context.route('**/api/v1/saved-answers/common', (route) => route.fulfill({ json: { data: { answers: common } } }))
  await context.route('**/api/**', (route) => (server.offline ? route.abort('internetdisconnected') : route.fallback()))
  return server
}

async function ask(page: Page, question: string) {
  await page.locator('#search-input').fill(question)
  await page.getByRole('button', { name: /check claim/i }).click()
}

async function open(page: Page) {
  await page.goto('/')
  await expectAppRendered(page)
}

const card = (page: Page) => page.getByTestId('translated-answer')
const saved = (page: Page) => page.getByTestId('saved-answer')

/** Size and weight of every piece of text in the card, and whether it is the translation. */
const texts = (box: Locator) =>
  box.evaluate((root) => {
    const found: Array<{ text: string; main: boolean; size: number; weight: number; line: number }> = []
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      if (!node.textContent?.trim()) continue
      const at = node.parentElement!
      const style = getComputedStyle(at)
      found.push({ text: node.textContent, main: Boolean(at.closest('[data-testid="translated-text"]')), size: parseFloat(style.fontSize), weight: Number(style.fontWeight), line: parseFloat(style.lineHeight) })
    }
    return found
  })

async function expectTranslatedCard(box: Locator, language: string) {
  const { said, caveats, labels, question } = FIVE[language] as Required<Words>
  await expect(box.getByTestId('translated-text')).toHaveText(said)
  await expect(box.getByTestId('english-text')).toHaveText(ENGLISH.map((text) => `English: ${text}`))
  const all = await texts(box)
  const main = all.filter((piece) => piece.main)
  const rest = all.filter((piece) => !piece.main)
  const size = Math.min(...main.map((piece) => piece.size))
  const weight = Math.min(...main.map((piece) => piece.weight))
  expect(rest.filter((piece) => piece.size >= size || piece.weight >= weight)).toEqual([])
  expect(Math.min(...main.map((piece) => piece.line / piece.size))).toBeGreaterThanOrEqual(1.5) // room for marks above and below

  const { listen, ...shown } = labels
  for (const text of Object.values(shown)) await expect(box.getByText(text).first(), text).toBeVisible()
  for (const text of ['Your answer', 'From official documents', 'We never guess', 'Answer for', 'What these words mean', 'Where this came from', 'Official Source', 'Notice'])
    if (!Object.values(labels).includes(text)) await expect(box.getByText(new RegExp(text)), text).toHaveCount(0)
  await expect(box).toContainText(question)
  await expect(box.getByTestId('words-explained')).toContainText(`${labels.words_meaning} (English)`)
  await expect(box.getByTestId('words-explained')).toContainText('PVC: ')
  for (const caveat of caveats) await expect(box).toContainText(`${labels.notice}: ${caveat}`)
  await expect(box.getByRole('link', { name: 'Independent National Electoral Commission (INEC)' })).toHaveCount(2)

  // Nothing is cut off or sticks out, also with long words and accent marks.
  expect(await box.evaluate((root) => [root, ...root.querySelectorAll<HTMLElement>('*')]
    .filter((at) => at.scrollWidth > at.clientWidth + 1 && getComputedStyle(at).display !== 'inline' && !(at instanceof SVGElement))
    .map((at) => at.outerHTML.slice(0, 120)))).toEqual([])
  expect(await box.evaluate((root) => root.getBoundingClientRect().right <= document.documentElement.clientWidth)).toBe(true)
}

test.beforeEach(async ({ request }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

for (const language of TRANSLATED) {
  test(`an answer in ${language}: the translation is the main text, online and saved`, async ({ page, context }, info) => {
    const server = await serve(context, answerIn(language))
    await open(page)
    await ask(page, FIVE[language].question)
    await expectTranslatedCard(card(page), language)
    await expect(card(page).getByRole('button')).toHaveCount(0) // no "Listen" without a voice
    await info.attach(language, { body: await card(page).screenshot(), contentType: 'image/png' })
    const { violations } = await new AxeBuilder({ page }).include('[data-testid="translated-answer"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    expect(violations.map((v) => [v.id, v.nodes.map((n) => n.html)])).toEqual([])
    const online = (await card(page).innerText()).split('\n').filter((line) => line.trim())

    // The smallest phones.
    const viewport = page.viewportSize()!
    await page.setViewportSize({ width: 320, height: 640 })
    await expectTranslatedCard(card(page), language)
    await page.setViewportSize(viewport)

    await expect(page.getByTestId('save-note')).toContainText('You can read it without internet')
    await waitForActiveWorker(page, 'infotrust-shell-')
    server.offline = true
    await context.setOffline(true)
    await page.reload()
    await expectAppRendered(page)
    await ask(page, FIVE[language].question)
    await expectTranslatedCard(saved(page), language)
    const offline = (await saved(page).innerText()).split('\n').filter((line) => line.trim())
    expect(offline[0]).toMatch(/^Saved on \d{1,2} \w+ 20\d\d\. This may have changed\.$/)
    expect(offline.slice(1).map((line) => line.replace(/ · read by InfoTrust on .*$/i, ''))).toEqual(online)
  })
}

test('an English answer keeps its own card', async ({ page, context }) => {
  await serve(context, answerIn('en'))
  await open(page)
  await ask(page, FIVE.en.question)
  for (const text of ['Your answer', 'From official documents', 'We never guess', 'Answer for: ', 'What these words mean', 'Where this came from (2)', 'Notice:'])
    await expect(page.getByText(text).first(), text).toBeVisible()
  await expect(page.getByRole('button', { name: 'Listen to this answer (online)' })).toHaveText('Listen')
  await expect(page.getByText(ENGLISH[0])).toHaveCount(1)
  await expect(page.getByText('English:')).toHaveCount(0)
  await expect(card(page)).toHaveCount(0)
})

test('without an accepted translation the answer is shown in English, in the English card', async ({ page, context }) => {
  const english = answerIn('en')
  const { headline, labels } = FIVE.yo
  await serve(context, answerIn('yo', { statements: english.statements, speech: speech('en'), local: { language: 'yo', headline, clarifications: [], caveats: FIVE.yo.caveats, answer: null, labels } }))
  await open(page)
  await ask(page, FIVE.yo.question)
  await expect(page.getByText(ENGLISH[0])).toHaveCount(1)
  await expect(page.getByText('Your answer', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Listen to this answer (online)' })).toBeVisible() // it speaks English
  await expect(card(page)).toHaveCount(0)
})

test('"Listen" is there only if it speaks the language of the main text', async ({ page, context }) => {
  await serve(context, answerIn('ha', { speech: speech('en') }))
  await open(page)
  await ask(page, FIVE.ha.question)
  await expect(card(page)).toBeVisible()
  await expect(card(page).getByRole('button')).toHaveCount(0)

  await context.unroute('**/api/v1/qa/ask')
  await context.route('**/api/v1/qa/ask', (route) => route.fulfill({ json: { data: answerIn('ha', { speech: speech('ha') }) } }))
  await ask(page, FIVE.ha.question)
  await expect(card(page).getByRole('button', { name: FIVE.ha.labels!.listen, exact: true })).toBeVisible()
})

test('a saved common answer with a recording in its own language has the same card', async ({ page, context }) => {
  const { question, said, labels } = FIVE.ig
  const common = [{ id: 'hours.ig', language: 'ig', questions: [question], text: said[0], english: ENGLISH[0], sources: [SOURCES[0]], labels, recording_url: '/recordings/hours.ig.wav' }]
  const server = await serve(context, null, common)
  await open(page)
  await waitForActiveWorker(page, 'infotrust-shell-')
  await page.getByRole('button', { name: 'My past questions' }).first().click()
  await page.getByRole('dialog').getByRole('button', { name: question }).click()
  await expect(saved(page).getByTestId('translated-text')).toHaveText(said[0])
  await expect(saved(page).getByTestId('english-text')).toHaveText(`English: ${ENGLISH[0]}`)
  await expect(saved(page)).toContainText(labels!.where_from)
  await expect(saved(page).getByRole('button', { name: labels!.listen })).toBeVisible()
  expect(server.offline).toBe(false)
})
