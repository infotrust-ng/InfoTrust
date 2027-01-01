import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { chromium, expect, test, type BrowserContext, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { expectAppRendered, setHost, stubApi, stubFont, waitForActiveWorker, watchErrors } from './support/helpers'

// Saved answers in a real browser with the network switched off. The server is a stand-in:
// these tests are about what is saved and shown, not about the quality of answers.

const SOURCE = { evidence_id: 's1', kind: 'official_source', publisher: 'INEC', url: 'https://www.inecnigeria.org/elections/calendar', published_at: null, retrieved_at: '2026-12-18T13:00:00Z', superseded: false, version_number: 2 }
const DATE = 'The presidential election is on 16 January 2027.'
const FIVE = {
  en: { asked: 'When is the presidential election?', again: 'What is the date of the presidential election?', other: 'When is the governorship election?', said: null },
  pcm: { asked: 'When dem go do presidential election?', again: 'Wetin be the date of presidential election?', other: 'When dem go do governorship election?', said: 'Presidential election go hold on 16 January 2027.' },
  ha: { asked: 'Yaushe ne zaɓen shugaban ƙasa?', again: 'Wace rana ce za a yi zaɓen shugaban ƙasa?', other: 'Yaushe ne zaɓen gwamna?', said: 'Za a gudanar da zaɓen shugaban ƙasa ranar 16 ga Janairu, 2027.' },
  yo: { asked: 'Ìgbà wo ni ìdìbò ààrẹ?', again: 'Ọjọ́ wo ni ìdìbò ààrẹ?', other: 'Ìgbà wo ni ìdìbò gómìnà?', said: 'Ìdìbò ààrẹ yóò wáyé ní ọjọ́ 16 oṣù January, ọdún 2027.' },
  ig: { asked: 'Kedu mgbe a ga-eme ntuli aka onyeisi ala?', again: 'Kedu ụbọchị ntuli aka onyeisi ala?', other: 'Kedu mgbe a ga-eme ntuli aka gọvanọ?', said: "A ga-eme ntuli aka onyeisi ala n'abalị 16 nke ọnwa Jenụwarị, afọ 2027." },
} as const

const answer = (text: string, more: Record<string, unknown> = {}, said: string | null = null, language = 'en') => ({
  schema_version: '1', question_id: 'q', original_question: 'x', original_language: language, language_source: 'detected', outcome: 'answered',
  headline: { text: 'According to official sources', lang: 'en' },
  statements: [{ text: { text, lang: 'en' }, translation: said ? { text: said, lang: language } : null, source_ids: ['s1'], outdated: false }],
  sources: [SOURCE], caveats: [{ key: 'high_impact', text: { text: 'Please check with INEC before you act.', lang: 'en' } }], display: [], speech: null, ...more,
})

interface Server {
  asked: string[]
  checked: string[][]
  answers: Record<string, unknown>
  gone: string[]
  changedAt: string | null
  common: unknown[]
  offline: boolean
  /** Milliseconds before a question is answered. */
  slow: number
}

const COMMON = [{ id: 'hours.en', language: 'en', questions: ['What time do polling units open and close?', 'What time does voting start and end?'], text: 'Voting starts at 8:30 in the morning and ends at 2:30 in the afternoon.', english: 'Voting starts at 8:30 in the morning and ends at 2:30 in the afternoon.', sources: [{ ...SOURCE, evidence_id: 's2' }], recording_url: null }]

async function serve(context: BrowserContext, more: Partial<Server> = {}): Promise<Server> {
  const server: Server = { asked: [], checked: [], answers: {}, gone: [], changedAt: null, common: COMMON, offline: false, slow: 0, ...more }
  for (const [language, item] of Object.entries(FIVE)) server.answers[item.asked] ??= answer(DATE, {}, item.said, language)
  await stubApi(context, 'healthy')
  await stubFont(context)
  await context.route('**/api/v1/qa/ask', async (route) => {
    const { text } = route.request().postDataJSON() as { text: string }
    server.asked.push(text)
    if (server.slow) await new Promise((resolve) => setTimeout(resolve, server.slow))
    if (server.offline) return route.abort('internetdisconnected')
    const found = server.answers[text]
    return found ? route.fulfill({ json: { data: found } }) : route.fulfill({ json: { data: answer('', { outcome: 'insufficient_evidence', statements: [], sources: [] }) } })
  })
  await context.route('**/api/v1/saved-answers/common', (route) => route.fulfill({ json: { data: { answers: server.common } } }))
  await context.route('**/api/v1/saved-answers/check', (route) => {
    server.checked.push((route.request().postDataJSON() as { evidence_ids: string[] }).evidence_ids)
    return route.fulfill({ json: { data: { gone: server.gone, changed_at: server.changedAt, now: new Date().toISOString() } } })
  })
  // The stand-in answers inside the test tool, before the network, so it must be cut off as well.
  await context.route('**/api/**', (route) => (server.offline ? route.abort('internetdisconnected') : route.fallback()))
  return server
}

/** Switches the network off or on: for the page, its service worker and the stand-in server. */
async function network(context: BrowserContext, server: Server, on: boolean) {
  server.offline = !on
  await context.setOffline(!on)
}

/** Everything in the browser's own database of questions and answers. */
const stored = (page: Page, store: string) =>
  page.evaluate(
    (name) =>
      new Promise<unknown[]>((resolve) => {
        const open = indexedDB.open('infotrust-answers')
        open.onerror = () => resolve([])
        open.onsuccess = () => {
          if (!open.result.objectStoreNames.contains(name)) return resolve([])
          const all = open.result.transaction(name).objectStore(name).getAll()
          all.onsuccess = () => { open.result.close(); resolve(all.result.map((entry) => entry.data)) }
        }
      }),
    store,
  ) as Promise<Array<Record<string, any>>>

async function open(page: Page) {
  await page.goto('/')
  await expectAppRendered(page)
}

async function ask(page: Page, question: string) {
  await page.locator('#search-input').fill(question)
  await page.getByRole('button', { name: /check claim/i }).click()
}

const reply = (page: Page) => page.getByTestId('offline-answer')
const card = (page: Page) => page.getByTestId('saved-answer')
const list = (page: Page) => page.getByRole('dialog', { name: 'My past questions' })
const openList = async (page: Page) => {
  await page.getByRole('button', { name: 'My past questions' }).first().click()
  await expect(list(page)).toBeVisible()
}

/** Asks online, and waits until the answer is on the device and the app can start offline. */
async function saveOne(page: Page, question: string) {
  await ask(page, question)
  await expect(page.getByTestId('save-note')).toContainText('You can read it without internet')
  await waitForActiveWorker(page, 'infotrust-shell-')
}

test.beforeEach(async ({ request }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

for (const [language, item] of Object.entries(FIVE)) {
  test(`offline after a reload (${language}): the same question, a similar one, and another election`, async ({ page, context }) => {
    const server = await serve(context)
    const watch = watchErrors(page)
    await open(page)
    await saveOne(page, item.asked)
    await network(context, server, false)
    await page.reload()
    await expectAppRendered(page)

    // The same question, in capitals and without the question mark.
    await ask(page, item.asked.toLocaleUpperCase().replace('?', ' '))
    await expect(card(page)).toContainText(item.said ?? DATE)
    await expect(card(page)).toContainText(DATE) // the English text too
    await expect(page.getByTestId('saved-answer-age')).toHaveText(/^Saved on \d{1,2} \w+ 20\d\d\. This may have changed\.$/)
    await expect(card(page)).toContainText('INEC')
    await expect(card(page)).toContainText('Please check with INEC before you act.')

    // A similar one is asked about first, with the saved question on the screen.
    await ask(page, item.again)
    await expect(reply(page)).toContainText('Is this what you asked before?')
    await expect(reply(page)).toContainText(item.asked)
    await expect(card(page)).toHaveCount(0)
    await page.getByRole('button', { name: 'Yes, show the saved answer' }).click()
    await expect(card(page)).toContainText(item.said ?? DATE)

    // Another election is another question.
    await ask(page, item.other)
    await expect(reply(page)).toContainText('We have no saved answer to this question. We will not guess one.')
    await expect(reply(page)).toContainText(item.other)
    await expect(card(page)).toHaveCount(0)
    expect(server.asked).toEqual([item.asked])
    expect(watch.uncaught()).toEqual([])
  })
}

test('closed and opened again without internet: the answers, the list and the waiting question are there', async ({}, info) => {
  const folder = mkdtempSync(join(tmpdir(), 'infotrust-profile-'))
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, baseURL, launchOptions } = info.project.use
  const start = () => chromium.launchPersistentContext(folder, { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, baseURL, serviceWorkers: 'allow', ...launchOptions })
  try {
    let context = await start()
    let server = await serve(context)
    let page = await context.newPage()
    await open(page)
    await saveOne(page, FIVE.ha.asked)
    await network(context, server, false)
    await ask(page, 'Who can vote?')
    await expect(page.getByTestId('offline-kept')).toContainText('We kept your question')
    await context.close()

    context = await start() // the browser was closed altogether
    server = await serve(context)
    await network(context, server, false)
    page = await context.newPage()
    await open(page)
    await openList(page)
    await expect(list(page)).toContainText('Who can vote?')
    await list(page).getByRole('button', { name: FIVE.ha.asked }).click()
    await expect(card(page)).toContainText(FIVE.ha.said)
    await expect(card(page)).toContainText('This may have changed.')
    await context.close()
  } finally {
    rmSync(folder, { recursive: true, force: true })
  }
})

test('a question without a saved answer is kept, and one tap sends it when the internet is back', async ({ page, context }) => {
  const server = await serve(context)
  server.answers['Who can vote?'] = answer('Every registered voter with a PVC can vote.')
  await open(page)
  await waitForActiveWorker(page, 'infotrust-shell-')
  await network(context, server, false)
  await ask(page, 'Who can vote?')
  await expect(reply(page)).toContainText('You have no internet now.')
  await expect(page.locator('#search-input')).toHaveValue('Who can vote?')
  await expect(page.getByRole('button', { name: 'Send when you are back online' })).toBeDisabled()
  await page.reload()
  await expectAppRendered(page)
  await expect(page.getByTestId('waiting-question')).toHaveCount(0) // still offline
  await network(context, server, true)
  await expect(page.getByTestId('waiting-question')).toContainText('Who can vote?')
  expect(server.asked).toEqual([]) // never sent by itself
  await page.getByTestId('waiting-question').getByRole('button', { name: 'Send my question now' }).click()
  await expect(page.getByText('Every registered voter with a PVC can vote.').first()).toBeVisible()
  expect(server.asked).toEqual(['Who can vote?'])
  await expect.poll(() => stored(page, 'waiting')).toEqual([])
})

test('online, but the server cannot be reached: the saved answer is shown', async ({ page, context }) => {
  const server = await serve(context)
  await open(page)
  await saveOne(page, FIVE.en.asked)
  await context.unroute('**/api/v1/qa/ask')
  await context.route('**/api/v1/qa/ask', (route) => route.fulfill({ status: 502, contentType: 'text/html', body: '<html>Bad gateway</html>' }))
  await ask(page, FIVE.en.asked)
  await expect(reply(page)).toContainText('We could not connect to InfoTrust.')
  await expect(card(page)).toContainText(DATE)
  await expect(card(page).getByRole('button', { name: 'Ask again for the newest answer' })).toBeVisible()

  // A network's own page instead of InfoTrust, as when the data is used up.
  await context.unroute('**/api/v1/qa/ask')
  await context.route('**/api/v1/qa/ask', (route) => route.fulfill({ contentType: 'text/html', body: '<html>Your data is finished</html>' }))
  await ask(page, 'Who can vote?')
  await expect(reply(page)).toContainText('We have no saved answer to this question.')
  await expect(page.getByTestId('offline-kept')).toContainText('We kept your question')
  // One way to ask once more, beside what went wrong.
  await expect(page.getByRole('alert').getByRole('button', { name: 'Try again' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send my question now' })).toHaveCount(0)
})

test('a signal that carries nothing: the page does not wait for the font', async ({ page, context }) => {
  await serve(context)
  let arrive = () => {}
  const arrived = new Promise<void>((resolve) => { arrive = resolve })
  await context.route('https://fonts.googleapis.com/**', async (route) => {
    await arrived
    await route.fulfill({ contentType: 'text/css', body: ':root{--font-loaded:1}' })
  })
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.locator('#root h1').first()).toBeVisible({ timeout: 8_000 })
  await expect(page.locator('#search-input')).toBeEditable()
  arrive() // the signal is back: the font is used after all
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--font-loaded'))).toBe('1')
})

test('the font is used when it loads at once', async ({ page, context }) => {
  await serve(context)
  await context.route('https://fonts.googleapis.com/**', (route) => route.fulfill({ contentType: 'text/css', body: ':root{--font-loaded:1}' }))
  await open(page)
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--font-loaded'))).toBe('1')
})

test('a slow answer: the saved one is shown after 5 seconds, and the new one takes its place', async ({ page, context }) => {
  const server = await serve(context)
  await open(page)
  await saveOne(page, FIVE.ha.asked)
  server.slow = 8_000
  server.answers[FIVE.ha.asked] = answer('The presidential election is on 20 February 2027.')
  const asked = Date.now()
  await ask(page, FIVE.ha.asked)
  await expect(card(page)).toContainText(FIVE.ha.said, { timeout: 7_000 })
  expect(Date.now() - asked).toBeGreaterThan(4_500)
  await expect(reply(page)).toContainText('Still checking for a newer answer.')
  await expect(page.getByTestId('saved-answer-age')).toHaveText(/^Saved on \d{1,2} \w+ 20\d\d\. This may have changed\.$/)
  await expect(page.getByTestId('change-note')).toHaveText(/^The answer has changed\. Use this new one\. The saved one was from \d{1,2} \w+ 20\d\d\.$/, { timeout: 7_000 })
  await expect(page.getByText('The presidential election is on 20 February 2027.').first()).toBeVisible()
  await expect(card(page)).toHaveCount(0)
  await expect.poll(async () => (await stored(page, 'answers')).map((a) => a.statements[0].english)).toEqual(['The presidential election is on 20 February 2027.'])

  // Asked again: this time nothing has changed.
  await ask(page, FIVE.ha.asked)
  await expect(card(page)).toBeVisible({ timeout: 7_000 })
  await expect(page.getByTestId('change-note')).toContainText('It has not changed.', { timeout: 7_000 })
})

test('a slow answer to a similar question: still a question first, and "no" waits for the new answer', async ({ page, context }) => {
  const server = await serve(context)
  server.answers[FIVE.en.again] = answer(DATE)
  await open(page)
  await saveOne(page, FIVE.en.asked)
  server.slow = 9_000
  await ask(page, FIVE.en.again)
  await expect(reply(page)).toContainText('Is this what you asked before?', { timeout: 7_000 })
  await expect(reply(page)).toContainText('Still checking for a newer answer.')
  await expect(card(page)).toHaveCount(0)
  await page.getByRole('button', { name: 'No, my question is different' }).click()
  await expect(reply(page)).toHaveCount(0)
  await expect(page.getByText('Still checking…')).toBeVisible()
  await expect(page.getByText(DATE).first()).toBeVisible({ timeout: 7_000 })
  await expect(page.getByTestId('change-note')).toHaveCount(0) // no saved answer was read
  await expect.poll(() => stored(page, 'waiting')).toEqual([])
})

test('a slow answer that never comes: the saved one stays, and the page says so', async ({ page, context }) => {
  const server = await serve(context)
  await open(page)
  await saveOne(page, FIVE.en.asked)
  server.slow = 7_500
  await ask(page, FIVE.en.asked)
  await expect(reply(page)).toContainText('Still checking for a newer answer.', { timeout: 7_000 })
  server.offline = true // the connection breaks before the answer arrives
  await expect(reply(page)).toContainText('We could not connect to InfoTrust.', { timeout: 7_000 })
  await expect(card(page)).toContainText(DATE)
  await expect(page.getByTestId('change-note')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test("INEC's own number can be read offline, and the same number typed by the person is not saved", async ({ page, context }) => {
  const server = await serve(context)
  const line = 'You can call INEC on +234 908 444 4333.'
  const withLine = answer(line, { statements: [{ text: { text: line, lang: 'en' }, translation: null, source_ids: ['s1'], outdated: false, source_numbers: ['2349084444333'] }] })
  const typed = 'Is +234 908 444 4333 the number of INEC?'
  server.answers['How do I call INEC?'] = server.answers[typed] = withLine
  await open(page)
  await saveOne(page, 'How do I call INEC?')
  await ask(page, typed)
  await expect(page.getByTestId('save-note')).toContainText('We did not save this.')
  expect((await stored(page, 'answers')).map((a) => a.question)).toEqual(['How do I call INEC?'])
  await network(context, server, false)
  await page.reload()
  await ask(page, 'How do I call INEC?')
  await expect(card(page)).toContainText(line)
})

test('errors, questions back and "not found" are not saved', async ({ page, context }) => {
  const server = await serve(context)
  server.answers['When is it?'] = answer('', { outcome: 'needs_clarification', statements: [], sources: [], headline: 'Which election do you mean?' })
  await open(page)
  await ask(page, 'When is it?')
  await expect(page.getByText('Which election do you mean?')).toBeVisible()
  await ask(page, 'Something unknown')
  await expect.poll(() => server.asked.length).toBe(2)
  await expect(page.getByRole('button', { name: /check claim/i })).toBeEnabled()
  expect(await stored(page, 'answers')).toEqual([])
  await expect(page.getByTestId('save-note')).toHaveCount(0)
})

test('common answers are saved on the first visit and work offline', async ({ page, context }) => {
  const server = await serve(context)
  await open(page)
  await waitForActiveWorker(page, 'infotrust-shell-')
  await expect.poll(() => stored(page, 'common').then((all) => all.length), { timeout: 15_000 }).toBe(1)
  await network(context, server, false)
  await page.reload()
  await expectAppRendered(page)
  await ask(page, 'what time does voting start and end')
  await expect(reply(page)).toContainText('This is an answer that we saved for you.')
  await expect(card(page)).toContainText('8:30 in the morning')
  await openList(page)
  await expect(list(page)).toContainText('Common questions')
  expect(server.asked).toEqual([])
})

test('the old answer about collecting voter cards is not saved, and one from before is removed', async ({ page, context }) => {
  const question = 'When does PVC collection end?'
  const server = await serve(context)
  server.answers[question] = answer('PVC collection will end on Thursday, 31st December, 2026.')
  await open(page)
  await ask(page, question)
  await expect(page.getByTestId('save-note')).toContainText('Its date may be old')
  expect(await stored(page, 'answers')).toEqual([])

  // An answer that an earlier version had saved.
  await page.evaluate((entry) => new Promise<void>((resolve) => {
    const open = indexedDB.open('infotrust-answers')
    open.onsuccess = () => {
      const tx = open.result.transaction('answers', 'readwrite')
      tx.objectStore('answers').put({ data: entry, syncedAt: entry.savedAt }, entry.key)
      tx.oncomplete = () => { open.result.close(); resolve() }
    }
  }), {
    key: 'when does pvc collection end', question, wordings: [], language: 'en', headline: '', partial: false, caveats: [], sources: [SOURCE],
    statements: [{ text: 'PVC collection will end on Thursday, 31st December, 2026.', english: 'PVC collection will end on Thursday, 31st December, 2026.', sourceIds: ['s1'], outdated: false }],
    savedAt: '2026-12-30T10:00:00.000Z', checkedAt: '2026-12-30T10:00:00.000Z',
  })
  await waitForActiveWorker(page, 'infotrust-shell-')
  await network(context, server, false)
  await page.reload()
  await expectAppRendered(page)
  await ask(page, question)
  await expect(reply(page)).toContainText('We have no saved answer to this question.')
  await expect(page.locator('body')).not.toContainText('31st December')
  expect(await stored(page, 'answers')).toEqual([])
})

test('the new last day is kept, and from 8 January the page first says that it is over', async ({ page, context }) => {
  const question = 'When does PVC collection end?'
  const server = await serve(context)
  server.answers[question] = answer('INEC extended the collection of PVCs from Thursday, 31 December 2026 to Thursday, 7 January 2027.')
  await page.clock.install({ time: new Date('2027-01-05T09:00:00Z') })
  await open(page)
  await saveOne(page, question)
  await network(context, server, false)
  await ask(page, question)
  await expect(card(page)).toContainText('7 January 2027')
  await expect(page.getByTestId('saved-answer-passed')).toHaveCount(0)
  await page.clock.setSystemTime(new Date('2027-01-07T23:30:00Z')) // 00:30 on 8 January in Nigeria
  await ask(page, question)
  await expect(page.getByTestId('saved-answer-passed')).toContainText('The last day in this answer is over: 7 January 2027. Please check with INEC for any new date.')
  // Opened again on 8 January without internet: by asking, and from the list. The passed date comes first.
  await page.reload()
  await expectAppRendered(page)
  const passedFirst = async () => {
    const lines = (await card(page).innerText()).split('\n').filter((text) => text.trim())
    expect(lines[0]).toMatch(/^The last day in this answer is over: 7 January 2027\. Please check with INEC for any new date\./)
    expect(lines[1]).toBe('Saved on 5 January 2027. This may have changed.')
    expect(lines.findIndex((text) => text.includes('INEC extended'))).toBeGreaterThan(1)
  }
  await ask(page, question)
  await passedFirst()
  await openList(page)
  await expect(list(page)).toContainText('Its date has passed')
  await list(page).getByRole('button', { name: question }).click()
  await expect(list(page).getByTestId('saved-answer-passed')).toBeVisible()
})

test('online again: a changed date is brought up to date, and a withdrawn source removes the answer', async ({ page, context }) => {
  const server = await serve(context)
  server.answers['Who can vote?'] = answer('Every registered voter with a PVC can vote.', { sources: [{ ...SOURCE, evidence_id: 's9' }], statements: [{ text: 'Every registered voter with a PVC can vote.', translation: null, source_ids: ['s9'], outdated: false }] })
  await open(page)
  await saveOne(page, FIVE.en.asked)
  await saveOne(page, 'Who can vote?')
  await network(context, server, false)
  server.answers[FIVE.en.asked] = answer('The presidential election is on 20 February 2027.')
  server.gone = ['s9']
  server.changedAt = new Date(Date.now() + 1000).toISOString()
  await page.reload()
  await expectAppRendered(page)
  await network(context, server, true)
  await expect.poll(async () => (await stored(page, 'answers')).map((a) => a.statements[0].english), { timeout: 15_000 }).toEqual(['The presidential election is on 20 February 2027.'])
  await expect(page.getByTestId('waiting-question')).toContainText('We removed an old answer.')
  await expect(page.getByTestId('waiting-question')).toContainText('Who can vote?')
  expect(server.checked.flat().every((id) => /^s\d$/.test(id))).toBe(true) // numbers of sources, never a question
  expect(server.asked.filter((text) => text === FIVE.en.asked)).toHaveLength(2)
  expect(server.asked.filter((text) => text === 'Who can vote?')).toHaveLength(1)
})

test('the switch stops saving, and deleting removes everything from the device', async ({ page, context }) => {
  const server = await serve(context)
  await open(page)
  await saveOne(page, FIVE.en.asked)
  await openList(page)
  await list(page).getByRole('switch', { name: 'Save my questions on this device' }).click()
  await expect(list(page)).toContainText('We will not save new questions.')
  await page.keyboard.press('Escape')
  await page.reload()
  await ask(page, FIVE.ig.asked)
  await expect(page.getByText(FIVE.ig.said).first()).toBeVisible()
  await expect(page.getByTestId('save-note')).toHaveCount(0)
  expect((await stored(page, 'answers')).map((a) => a.question)).toEqual([FIVE.en.asked])

  await openList(page)
  await expect(list(page).getByRole('switch')).not.toBeChecked()
  await list(page).getByRole('button', { name: 'Delete my saved questions' }).click()
  await list(page).getByRole('button', { name: 'Yes, delete them' }).click()
  await expect(list(page)).toContainText('We deleted your saved questions and answers.')
  expect([await stored(page, 'answers'), await stored(page, 'waiting')]).toEqual([[], []])
  await page.reload()
  expect(await stored(page, 'answers')).toEqual([])
})

test('a phone number, NIN or voter card number is not saved anywhere on the device', async ({ page, context }) => {
  const server = await serve(context)
  const question = 'My NIN is 12345678901, can I still vote?'
  server.answers[question] = answer('Every registered voter with a PVC can vote.')
  await open(page)
  await ask(page, question)
  await expect(page.getByTestId('save-note')).toContainText('We did not save this.')
  await waitForActiveWorker(page, 'infotrust-shell-')
  await network(context, server, false)
  await ask(page, 'Is the voter card 90F5 B0C7 1A29 5637 482 mine?')
  await expect(page.getByTestId('offline-kept')).toContainText('We did not save your question.')
  const everything = await page.evaluate(async () => {
    const found = [JSON.stringify(localStorage), JSON.stringify(sessionStorage), location.href]
    for (const { name } of await indexedDB.databases())
      await new Promise<void>((resolve) => {
        const open = indexedDB.open(name!)
        open.onsuccess = async () => {
          for (const store of open.result.objectStoreNames)
            await new Promise<void>((next) => {
              const all = open.result.transaction(store).objectStore(store).getAll()
              all.onsuccess = () => { found.push(JSON.stringify(all.result)); next() }
            })
          open.result.close()
          resolve()
        }
      })
    for (const key of await caches.keys()) for (const request of await (await caches.open(key)).keys()) found.push(request.url)
    return found.join('\n')
  })
  expect(everything).not.toMatch(/12345678901|90F5|5637/i)
})

for (const [name, block] of Object.entries({
  blocked: () => {
    IDBFactory.prototype.open = () => { throw new DOMException('denied', 'SecurityError') }
    Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('denied', 'SecurityError') } })
  },
  full: () => {
    IDBObjectStore.prototype.put = () => { throw new DOMException('full', 'QuotaExceededError') }
    Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError') }
  },
})) {
  test(`storage ${name}: answers still come, the page says that nothing is saved, and offline works until it closes`, async ({ page, context }) => {
    const server = await serve(context)
    await page.addInitScript(block)
    const watch = watchErrors(page)
    await open(page)
    await ask(page, FIVE.en.asked)
    await expect(page.getByText(DATE).first()).toBeVisible()
    await expect(page.getByTestId('save-note')).toContainText('We could not save this here.')
    await network(context, server, false)
    await ask(page, FIVE.en.asked)
    await expect(card(page)).toContainText(DATE)
    await ask(page, 'Who can vote?')
    await expect(page.getByTestId('offline-kept')).toContainText('We could not save your question here. Keep this page open')
    await openList(page)
    await expect(list(page)).toContainText('You will lose this list when you close the page.')
    await list(page).getByRole('switch').click()
    await expect(list(page)).toContainText('It works until you close this page.')
    expect(watch.uncaught()).toEqual([])
  })
}

test('voice offline says plainly that it needs the internet and offers typing or the saved questions', async ({ page, context }) => {
  const server = await serve(context)
  await open(page)
  await saveOne(page, FIVE.pcm.asked)
  await network(context, server, false)
  await page.getByRole('button', { name: 'Voice search input (online)' }).click()
  await expect(page.getByText('We need the internet to hear a new question.')).toBeVisible()
  await page.getByRole('button', { name: /talk to infotrust/i }).click()
  const voice = page.getByRole('dialog', { name: 'InfoTrust Voice' })
  await expect(voice).toContainText('We need the internet to hear a new question. You can type it, or open “My past questions”.')
  await expect(voice.getByRole('button', { name: 'Start listening' })).toHaveCount(0)
  await expect(voice.getByRole('button', { name: 'Type instead' })).toBeVisible()
  await voice.getByRole('button', { name: 'My past questions' }).click()
  await expect(voice).toHaveCount(0)
  await expect(list(page)).toContainText(FIVE.pcm.asked)
})

test('an approved recording that was played once also plays offline, and one that was not is not offered', async ({ page, context }) => {
  const sound = Buffer.from('UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=', 'base64')
  const withSound = (id: string, question: string) => ({ ...COMMON[0], id, questions: [question], recording_url: `/recordings/${id}.wav` })
  let fetched = 0
  const server = await serve(context, { common: [withSound('a.en', 'What time do polling units open?'), withSound('b.en', 'What must I bring to vote?')] })
  await context.route('**/recordings/*.wav', (route) => { fetched += 1; return route.fulfill({ contentType: 'audio/wav', body: sound }) })
  await open(page)
  await expect.poll(() => stored(page, 'common').then((all) => all.length), { timeout: 15_000 }).toBe(2)
  await openList(page)
  await list(page).getByRole('button', { name: /What time do polling units open/ }).click()
  await card(page).getByRole('button', { name: 'Listen' }).click()
  await expect.poll(() => stored(page, 'recordings').then((all) => all.length)).toBe(1)
  await network(context, server, false)
  await page.keyboard.press('Escape')
  await openList(page)
  await list(page).getByRole('button', { name: /What time do polling units open/ }).click()
  await expect(card(page).getByRole('button', { name: /Listen|Stop/ })).toBeVisible()
  await list(page).getByRole('button', { name: 'Back to the list' }).click()
  await list(page).getByRole('button', { name: /What must I bring/ }).click()
  await expect(card(page)).toBeVisible()
  await expect(card(page).getByRole('button', { name: 'Listen' })).toHaveCount(0)
  expect(fetched).toBe(1)
})

test('the list, a saved answer and the offline reply have no serious accessibility problems and fit the screen', async ({ page, context }, info) => {
  const server = await serve(context)
  await open(page)
  await saveOne(page, FIVE.yo.asked)
  await network(context, server, false)
  await ask(page, 'Who can vote?')
  const check = async (name: string) => {
    await info.attach(name, { body: await page.screenshot(process.env.SHOTS ? { path: `${process.env.SHOTS}/${info.project.name}-${name}.png` } : {}), contentType: 'image/png' })
    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    expect(violations.filter((v) => v.impact === 'critical' || v.impact === 'serious').map((v) => [name, v.id, v.nodes.map((n) => n.target)])).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), name).toBeLessThanOrEqual(0)
  }
  await expect(reply(page)).toBeVisible()
  await reply(page).scrollIntoViewIfNeeded()
  await check('no-match')
  await ask(page, FIVE.yo.again)
  await expect(reply(page)).toContainText('Is this what you asked before?')
  await check('similar')
  await page.getByRole('button', { name: 'Yes, show the saved answer' }).click()
  await card(page).scrollIntoViewIfNeeded()
  await check('saved-answer')
  await openList(page)
  await check('list')
  await page.keyboard.press('Escape')
  await expect(list(page)).toHaveCount(0)
})
