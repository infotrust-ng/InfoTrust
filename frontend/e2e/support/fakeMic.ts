import { test, chromium, type BrowserContext, type BrowserContextOptions, type Page } from '@playwright/test'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

/**
 * Shared synthetic microphone for the voice browser tests. Chromium's fake capture
 * device plays a WAV file into getUserMedia, so the whole Web Audio path (stream ->
 * AnalyserNode -> canvas) runs for real; only the sound source is a file instead of
 * a person. This is NOT a physical-microphone test.
 *
 * Speech input: a deterministic speech-like signal (voiced harmonics with
 * syllable-rate envelope and pauses) unless VOICE_WAVE_SPEECH names a 16-bit
 * PCM mono WAV of real speech, which is then used at both loudness levels.
 */

const RATE = 48000
/** As /voice/status lists them: the five questions to tap, with yes and no, in each language. */
export const PREPARED = JSON.parse(fs.readFileSync(new URL('../fixtures/prepared-questions.json', import.meta.url), 'utf8')) as
  Record<string, { questions: string[]; yes: string; no: string }>
export const dir = path.join(os.tmpdir(), 'infotrust-voice-wave')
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
export const FILES = {
  silence: path.join(dir, 'silence.wav'),
  quiet: path.join(dir, 'quiet.wav'),
  loud: path.join(dir, 'loud.wav'),
  answer: path.join(dir, 'answer.wav'),
}
writeWav(FILES.silence, new Float32Array(RATE * 4), -120)
writeWav(FILES.quiet, source, -30)
writeWav(FILES.loud, source, -4)
writeWav(FILES.answer, speechLike(3), -6)

/** A Chromium whose microphone plays `file` (looped). Fake-capture flags are per launch. */
export async function withMic(file: string, opts: { grant?: boolean; reducedMotion?: 'reduce'; device?: BrowserContextOptions } , run: (page: Page, context: BrowserContext) => Promise<void>) {
  const browser = await chromium.launch({
    // The headless shell (Playwright's default headless build) has no getUserMedia
    // ("NotSupportedError"), so use the full Chromium build in headless mode.
    ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: 'chromium' }),
    args: ['--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${file}`],
  })
  const context = await browser.newContext({
    ...opts.device,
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

export const ANSWER = {
  schema_version: '1', question_id: 'q1', original_question: 'When do polls open?', original_language: 'en', language_source: 'user_selected',
  outcome: 'answered', headline: 'Polls open at 8:30 am.', statements: [],
  sources: [{ evidence_id: 'e1', kind: 'official_source', publisher: 'INEC', url: 'https://inec.gov.ng/faq', published_at: null, retrieved_at: null, superseded: false }],
  caveats: [],
  display: [{ role: 'headline', text: 'Polls open at 8:30 am.' }],
  speech: { text: 'Polls open at 8:30 am.', language: 'en', speech_token: 'v1.9999999999.sig' },
}

export interface StubVoiceOptions {
  voiceAvailable?: boolean
  qaAvailable?: boolean
}

export async function stubVoiceApi(context: BrowserContext, options: StubVoiceOptions = {}) {
  const voiceAvailable = options.voiceAvailable ?? true
  const qaAvailable = options.qaAvailable ?? true
  const calls: string[] = []
  await context.route(/\/api\/v1\//, async (route) => {
    const url = new URL(route.request().url())
    calls.push(url.pathname)
    const p = url.pathname
    if (p.endsWith('/health/live')) return route.fulfill({ json: { status: 'ok' } })
    if (p.endsWith('/health/ready')) return route.fulfill({ json: { status: 'ready' } })
    if (p.endsWith('/saved-answers/common')) return route.fulfill({ json: { data: { answers: [] } } })
    if (p.endsWith('/saved-answers/check')) return route.fulfill({ json: { data: { gone: [], changed_at: null, now: new Date().toISOString() } } })
    if (p.endsWith('/feed')) return route.fulfill({ json: { data: { items: [], next_cursor: null, updated_since: null } } })
    // Capability probes added with the voice-first interface. The stub must answer
    // them like the real API, or the browser logs a 404 that the console guard flags.
    if (p.endsWith('/auth/config')) return route.fulfill({ json: { data: { dev_auth_enabled: true, reviewer_token_required: true, jwks_configured: false, message: null } } })
    if (p.endsWith('/qa/status')) return route.fulfill({ json: { data: { available: qaAvailable, provider: qaAvailable ? 'mock' : null, model: null, code: qaAvailable ? null : 'QA_NOT_CONFIGURED', message: qaAvailable ? null : 'Grounded question answering is not configured on this deployment.', retrieval: { available: true, approved_sources_only: true } } } })
    if (p.endsWith('/voice/status')) return route.fulfill({ json: { data: { available: voiceAvailable, mode: 'online_only', provider: voiceAvailable ? 'elevenlabs' : null, code: voiceAvailable ? null : 'VOICE_NOT_CONFIGURED', message: voiceAvailable ? null : 'Voice is unavailable — online service required.', speech_languages: voiceAvailable ? ['en'] : [], max_upload_bytes: 5_000_000, wake_phrase: 'hey infotrust', prepared: PREPARED, agent: { available: false, id: null, wake_phrase: 'hey infotrust', session_endpoint: null }, replies: voiceAvailable ? { greeting: { text: "Hi, I'm InfoTrust. Which language would you like: English, Pidgin, Hausa, Yoruba or Igbo? Or just ask me about the elections.", language: 'en', speech_token: 'v1.9999999999.hello' }, thanks: null } : { greeting: null, thanks: null } } } })
    if (p.endsWith('/voice/transcribe')) return route.fulfill({ json: { data: { transcript: 'When do polls open?', language: 'en', clarification_reasons: [], requires_confirmation: true, model: 'stub' } } })
    if (p.endsWith('/qa/ask')) {
      if (!qaAvailable) return route.fulfill({ status: 503, json: { error: { code: 'QA_NOT_CONFIGURED', message: 'Grounded question answering provider is not configured', details: null } } })
      return route.fulfill({ json: { data: ANSWER } })
    }
    if (p.endsWith('/voice/speak')) return route.fulfill({ status: 200, contentType: 'audio/wav', body: fs.readFileSync(FILES.answer) })
    return route.fulfill({ status: 404, json: { error: { code: 'NOT_FOUND', message: 'not found' } } })
  })
  return calls
}

/** Records every microphone track and every metering AudioContext so cleanup can be checked. */
export async function instrument(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __tracks: MediaStreamTrack[]; __meters: AudioContext[]; __gumCalls: number }
    w.__tracks = []
    w.__meters = []
    w.__gumCalls = 0
    const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (c) => {
      w.__gumCalls += 1
      // The browser's automatic volume makes a quiet voice as loud as a loud one after a second or two.
      const audio = typeof c?.audio === 'object' ? { ...c.audio, autoGainControl: false } : c?.audio
      const s = await gum({ ...c, audio })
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

export function watchConsole(page: Page) {
  const errors: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') errors.push(`${m.text()} @ ${m.location().url}`) })
  page.on('pageerror', (e) => errors.push(String(e)))
  return errors
}

