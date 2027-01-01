import { test, expect, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { setHost } from './support/helpers'
import { FILES, dir, instrument, stubVoiceApi, watchConsole, withMic } from './support/fakeMic'

/**
 * The voice-first orb: the real controller state drives the orb, and the live
 * microphone level moves it. Synthetic microphone only (support/fakeMic.ts);
 * the backend is stubbed, so no provider request is made.
 *
 * The orb listens hands-free, but "Send now" ends the turn manually, which is
 * what these tests use: the fake capture device loops its file, so waiting for
 * a silence threshold would never fire.
 */

const RESULTS = path.join(dir, 'results.json')
const orb = (page: Page) => page.getByTestId('voice-orb')
const dialog = (page: Page) => page.getByRole('dialog', { name: 'InfoTrust Voice' })

async function openVoice(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  await expect(dialog(page)).toBeVisible()
  // The mic is acquired by an explicit gesture, never automatically on open.
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(orb(page)).toHaveAttribute('data-phase', 'listening', { timeout: 15_000 })
}

/** Samples the orb's own reported level (0..1) for `ms`. */
async function sample(page: Page, ms: number) {
  return page.evaluate(async (ms) => {
    const el = document.querySelector('[data-testid="voice-orb"]') as HTMLElement
    const levels: number[] = []
    const end = performance.now() + ms
    while (performance.now() < end) {
      levels.push(Number(el.dataset.level || 0))
      await new Promise((r) => setTimeout(r, 100))
    }
    const mean = levels.reduce((a, b) => a + b, 0) / levels.length
    const sd = Math.sqrt(levels.reduce((a, b) => a + (b - mean) ** 2, 0) / levels.length)
    return { mean, sd, max: Math.max(...levels), peak: Math.max(...levels) }
  }, ms)
}

async function sendNow(page: Page) {
  await page.getByRole('button', { name: 'Send now' }).click()
}

/** The fake microphone repeats its file for ever. A person who waits for the answer is quiet. */
const talking = (page: Page, on: boolean) => page.evaluate((on) => {
  for (const track of (window as any).__tracks as MediaStreamTrack[]) track.enabled = on
}, on)

function save(key: string, value: unknown) {
  const all = fs.existsSync(RESULTS) ? JSON.parse(fs.readFileSync(RESULTS, 'utf8')) : {}
  all[key] = value
  fs.writeFileSync(RESULTS, JSON.stringify(all, null, 2))
}

// The loud test compares against the quiet measurement, so keep file order.
test.describe.configure({ mode: 'serial' })
test.beforeAll(() => fs.rmSync(RESULTS, { force: true }))

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Fake capture flags are set per Chromium launch')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

test('silence: the orb barely moves and an empty turn is not sent to the RAG', () => withMic(FILES.silence, {}, async (page, context) => {
  const errors = watchConsole(page)
  await stubVoiceApi(context)
  await instrument(page)
  await openVoice(page)
  const r = await sample(page, 1500)
  save('silence', r)
  expect(r.peak).toBeLessThan(0.05)
  await sendNow(page)
  await expect(page.getByText(/didn't hear a question/i)).toBeVisible({ timeout: 10_000 })
  await expect(page.getByText('When do polls open?')).toHaveCount(0)
  expect(errors).toEqual([])
}))

test('quiet speech: the orb moves with varying heights and the turn works end to end', () => withMic(FILES.quiet, {}, async (page, context) => {
  const errors = watchConsole(page)
  const calls = await stubVoiceApi(context)
  await instrument(page)
  await openVoice(page)
  const r = await sample(page, 1500)
  save('quiet', r)
  expect(r.peak).toBeGreaterThan(0.01)
  expect(r.sd).toBeGreaterThan(0.001) // varies over time, not a fixed shape

  await sendNow(page)
  const transcript = page.getByText('When do polls open?')
  await expect(transcript).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('Polls open at 8:30 am.').last()).toBeVisible({ timeout: 15_000 })
  await expect(page.getByRole('link', { name: 'INEC' })).toBeVisible()
  await expect(orb(page)).toHaveAttribute('data-phase', /speaking|listening|idle/, { timeout: 15_000 })
  expect(calls.filter((p) => /voice\/transcribe|qa\/ask|voice\/speak/.test(p))).toEqual([
    '/api/v1/voice/speak', // the introduction, before the microphone opens
    '/api/v1/voice/transcribe',
    '/api/v1/qa/ask',
    '/api/v1/voice/speak',
  ])
  expect(errors).toEqual([])
}))

test('a follow-up carries the earlier question, with no working notes on screen', () => withMic(FILES.quiet, {}, async (page, context) => {
  await stubVoiceApi(context)
  const bodies: Array<{ text: string; earlier_questions?: unknown }> = []
  const heard = ['When is the presidential election?', 'What about governorship?', 'When do polls open?']
  let turn = 0
  let release = () => {}
  const checked = new Promise<void>((resolve) => { release = resolve })
  await context.route('**/api/v1/voice/transcribe**', (route) => route.fulfill({ json: { data: { transcript: heard[Math.min(turn++, 2)], language: 'en' } } }))
  await context.route('**/api/v1/qa/ask', async (route) => {
    await checked // keep the thinking screen up until it has been looked at
    const body = route.request().postDataJSON()
    bodies.push(body)
    const follow = body.text.startsWith('What about')
    return route.fulfill({ json: { data: {
      outcome: 'answered',
      ...(follow ? { understood_as: 'When is the governorship election?' } : {}),
      display: [
        { role: 'statement', text: { text: follow ? 'The governorship election is on 6 February 2027.' : 'The presidential election is on 16 January 2027.' } },
        { role: 'source', text: { text: 'Source: INEC, retrieved 18 December 2026.' } },
      ],
      speech: { text: 'According to INEC, the election date.', language: 'en', speech_token: 'v1.9999999999.sig' },
      sources: [],
    } } })
  })
  await instrument(page)
  await openVoice(page)
  await page.waitForTimeout(1500)
  await sendNow(page)
  await expect(page.getByLabel('You said')).toHaveText(/When is the presidential election/, { timeout: 15_000 })
  await talking(page, false)
  await expect(page.locator('.voice-caption > .sr-only')).toHaveText('Checking')
  await expect(page.getByText('Checking approved sources')).toHaveCount(0)
  release()
  // The answer first; the source and its date below it.
  await expect(page.getByText('The presidential election is on 16 January 2027.', { exact: true })).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.voice-answer')).toContainText('retrieved 18 December 2026')
  // The microphone is open again by itself, and the person asks the next question.
  await expect(orb(page)).toHaveAttribute('data-phase', 'listening', { timeout: 15_000 })
  await talking(page, true)
  await page.waitForTimeout(1500)
  await sendNow(page)
  await expect(page.getByLabel('You said')).toHaveText(/What about governorship/, { timeout: 15_000 })
  await talking(page, false)
  await expect(page.getByText(/governorship election is on 6 February 2027/)).toBeVisible({ timeout: 45_000 })
  await expect(page.getByText('Understood as')).toHaveCount(0)
  expect(bodies[0].earlier_questions).toBeUndefined()
  expect(bodies[1].earlier_questions).toEqual([{ question: 'When is the presidential election?', asked_back: null }])
}))

test('loud speech: louder input, one stream, mic released when the overlay closes', () => withMic(FILES.loud, {}, async (page, context) => {
  const errors = watchConsole(page)
  await stubVoiceApi(context)
  await instrument(page)
  await openVoice(page)
  const r = await sample(page, 1500)
  save('loud', r)
  const all = JSON.parse(fs.readFileSync(RESULTS, 'utf8'))
  expect(r.mean).toBeGreaterThan(all.quiet.mean)

  await sendNow(page)
  await expect(page.getByText('Polls open at 8:30 am.').last()).toBeVisible({ timeout: 15_000 })
  await page.screenshot({ path: test.info().outputPath('answer.png') })

  await page.getByRole('button', { name: 'Close voice mode' }).click()
  await expect(dialog(page)).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
  expect(errors).toEqual([])
}))

test('Escape and V: keyboard opens the orb and closes the session', () => withMic(FILES.silence, {}, async (page, context) => {
  await stubVoiceApi(context)
  await page.goto('/')
  await page.keyboard.press('v')
  await expect(dialog(page)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog(page)).toHaveCount(0)
}))

test('closing mid-recording releases the microphone and unmounts the orb', () => withMic(FILES.loud, {}, async (page, context) => {
  await stubVoiceApi(context)
  await instrument(page)
  await openVoice(page)
  await page.getByRole('button', { name: 'Close voice mode' }).click()
  await expect(orb(page)).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
}))

test('reduced motion: the orb does not animate, and voice still works', () => withMic(FILES.quiet, { reducedMotion: 'reduce' }, async (page, context) => {
  await stubVoiceApi(context)
  await openVoice(page)
  await page.waitForTimeout(1200)
  const animation = await orb(page).evaluate((el) => getComputedStyle(el).animationName)
  expect(animation).toBe('none')
  await sendNow(page)
  await expect(page.getByText('Polls open at 8:30 am.').last()).toBeVisible({ timeout: 15_000 })
}))

test('mobile layout stays intact', () => withMic(FILES.quiet, {}, async (page, context) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await stubVoiceApi(context)
  await openVoice(page)
  const box = (await orb(page).boundingBox())!
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(375)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await page.screenshot({ path: test.info().outputPath('mobile.png') })
  await page.getByRole('button', { name: 'Close voice mode' }).click()
}))

test('Stop listening releases the mic and Start listening asks again', () => withMic(FILES.silence, {}, async (page, context) => {
  await stubVoiceApi(context)
  await instrument(page)
  await openVoice(page)
  await page.getByRole('button', { name: 'Stop listening' }).click()
  await expect(orb(page)).not.toHaveAttribute('data-phase', 'listening')
  await expect
    .poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended')))
    .toBe(true)
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(orb(page)).toHaveAttribute('data-phase', 'listening', { timeout: 15_000 })
  await page.getByRole('button', { name: 'Close voice mode' }).click()
}))

test('when the internet drops in a conversation the microphone closes, and it works again afterwards', () => withMic(FILES.silence, {}, async (page, context) => {
  await stubVoiceApi(context)
  await instrument(page)
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  const voice = page.getByRole('dialog', { name: 'InfoTrust Voice' })
  const live = () => page.evaluate(() => (window as any).__tracks.filter((track: MediaStreamTrack) => track.readyState === 'live').length)
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(orb(page)).toHaveAttribute('data-phase', 'listening', { timeout: 15_000 })
  await context.setOffline(true)
  await expect(voice).toContainText('We need the internet to hear a new question.')
  await expect(page.getByTestId('voice-mic')).toHaveText('Microphone off')
  await expect.poll(live).toBe(0)
  await orb(page).click({ force: true }) // a tap opens nothing without internet
  await expect.poll(live).toBe(0)
  await expect(voice.getByRole('group', { name: 'Or tap a question' })).toHaveCount(0) // no question to tap that could not be answered
  await context.setOffline(false)
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(page.getByTestId('voice-mic')).toHaveText('Microphone open', { timeout: 15_000 })
  await page.getByRole('button', { name: 'Close voice mode' }).click()
  await expect.poll(live).toBe(0)
}))

test('Start listening is enabled and asks for the mic when grounded answers are offline', () => withMic(FILES.silence, {}, async (page, context) => {
  await stubVoiceApi(context, { qaAvailable: false })
  await instrument(page)
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  const start = page.getByRole('button', { name: 'Start listening' })
  await expect(start).toBeEnabled()
  await start.click()
  await expect
    .poll(() => page.evaluate(() => (window as any).__gumCalls))
    .toBeGreaterThan(0)
  await expect(orb(page)).toHaveAttribute('data-phase', 'listening', { timeout: 15_000 })
  await page.getByRole('button', { name: 'Close voice mode' }).click()
}))

test('Start listening still asks the browser for the mic when voice is not configured', () => withMic(FILES.silence, {}, async (page, context) => {
  await stubVoiceApi(context, { voiceAvailable: false, qaAvailable: false })
  await instrument(page)
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect
    .poll(() => page.evaluate(() => (window as any).__gumCalls))
    .toBeGreaterThan(0)
  await expect(orb(page)).toHaveAttribute('data-phase', 'unavailable', { timeout: 15_000 })
  await expect(page.getByText('Voice is unavailable', { exact: false })).toBeVisible()
  await expect
    .poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended')))
    .toBe(true)
}))

test('permission denied: the orb explains the block and never opens the microphone', () => withMic(FILES.silence, { grant: false }, async (page, context) => {
  const errors = watchConsole(page)
  await stubVoiceApi(context)
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Permission denied', 'NotAllowedError'))
  })
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(page.getByText('Microphone access is blocked').first()).toBeVisible({ timeout: 15_000 })
  await expect(orb(page)).toHaveAttribute('data-phase', 'error')
  expect(errors).toEqual([])
}))
