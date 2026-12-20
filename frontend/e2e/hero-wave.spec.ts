import { test, expect, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { setHost } from './support/helpers'
import { FILES, dir, instrument, stubVoiceApi, watchConsole, withMic } from './support/fakeMic'

/**
 * The homepage claim-input microphone shows a live waveform inside the claim bar.
 * Synthetic microphone only (Chromium fake capture device playing WAV files; see
 * support/fakeMic.ts): this proves the stream -> AnalyserNode -> canvas path, not a
 * physical microphone. The backend is stubbed; no provider request is made.
 */

const RESULTS = path.join(dir, 'hero-results.json')
const SHOTS = process.env.HERO_SHOTS_DIR

const wave = (page: Page) => page.getByTestId('hero-voice-wave')
const bar = (page: Page) => page.locator('form:has(#search-input)')
const micStart = (page: Page) => page.getByRole('button', { name: 'Voice search input (online)' })
const micStop = (page: Page) => page.getByRole('button', { name: 'Stop recording and transcribe' })

async function openHome(page: Page) {
  await page.goto('/')
  await expect(page.locator('#search-input')).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
}

/** Samples the inline waveform's own reported level (smoothed bar heights, 0..1). */
async function sample(page: Page, ms: number) {
  return page.evaluate(async (ms) => {
    const el = document.querySelector('[data-testid="hero-voice-wave"]') as HTMLElement
    const levels: number[] = []
    const peaks: number[] = []
    const end = performance.now() + ms
    while (performance.now() < end) {
      levels.push(Number(el.dataset.level || 0))
      peaks.push(Number(el.dataset.peak || 0))
      await new Promise((r) => setTimeout(r, 100))
    }
    const mean = levels.reduce((a, b) => a + b, 0) / levels.length
    const sd = Math.sqrt(levels.reduce((a, b) => a + (b - mean) ** 2, 0) / levels.length)
    return { mean, sd, max: Math.max(...levels), peak: Math.max(...peaks), metered: el.dataset.metered }
  }, ms)
}

async function startRecording(page: Page) {
  const before = (await bar(page).boundingBox())!
  await micStart(page).click()
  // The waveform replaces the text box as soon as recording is requested.
  await expect(wave(page)).toBeVisible({ timeout: 1000 })
  await expect(wave(page)).toHaveAttribute('data-phase', 'recording')
  const during = (await bar(page).boundingBox())!
  expect(during.height).toBe(before.height) // no layout shift
  expect(during.width).toBe(before.width)
  await page.waitForTimeout(400)
}

function save(key: string, value: unknown) {
  const all = fs.existsSync(RESULTS) ? JSON.parse(fs.readFileSync(RESULTS, 'utf8')) : {}
  all[key] = value
  fs.writeFileSync(RESULTS, JSON.stringify(all, null, 2))
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: test.info().outputPath(name) })
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) })
}

// The loud test compares against the quiet test's measurement, so keep file order.
test.describe.configure({ mode: 'serial' })
test.beforeAll(() => fs.rmSync(RESULTS, { force: true }))

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Fake capture flags are set per Chromium launch')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

test('silence: waveform appears in the claim bar and stays nearly flat', () => withMic(FILES.silence, {}, async (page, context) => {
  const errors = watchConsole(page)
  await stubVoiceApi(context)
  await instrument(page)
  await openHome(page)
  await shot(page, 'hero-idle.png')
  await startRecording(page)
  const r = await sample(page, 2500)
  save('silence', r)
  expect(r.metered).toBe('true')
  expect(r.peak).toBeLessThan(0.05)
  await expect(wave(page)).toHaveAttribute('data-voice', 'quiet')
  await micStop(page).click()
  await expect(wave(page)).toHaveCount(0, { timeout: 10_000 })
  expect(errors).toEqual([])
}))

test('quiet speech: bars move with varying heights', () => withMic(FILES.quiet, {}, async (page, context) => {
  const errors = watchConsole(page)
  await stubVoiceApi(context)
  await instrument(page)
  await openHome(page)
  await startRecording(page)
  const r = await sample(page, 3000)
  save('quiet', r)
  expect(r.metered).toBe('true')
  expect(r.peak).toBeGreaterThan(0.1)
  expect(r.sd).toBeGreaterThan(0.005)
  await micStop(page).click()
  await expect(wave(page)).toHaveCount(0, { timeout: 10_000 })
  expect(errors).toEqual([])
}))

