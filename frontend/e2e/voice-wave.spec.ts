import { test, expect, chromium, type BrowserContext, type Page } from '@playwright/test'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { setHost } from './support/helpers'

/**
 * The voice waveform follows real audio. Chromium's fake capture device plays a
 * WAV file into getUserMedia, so the whole Web Audio path (stream -> AnalyserNode
 * -> canvas) runs for real; only the sound source is a file instead of a person.
 *
 * Speech input: a deterministic speech-like signal (voiced harmonics with
 * syllable-rate envelope and pauses) unless VOICE_WAVE_SPEECH names a 16-bit
 * PCM mono WAV of real speech, which is then used at both loudness levels.
 * The backend is stubbed; no Gemini or JEV request is made.
 */

const RATE = 48000
const dir = path.join(os.tmpdir(), 'infotrust-voice-wave')
fs.mkdirSync(dir, { recursive: true })

function speechLike(seconds: number): Float32Array {
  const out = new Float32Array(RATE * seconds)
  let phase = 0
  for (let i = 0; i < out.length; i++) {
    const t = i / RATE
    const f0 = 125 + 25 * Math.sin(2 * Math.PI * 0.7 * t) // intonation
    phase += (2 * Math.PI * f0) / RATE
    let v = 0
    for (let k = 1; k * f0 < 3500; k++) v += Math.sin(k * phase) / k
    const syllable = Math.pow(Math.abs(Math.sin(Math.PI * 4 * t)), 0.6)
    const pause = (t % 2.5) > 2.1 ? 0 : 1 // short gap between phrases
    out[i] = v * syllable * pause
  }
  return out
}

function readPcm16(file: string): Float32Array {
  const buf = fs.readFileSync(file)
  let p = 12
  while (p < buf.length - 8) {
    const id = buf.toString('ascii', p, p + 4)
    const size = buf.readUInt32LE(p + 4)
    if (id === 'data') {
      const n = size / 2
      const out = new Float32Array(n)
      for (let i = 0; i < n; i++) out[i] = buf.readInt16LE(p + 8 + i * 2) / 32768
      return out
    }
    p += 8 + size
  }
  throw new Error(`no data chunk in ${file}`)
}

function writeWav(file: string, samples: Float32Array, peakDb: number, rate = RATE) {
  let max = 1e-9
  for (const s of samples) max = Math.max(max, Math.abs(s))
  const gain = Math.pow(10, peakDb / 20) / max
  const data = Buffer.alloc(samples.length * 2)
  // Faint dither stands in for room noise so "silence" is not digital zero.
  let seed = 7
  const noise = () => ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 2 * Math.pow(10, -70 / 20)
  samples.forEach((s, i) => data.writeInt16LE(Math.max(-32768, Math.min(32767, Math.round((s * gain + noise()) * 32767))), i * 2))
  const head = Buffer.alloc(44)
  head.write('RIFF', 0); head.writeUInt32LE(36 + data.length, 4); head.write('WAVE', 8)
  head.write('fmt ', 12); head.writeUInt32LE(16, 16); head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22)
  head.writeUInt32LE(rate, 24); head.writeUInt32LE(rate * 2, 28); head.writeUInt16LE(2, 32); head.writeUInt16LE(16, 34)
  head.write('data', 36); head.writeUInt32LE(data.length, 40)
  fs.writeFileSync(file, Buffer.concat([head, data]))
}

const realSpeech = process.env.VOICE_WAVE_SPEECH
const source = realSpeech ? readPcm16(realSpeech) : speechLike(6)
const FILES = {
  silence: path.join(dir, 'silence.wav'),
  quiet: path.join(dir, 'quiet.wav'),
  loud: path.join(dir, 'loud.wav'),
  answer: path.join(dir, 'answer.wav'),
}
writeWav(FILES.silence, new Float32Array(RATE * 4), -120)
writeWav(FILES.quiet, source, -30)
writeWav(FILES.loud, source, -4)
writeWav(FILES.answer, speechLike(3), -6)
const RESULTS = path.join(dir, 'results.json')

/** A Chromium whose microphone plays `file` (looped). Fake-capture flags are per launch. */
async function withMic(file: string, opts: { grant?: boolean; reducedMotion?: 'reduce' } , run: (page: Page, context: BrowserContext) => Promise<void>) {
  const browser = await chromium.launch({
    // The headless shell (Playwright's default headless build) has no getUserMedia
    // ("NotSupportedError"), so use the full Chromium build in headless mode.
    ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: 'chromium' }),
    args: ['--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${file}`],
  })
  const context = await browser.newContext({
    baseURL: test.info().project.use.baseURL,
    permissions: opts.grant === false ? [] : ['microphone'],
    reducedMotion: opts.reducedMotion,
    serviceWorkers: 'block',
  })
  try {
    await run(await context.newPage(), context)
  } finally {
    await browser.close()
  }
}

const ANSWER = {
  schema_version: '1', question_id: 'q1', original_question: 'When do polls open?', original_language: 'en', language_source: 'user_selected',
  outcome: 'answered', headline: 'Polls open at 8:30 am.', statements: [], sources: [], caveats: [],
  display: [{ role: 'headline', text: 'Polls open at 8:30 am.' }],
  speech: { text: 'Polls open at 8:30 am.', language: 'en', speech_token: 'v1.9999999999.sig' },
}

async function stubVoiceApi(context: BrowserContext) {
  const calls: string[] = []
  await context.route(/\/api\/v1\//, async (route) => {
    const url = new URL(route.request().url())
    calls.push(url.pathname)
    const p = url.pathname
    if (p.endsWith('/health/live')) return route.fulfill({ json: { status: 'ok' } })
    if (p.endsWith('/health/ready')) return route.fulfill({ json: { status: 'ready' } })
    if (p.endsWith('/feed')) return route.fulfill({ json: { data: { items: [], next_cursor: null, updated_since: null } } })
    if (p.endsWith('/voice/status')) return route.fulfill({ json: { data: { available: true, mode: 'online_only', code: null, message: null, speech_languages: ['en'], max_upload_bytes: 5_000_000 } } })
    if (p.endsWith('/voice/transcribe')) return route.fulfill({ json: { data: { transcript: 'When do polls open?', language: 'en', clarification_reasons: [], requires_confirmation: true, model: 'stub' } } })
    if (p.endsWith('/qa/ask')) return route.fulfill({ json: { data: ANSWER } })
    if (p.endsWith('/voice/speak')) return route.fulfill({ status: 200, contentType: 'audio/wav', body: fs.readFileSync(FILES.answer) })
    return route.fulfill({ status: 404, json: { error: { code: 'NOT_FOUND', message: 'not found' } } })
  })
  return calls
}

/** Records every microphone track and every metering AudioContext so cleanup can be checked. */
async function instrument(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __tracks: MediaStreamTrack[]; __meters: AudioContext[] }
    w.__tracks = []
    w.__meters = []
    const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (c) => {
      const s = await gum(c)
      w.__tracks.push(...s.getTracks())
      return s
    }
    const proto = AudioContext.prototype
    for (const name of ['createMediaStreamSource', 'createMediaElementSource'] as const) {
      const original = proto[name] as (...a: unknown[]) => AudioNode
      ;(proto as unknown as Record<string, unknown>)[name] = function (this: AudioContext, ...a: unknown[]) {
        w.__meters.push(this)
        return original.apply(this, a)
      }
    }
  })
}

function watchConsole(page: Page) {
  const errors: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') errors.push(`${m.text()} @ ${m.location().url}`) })
  page.on('pageerror', (e) => errors.push(String(e)))
  return errors
}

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
