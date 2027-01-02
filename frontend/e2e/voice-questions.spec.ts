import { devices, expect, test, type Page } from '@playwright/test'
import { setHost } from './support/helpers'
import { FILES, PREPARED, instrument, stubVoiceApi, watchConsole, withMic } from './support/fakeMic'
import { givePerson, inPage, say, scriptApi } from './support/person'

/** The backup for mishearing: five questions to tap, and a yes or no to tap under "Did you mean…?". */

const orb = (page: Page) => page.getByTestId('voice-orb')
const phase = (page: Page, value: string | RegExp) => expect(orb(page)).toHaveAttribute('data-phase', value, { timeout: 15_000 })
const toTap = (page: Page) => page.getByRole('group', { name: 'Or tap a question' }).getByRole('button')
const open = async (page: Page) => {
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
}

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Runs in its own Chromium; phone sizes are set in the test')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

test('a tapped question is answered without ever opening the microphone', () => withMic(FILES.silence, { grant: false }, async (page, context) => {
  const errors = watchConsole(page)
  await instrument(page)
  const calls = await stubVoiceApi(context)
  const asked: Array<Record<string, unknown>> = []
  page.on('request', (request) => { if (request.url().endsWith('/qa/ask')) asked.push(request.postDataJSON()) })
  await open(page)
  await expect(toTap(page)).toHaveText(PREPARED.en.questions)
  await toTap(page).nth(3).click()
  await expect(page.locator('.voice-transcript')).toContainText(PREPARED.en.questions[3])
  await expect(page.locator('.voice-answer')).toContainText('Polls open at 8:30 am.')
  await phase(page, 'idle')
  expect(asked).toEqual([{ text: PREPARED.en.questions[3], selected_language: 'en', entered_by: 'voice', transcript_confirmed: true }])
  await expect(toTap(page)).toHaveCount(0) // a good answer needs no way out
  await expect(page.getByTestId('voice-mic')).toContainText('Microphone off')
  expect(await page.evaluate(() => (window as unknown as { __gumCalls: number }).__gumCalls)).toBe(0)
  expect(calls.filter((path) => path.endsWith('/voice/transcribe'))).toHaveLength(0)
  expect(errors).toEqual([])
}))

for (const [name, viewport] of [['small phone', { width: 320, height: 568 }], ['Pixel 7', devices['Pixel 7'].viewport], ['laptop', { width: 1280, height: 720 }]] as const) {
  test(`${name}: every question can be reached and tapped, in all five languages`, () => withMic(FILES.silence, { device: { viewport, hasTouch: true } }, async (page, context) => {
    await stubVoiceApi(context)
    for (const language of Object.keys(PREPARED)) {
      // The first questions on the screen are the English ones, so give each language its turn there.
      await page.route('**/api/v1/voice/status**', (route) => route.fulfill({ json: { data: {
        available: true, mode: 'online_only', code: null, message: null, speech_languages: ['en'], max_upload_bytes: 5_000_000,
        wake_phrase: 'hey infotrust', prepared: { en: PREPARED[language] }, replies: { greeting: null, thanks: null },
      } } }))
      await open(page)
      await expect(toTap(page)).toHaveText(PREPARED[language].questions)
      for (const item of [page.getByRole('button', { name: 'Close voice mode' }), orb(page), ...(await toTap(page).all()),
        page.getByRole('button', { name: 'Type instead' }), page.getByText('Privacy', { exact: true })]) {
        await item.scrollIntoViewIfNeeded()
        const box = (await item.boundingBox())!
        expect(box.x).toBeGreaterThanOrEqual(0)
        expect(box.x + box.width).toBeLessThanOrEqual(viewport.width)
        expect(box.y).toBeGreaterThanOrEqual(0)
        expect(box.y + box.height).toBeLessThanOrEqual(viewport.height + 1)
      }
      for (const button of await toTap(page).all()) expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(36)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width)
      await orb(page).scrollIntoViewIfNeeded()
      await page.screenshot({ path: test.info().outputPath(`${language}.png`) })
      await page.unroute('**/api/v1/voice/status**')
    }
  }))
}

test('"Did you mean…?" is answered with a tap, and after a no the five questions are there in that language', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(90_000)
  const question = PREPARED.ha.questions[0]
  const check = `Shin kana nufin: “${question}”`
  const near = { transcript: 'Yaushe ne zaben shugaba kasar?', language: 'ha', meant: { question, check } }
  const log = await scriptApi(context, [near, near], { replySeconds: 1 })
  await givePerson(page)
  await open(page)
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1], { timeout: 15_000 }).toBe('off')
  const yesOrNo = page.getByRole('group', { name: 'Yes or no' }).getByRole('button')
  for (const [index, asked] of [[1, 1], [0, 3]] as const) {
    await phase(page, 'listening')
    await page.waitForTimeout(600)
    await say(page, 'question')
    await expect(yesOrNo).toHaveText([PREPARED.ha.yes, PREPARED.ha.no], { timeout: 15_000 })
    await expect(toTap(page)).toHaveCount(0)
    await yesOrNo.nth(index).click()
    await expect(yesOrNo).toHaveCount(0)
    if (index === 1) await expect(toTap(page)).toHaveText(PREPARED.ha.questions)
    await expect.poll(() => log.asked.length).toBe(asked)
  }
  expect(log.asked[2]).toMatchObject({ text: question, selected_language: 'ha' })
  await expect(page.locator('.voice-answer')).toContainText(`Answer 3 to: ${question}`)
}))
