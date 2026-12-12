import { test, expect, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { setHost } from './support/helpers'
import { FILES, dir, instrument, stubVoiceApi, watchConsole, withMic } from './support/fakeMic'

/**
 * The floating voice assistant's waveform follows real audio (synthetic microphone:
 * see support/fakeMic.ts). The backend is stubbed; no Gemini or JEV request is made.
 */

const RESULTS = path.join(dir, 'results.json')
const wave = (page: Page) => page.getByTestId('voice-wave')

async function openPanel(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Open voice assistant (Alt+V)' }).click()
  await expect(wave(page)).toHaveAttribute('data-phase', 'idle')
}

/** Samples the waveform's own reported level (smoothed bar heights, 0..1) for `ms`. */
async function sample(page: Page, ms: number) {
  return page.evaluate(async (ms) => {
    const el = document.querySelector('[data-testid="voice-wave"]') as HTMLElement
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

async function recordAndMeasure(page: Page) {
  await page.getByRole('button', { name: 'Talk' }).click()
  await expect(wave(page)).toHaveAttribute('data-phase', 'recording')
  await page.waitForTimeout(400)
  return sample(page, 3000)
}

function save(key: string, value: unknown) {
  const all = fs.existsSync(RESULTS) ? JSON.parse(fs.readFileSync(RESULTS, 'utf8')) : {}
  all[key] = value
  fs.writeFileSync(RESULTS, JSON.stringify(all, null, 2))
}

// Results from an earlier run must never stand in for this run's quiet measurement.
test.beforeAll(() => fs.rmSync(RESULTS, { force: true }))

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Fake capture flags are set per Chromium launch')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

test.describe('silence', () => {
  const MIC = FILES.silence
  test('stays nearly flat and does not report speech', () => withMic(MIC, {}, async (page, context) => {
    const errors = watchConsole(page)
    await stubVoiceApi(context)
    await instrument(page)
    await openPanel(page)
    const r = await recordAndMeasure(page)
    save('silence', r)
    expect(r.metered).toBe('true')
    expect(r.peak).toBeLessThan(0.05)
    await expect(wave(page)).toHaveAttribute('data-voice', 'quiet')
    await page.getByRole('button', { name: 'Stop' }).click()
    expect(errors).toEqual([])
  }))
})

test.describe('quiet speech', () => {
  const MIC = FILES.quiet
  test('moves with varying heights', () => withMic(MIC, {}, async (page, context) => {
    const errors = watchConsole(page)
    await stubVoiceApi(context)
    await instrument(page)
    await openPanel(page)
    const r = await recordAndMeasure(page)
    save('quiet', r)
    expect(r.peak).toBeGreaterThan(0.1)
    expect(r.sd).toBeGreaterThan(0.005) // it varies over time, it is not a fixed shape
    await page.getByRole('button', { name: 'Stop' }).click()
    expect(errors).toEqual([])
  }))
})

test.describe('loud speech, full flow', () => {
  const MIC = FILES.loud
  test('louder input, stop releases the microphone, playback is metered, nothing leaks', () => withMic(MIC, {}, async (page, context) => {
    const errors = watchConsole(page)
    const calls = await stubVoiceApi(context)
    await instrument(page)
    await openPanel(page)
    const panel = page.getByRole('region', { name: 'Voice assistant' })
    await page.evaluate(() => document.fonts.ready)
    // Wait until the idle panel has stopped resizing (late web fonts), then measure.
    let idleHeight = -1
    await expect.poll(async () => {
      const h = (await panel.boundingBox())!.height
      const stable = h === idleHeight
      idleHeight = h
      return stable
    }, { intervals: [300] }).toBe(true)
    const waveHeight = (await wave(page).boundingBox())!.height

    const r = await recordAndMeasure(page)
    save('loud', r)
    const all = JSON.parse(fs.readFileSync(RESULTS, 'utf8'))
    if (all.quiet) expect(r.mean).toBeGreaterThan(all.quiet.mean * 1.5)
    await expect(wave(page)).toHaveAttribute('data-voice', 'heard')
    await expect(wave(page)).toHaveCSS('box-shadow', /rgba\(16, 185, 129/)
    expect((await wave(page).boundingBox())!.height).toBe(waveHeight) // the waveform never resizes
    expect((await panel.boundingBox())!.height).toBe(idleHeight) // no layout shift when recording starts
    await expect.poll(async () => Number(await wave(page).getAttribute('data-level'))).toBeGreaterThan(r.mean)
    await page.screenshot({ path: test.info().outputPath('recording.png') })

    await page.getByRole('button', { name: 'Stop' }).click()
    await expect(wave(page)).toHaveAttribute('data-phase', /transcribing|idle/)
    // Recording stopped: tracks ended, metering context closed, bars back to flat.
    await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
    await expect(page.getByLabel('We heard:')).toBeVisible()
    await expect(wave(page)).toHaveAttribute('data-level', '0.000')
    await expect(wave(page)).toHaveAttribute('data-metered', 'false')

    await page.getByRole('button', { name: 'Ask' }).click()
    await expect(wave(page)).toHaveAttribute('data-phase', 'speaking')
    await expect(wave(page)).toHaveAttribute('data-metered', 'true')
    const speaking = await sample(page, 1500)
    save('speaking', speaking)
    expect(speaking.peak).toBeGreaterThan(0.2)
    await page.screenshot({ path: test.info().outputPath('speaking.png') })

    await expect(wave(page)).toHaveAttribute('data-phase', 'idle', { timeout: 10_000 })
    await expect(wave(page)).toHaveAttribute('data-level', '0.000')
    await expect.poll(() => page.evaluate(() => (window as any).__meters.map((c: AudioContext) => c.state))).toEqual(['closed', 'closed'])
    // The waveform makes no requests of its own: one transcription, one answer, one speech.
    expect(calls.filter((p) => /voice\/transcribe|qa\/ask|voice\/speak/.test(p))).toEqual(['/api/v1/voice/transcribe', '/api/v1/qa/ask', '/api/v1/voice/speak'])
    expect(errors).toEqual([])
  }))

  test('closing the panel mid-recording releases the microphone and unmounts the waveform', () => withMic(MIC, {}, async (page, context) => {
    await stubVoiceApi(context)
    await instrument(page)
    await openPanel(page)
    await page.getByRole('button', { name: 'Talk' }).click()
    await expect(wave(page)).toHaveAttribute('data-phase', 'recording')
    await page.getByRole('button', { name: 'Close voice assistant panel' }).click()
    await expect.poll(() => page.evaluate(() => (window as any).__tracks.every((t: MediaStreamTrack) => t.readyState === 'ended'))).toBe(true)
    await expect(wave(page)).toHaveCount(0)
  }))

  test('reduced motion: static bars, no animation, still records', () => withMic(MIC, { reducedMotion: 'reduce' }, async (page, context) => {
    await stubVoiceApi(context)
    await openPanel(page)
    const r = await recordAndMeasure(page)
    expect(r.max).toBe(0)
    expect(r.metered).toBe('false')
    await page.getByRole('button', { name: 'Stop' }).click()
    await expect(page.getByLabel('We heard:')).toBeVisible()
  }))

  test('mobile layout stays intact', () => withMic(MIC, {}, async (page, context) => {
    await page.setViewportSize({ width: 375, height: 740 })
    await stubVoiceApi(context)
    await openPanel(page)
    await page.getByRole('button', { name: 'Talk' }).click()
    await expect(wave(page)).toHaveAttribute('data-phase', 'recording')
    await page.waitForTimeout(800)
    const panel = (await page.getByRole('region', { name: 'Voice assistant' }).boundingBox())!
    const box = (await wave(page).boundingBox())!
    expect(panel.x).toBeGreaterThanOrEqual(0)
    expect(panel.x + panel.width).toBeLessThanOrEqual(375)
    expect(box.x + box.width).toBeLessThanOrEqual(panel.x + panel.width)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
    await page.screenshot({ path: test.info().outputPath('mobile.png') })
    await page.getByRole('button', { name: 'Stop' }).click()
  }))
})

test.describe('permission denied', () => {
  const MIC = FILES.silence
  test('shows the blocked-microphone error state', () => withMic(MIC, { grant: false }, async (page, context) => {
    const errors = watchConsole(page)
    await stubVoiceApi(context)
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Permission denied', 'NotAllowedError'))
    })
    await openPanel(page)
    await page.getByRole('button', { name: 'Talk' }).click()
    await expect(wave(page)).toHaveAttribute('data-phase', 'error')
    await expect(page.getByText('Microphone access is blocked')).toBeVisible()
    expect(errors).toEqual([])
  }))
})