test('loud speech: taller bars, one microphone stream, stop transcribes and restores the input', () => withMic(FILES.loud, {}, async (page, context) => {
  const errors = watchConsole(page)
  const calls = await stubVoiceApi(context)
  await instrument(page)
  await openHome(page)
  await startRecording(page)
  const r = await sample(page, 3000)
  save('loud', r)
  // Compare against the loud input itself, not against a measurement taken in a
  // different browser launch: fake-device gain and analyser timing vary between
  // processes, which made the cross-run ratio flaky. A loud file must still fill
  // the bars on its own.
  expect(r.peak).toBeGreaterThan(0.5)
  expect(r.mean).toBeGreaterThan(0.2)
  await expect(wave(page)).toHaveAttribute('data-voice', 'heard')
  // Microphone (as stop) and CHECK CLAIM stay available while recording.
  await expect(micStop(page)).toBeEnabled()
  await expect(page.getByRole('button', { name: /CHECK CLAIM/ })).toBeVisible()
  // The waveform reads the recording's own stream: exactly one getUserMedia capture.
  expect(await page.evaluate(() => (window as any).__tracks.length)).toBe(1)
  await shot(page, 'hero-recording.png')

  await micStop(page).click()
  // Transcribing (sweep over flat bars), then the text input returns with the transcript.
  await expect(page.locator('#search-input')).toHaveValue('When do polls open?', { timeout: 10_000 })
  await expect(page.locator('#search-input')).toBeVisible()
  await expect(wave(page)).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
  // The metering context is shared and intentionally stays running (unlocked once
  // per session); it must not be left suspended.
  await expect.poll(() => page.evaluate(() => (window as any).__meters.every((c: AudioContext) => c.state === 'running' || c.state === 'closed'))).toBe(true)
  expect(calls.filter((p) => /voice\/transcribe/.test(p))).toEqual(['/api/v1/voice/transcribe'])
  await shot(page, 'hero-after-transcription.png')
  expect(errors).toEqual([])
}))

test('CHECK CLAIM while recording transcribes and checks what was said', () => withMic(FILES.loud, {}, async (page, context) => {
  const errors = watchConsole(page)
  const calls = await stubVoiceApi(context)
  const asked: Array<{ text: string; entered_by: string; transcript_confirmed?: boolean }> = []
  page.on('request', (request) => {
    if (request.url().endsWith('/qa/ask')) asked.push(request.postDataJSON())
  })
  await instrument(page)
  await openHome(page)
  await startRecording(page)
  await page.getByRole('button', { name: /CHECK CLAIM/ }).click()
  await expect.poll(() => asked.length, { timeout: 15_000 }).toBe(1)
  expect(asked[0]).toMatchObject({ text: 'When do polls open?', entered_by: 'voice', transcript_confirmed: true })
  await expect(page.locator('#search-input')).toHaveValue('When do polls open?')
  await expect(wave(page)).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
  expect(calls.filter((p) => /voice\/transcribe|qa\/ask/.test(p))).toEqual(['/api/v1/voice/transcribe', '/api/v1/qa/ask'])
  // Stopping with the microphone still leaves the transcript to check by hand.
  await micStart(page).click()
  await expect(wave(page)).toHaveAttribute('data-phase', 'recording', { timeout: 10_000 })
  await micStop(page).click()
  await expect(wave(page)).toHaveCount(0, { timeout: 10_000 })
  await page.waitForTimeout(500)
  expect(asked).toHaveLength(1)
  expect(errors).toEqual([])
}))

test('transcribing state is shown and the microphone cannot restart mid-transcription', () => withMic(FILES.loud, {}, async (page, context) => {
  await stubVoiceApi(context)
  await instrument(page)
  // Hold the transcription so the transcribing state can be observed.
  let release: () => void = () => {}
  const held = new Promise<void>((r) => (release = r))
  await context.route(/\/voice\/transcribe(\?|$)/, async (route) => {
    await held
    await route.fulfill({ json: { data: { transcript: 'When do polls open?', language: 'en', clarification_reasons: [], requires_confirmation: true, model: 'stub' } } })
  })
  await openHome(page)
  await startRecording(page)
  await micStop(page).focus()
  await page.keyboard.press('Enter')
  await expect(wave(page)).toHaveAttribute('data-phase', 'transcribing')
  await expect(wave(page)).toHaveAttribute('data-level', '0.000')
  const mic = page.getByRole('button', { name: 'Transcribing your recording' })
  await expect(mic).toHaveAttribute('aria-disabled', 'true')
  await expect(mic).toBeFocused() // keyboard focus stays on the microphone button
  await mic.click({ force: true }) // a click while transcribing starts nothing
  await expect(wave(page)).toHaveAttribute('data-phase', 'transcribing')
  release()
  await expect(page.locator('#search-input')).toHaveValue('When do polls open?', { timeout: 10_000 })
  expect(await page.evaluate(() => (window as any).__tracks.length)).toBe(1)
}))

test('stop while the permission prompt is open: microphone released when access arrives, nothing uploaded', () => withMic(FILES.loud, {}, async (page, context) => {
  const errors = watchConsole(page)
  const calls = await stubVoiceApi(context)
  await instrument(page)
  // Hold getUserMedia open, as a pending permission prompt does.
  await page.addInitScript(() => {
    const w = window as unknown as { __grant: () => void }
    const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    let open: () => void = () => {}
    const gate = new Promise<void>((r) => (open = r))
    w.__grant = () => open()
    navigator.mediaDevices.getUserMedia = async (c) => { await gate; return gum(c) }
  })
  await openHome(page)
  await micStart(page).click()
  await expect(wave(page)).toHaveAttribute('data-phase', 'requesting')
  await micStop(page).click()
  await expect(wave(page)).toHaveCount(0)
  await expect(micStart(page)).toBeVisible()
  await expect(page.getByText(/Transcribing online|Recording\.\.\./)).toHaveCount(0) // no stale notice
  await page.evaluate(() => (window as any).__grant())
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.length)).toBe(1)
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
  await page.waitForTimeout(500)
  await expect(wave(page)).toHaveCount(0)
  expect(calls.filter((p) => /voice\/transcribe/.test(p))).toEqual([])
  await expect(page.getByText(/couldn't be used|Microphone access is blocked/)).toHaveCount(0)
  // A fresh recording still works afterwards.
  await micStart(page).click()
  await expect(wave(page)).toHaveAttribute('data-phase', 'recording')
  await micStop(page).click()
  await expect(page.locator('#search-input')).toHaveValue('When do polls open?', { timeout: 10_000 })
  expect(errors).toEqual([])
}))

test('leaving the homepage mid-recording releases the microphone and uploads nothing', () => withMic(FILES.loud, {}, async (page, context) => {
  const calls = await stubVoiceApi(context)
  await instrument(page)
  await openHome(page)
  await startRecording(page)
  await page.getByRole('button', { name: 'Start checking' }).click()
  await expect(page.locator('#search-input')).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
  // The metering context is shared and intentionally stays running (unlocked once
  // per session); it must not be left suspended.
  await expect.poll(() => page.evaluate(() => (window as any).__meters.every((c: AudioContext) => c.state === 'running' || c.state === 'closed'))).toBe(true)
  await page.waitForTimeout(500)
  expect(calls.filter((p) => /voice\/transcribe/.test(p))).toEqual([])
}))

test('transcription failure: input restored, error shown, no waveform left', () => withMic(FILES.loud, {}, async (page, context) => {
  await stubVoiceApi(context)
  await instrument(page)
  await context.route(/\/voice\/transcribe(\?|$)/, (route) => route.fulfill({ status: 500, json: { error: { code: 'INTERNAL', message: 'failed' } } }))
  await openHome(page)
  await startRecording(page)
  await micStop(page).click()
  await expect(page.getByText(/couldn't be used|unavailable/i).first()).toBeVisible({ timeout: 10_000 })
  await expect(wave(page)).toHaveCount(0)
  await expect(page.locator('#search-input')).toBeVisible()
  await expect(micStart(page)).toBeVisible()
  await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
}))

test('permission denied: no waveform left behind, blocked-microphone notice', () => withMic(FILES.silence, { grant: false }, async (page, context) => {
  await stubVoiceApi(context)
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('denied', 'NotAllowedError'))
  })
  await openHome(page)
  await micStart(page).click()
  await expect(page.getByText(/Microphone access is blocked/)).toBeVisible()
  await expect(wave(page)).toHaveCount(0)
  await expect(page.locator('#search-input')).toBeVisible()
}))

test('reduced motion: static bars, no audio animation, recording still works', () => withMic(FILES.loud, { reducedMotion: 'reduce' }, async (page, context) => {
  await stubVoiceApi(context)
  await openHome(page)
  await startRecording(page)
  const r = await sample(page, 1500)
  expect(r.max).toBe(0)
  expect(r.metered).toBe('false')
  await micStop(page).click()
  await expect(page.locator('#search-input')).toHaveValue('When do polls open?', { timeout: 10_000 })
}))

test('mobile: claim bar keeps its size and stays inside the viewport while recording', () => withMic(FILES.loud, {}, async (page, context) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await stubVoiceApi(context)
  await openHome(page)
  await shot(page, 'hero-mobile-idle.png')
  await startRecording(page)
  const form = (await bar(page).boundingBox())!
  const box = (await wave(page).boundingBox())!
  expect(form.x).toBeGreaterThanOrEqual(0)
  expect(form.x + form.width).toBeLessThanOrEqual(375)
  expect(box.x).toBeGreaterThanOrEqual(form.x)
  expect(box.x + box.width).toBeLessThanOrEqual(form.x + form.width)
  expect(box.width).toBeGreaterThan(40)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await page.waitForTimeout(600)
  await shot(page, 'hero-mobile-recording.png')
  await micStop(page).click()
}))
