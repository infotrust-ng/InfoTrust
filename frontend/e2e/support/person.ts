import type { BrowserContext, Page } from '@playwright/test'
import { loudnessTo, random, speech, cough, mmhmm, word } from '../../tests/support/soundLab.mjs'
import { GREETING, LANGUAGES_OFFERED, WHICH_LANGUAGE } from '../../src/services/voiceSession'
import { PREPARED, stubVoiceApi } from './fakeMic'

/**
 * A person the test can make speak at any moment, in a real Chromium. The page's microphone
 * is a Web Audio stream; everything after it (capture, worklet, detection, playback) is the
 * real app. What the app plays can leak into that microphone, as from a phone's loudspeaker.
 * All voices are synthetic.
 */

const rnd = random(20261226)
const VOICE = { name: 'awb', rate: 1 }
export const SOUND: Record<'question' | 'stop' | 'cough' | 'hum', () => Float32Array> = {
  question: () => speech(rnd, 1800, -22, VOICE),
  stop: () => word(rnd, 'abeg_wait', -22, VOICE),
  cough: () => cough(rnd, -20),
  hum: () => mmhmm(rnd, -24, VOICE),
}

function pcm16(samples: Float32Array): Buffer {
  const out = Buffer.alloc(samples.length * 2)
  samples.forEach((v, i) => out.writeInt16LE(Math.round(Math.max(-1, Math.min(1, v)) * 32767), i * 2))
  return out
}

function wav(samples: Float32Array): Buffer {
  const data = pcm16(samples)
  const head = Buffer.alloc(44)
  head.write('RIFF', 0); head.writeUInt32LE(36 + data.length, 4); head.write('WAVEfmt ', 8)
  head.writeUInt32LE(16, 16); head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22)
  head.writeUInt32LE(16000, 24); head.writeUInt32LE(32000, 28); head.writeUInt16LE(2, 32); head.writeUInt16LE(16, 34)
  head.write('data', 36); head.writeUInt32LE(data.length, 40)
  return Buffer.concat([head, data])
}
/** InfoTrust's voice: another speaker, for this many seconds. */
const reply = (seconds: number) => wav(loudnessTo(speech(random(seconds), seconds * 1000, -20, { name: 'slt', rate: 1 }), -20))

type InPage = {
  __say: (b64: string) => number
  __tracks: MediaStreamTrack[]
  __requests: number
  /** [ms, 'on' | 'off']: when the app's own sound began and ended. */
  __own: Array<[number, 'on' | 'off']>
  __phases: Array<[number, string]>
}

/** Before the page loads. `leakDb` is how loudly the app hears itself; `cancels` is what the browser reports. */
export async function givePerson(page: Page, { leakDb = -90, cancels = true } = {}) {
  await page.addInitScript(({ gain, cancels }) => {
    const w = window as unknown as InPage
    w.__tracks = []; w.__requests = 0; w.__own = []; w.__phases = []
    let room: { ctx: AudioContext; out: MediaStreamAudioDestinationNode } | null = null
    const taps = new Map<BaseAudioContext, MediaStreamAudioDestinationNode>()
    const connect = AudioNode.prototype.connect as (...a: unknown[]) => AudioNode
    const plain = (from: AudioNode, to: AudioNode) => connect.call(from, to)
    const hear = (tap: MediaStreamAudioDestinationNode) => {
      if (!room) return
      const late = room.ctx.createDelay(1)
      late.delayTime.value = 0.06
      const quiet = room.ctx.createGain()
      quiet.gain.value = gain
      plain(room.ctx.createMediaStreamSource(tap.stream), late); plain(late, quiet); plain(quiet, room.out)
    }
    ;(AudioNode.prototype as unknown as Record<string, unknown>).connect = function (this: AudioNode, ...a: unknown[]) {
      if (a[0] instanceof AudioDestinationNode && this.context !== room?.ctx) {
        let tap = taps.get(this.context)
        if (!tap) {
          tap = (this.context as AudioContext).createMediaStreamDestination()
          taps.set(this.context, tap)
          const meter = this.context.createAnalyser()
          meter.fftSize = 256
          plain((this.context as AudioContext).createMediaStreamSource(tap.stream), meter)
          const data = new Float32Array(256)
          let on = false
          let last = 0
          setInterval(() => {
            meter.getFloatTimeDomainData(data)
            const loud = data.some((v) => Math.abs(v) > 0.002)
            const now = performance.now()
            if (loud) last = now
            if (loud && !on) { on = true; w.__own.push([now, 'on']) }
            // Gaps between words are not the end; the end is dated from the last sound.
            else if (on && now - last > 700) { on = false; w.__own.push([last, 'off']) }
          }, 5)
          hear(tap)
        }
        plain(this, tap)
      }
      return connect.apply(this, a)
    }
    navigator.mediaDevices.getUserMedia = async () => {
      w.__requests += 1
      if (!room) {
        const ctx = new AudioContext()
        room = { ctx, out: ctx.createMediaStreamDestination() }
        const hiss = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate)
        const data = hiss.getChannelData(0)
        for (let i = 0; i < data.length; i++) data[i] = (Math.random() - 0.5) * 0.002
        const air = ctx.createBufferSource()
        air.buffer = hiss; air.loop = true; plain(air, room.out); air.start()
        taps.forEach(hear)
      }
      const track = room.out.stream.getAudioTracks()[0].clone()
      if (!cancels) track.getSettings = () => ({ echoCancellation: false })
      w.__tracks.push(track)
      return new MediaStream([track])
    }
    w.__say = (b64) => {
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
      const pcm = new Int16Array(bytes.buffer)
      const buffer = room!.ctx.createBuffer(1, pcm.length, 16000)
      const data = buffer.getChannelData(0)
      for (let i = 0; i < pcm.length; i++) data[i] = pcm[i] / 32768
      const voice = room!.ctx.createBufferSource()
      voice.buffer = buffer; plain(voice, room!.out); voice.start()
      return performance.now()
    }
    new MutationObserver(() => {
      const phase = document.querySelector('[data-testid="voice-orb"]')?.getAttribute('data-phase') ?? 'closed'
      if (w.__phases.at(-1)?.[1] !== phase) w.__phases.push([performance.now(), phase])
    }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-phase'] })
  }, { gain: 10 ** (leakDb / 20), cancels })
}

export const say = (page: Page, what: keyof typeof SOUND | Float32Array) =>
  page.evaluate((b64) => (window as unknown as InPage).__say(b64), pcm16(typeof what === 'string' ? SOUND[what]() : what).toString('base64'))
export const inPage = (page: Page) => page.evaluate(() => {
  const { __own, __phases, __requests, __tracks } = window as unknown as InPage
  return { own: __own, phases: __phases, requests: __requests, micOpen: __tracks.some((t) => t.readyState === 'live') }
})

const REPLY: Record<string, string> = {
  en: 'Okay. Go ahead.', pcm: 'pcm reply', ha: 'ha reply', yo: 'yo reply', ig: 'ig reply',
}

export interface Heard {
  transcript: string; language: string; language_clear?: boolean
  /** The question it may have been. The API then asks about it and answers nothing. */
  meant?: { question: string; check: string }
}

/** The API, scripted: each recording is "heard" as the next line of `lines`. */
export async function scriptApi(context: BrowserContext, lines: Heard[], { askMs = [] as number[], replySeconds = 6 } = {}) {
  await stubVoiceApi(context)
  const log = {
    transcribed: 0, asked: [] as Array<Record<string, unknown>>, spoken: [] as string[],
    uploads: [] as Array<{ type: string; ms: number; body: Buffer }>,
  }
  const sign = (text: string, language: string) => ({ text, language, speech_token: 'v1.9999999999.sig' })
  await context.route('**/api/v1/voice/status**', (route) => route.fulfill({ json: { data: {
    available: true, mode: 'online_only', provider: 'elevenlabs', code: null, message: null,
    speech_languages: Object.keys(REPLY), max_upload_bytes: 5_000_000, wake_phrase: 'hey infotrust', prepared: PREPARED,
    replies: {
      greeting: sign(GREETING, 'en'), thanks: null, switched: sign(REPLY.en, 'en'),
      which_language: sign(WHICH_LANGUAGE, 'en'), languages: sign(LANGUAGES_OFFERED, 'en'),
      by_language: Object.fromEntries(Object.entries(REPLY).map(([code, text]) => [code, { switched: sign(text, code) }])),
    },
  } } }))
  await context.route('**/api/v1/voice/transcribe**', (route) => {
    const { meant: _meant, ...line } = lines[Math.min(log.transcribed++, lines.length - 1)]
    const request = route.request()
    log.uploads.push({
      type: request.headers()['content-type'], ms: Number(new URL(request.url()).searchParams.get('duration_ms')),
      body: request.postDataBuffer() ?? Buffer.alloc(0),
    })
    return route.fulfill({ json: { data: { language_clear: true, clarification_reasons: [], requires_confirmation: true, model: 'stub', ...line } } })
  })
  await context.route('**/api/v1/qa/ask', async (route) => {
    const body = route.request().postDataJSON()
    const n = log.asked.push(body) - 1
    await new Promise((resolve) => setTimeout(resolve, askMs[n] ?? 100))
    const near = lines.find((line) => line.meant && line.transcript === body.text)
    if (near?.meant) {
      const { question, check } = near.meant
      await route.fulfill({ json: { data: {
        outcome: 'needs_clarification', original_question: body.text, original_language: near.language, display: [], sources: [],
        clarifications: [{ kind: 'did_you_mean', prompt: { text: `Did you mean: “${question}”` } }],
        local: { headline: null, clarifications: [check], answer: check }, speech: sign(check, near.language),
        did_you_mean: { question, language: near.language },
      } } })
      return
    }
    const text = `Answer ${n + 1} to: ${body.text}`
    await route.fulfill({ json: { data: {
      outcome: 'answered', original_question: body.text, original_language: body.selected_language,
      display: [
        { role: 'headline', text: { text: 'Here is what our sources say.' } },
        { role: 'caveat', text: { text: 'The source does not specify when this guidance took effect.' } },
        { role: 'statement', text: { text } },
        { role: 'source', text: { text: 'Source: INEC, retrieved 18 December 2026.' } },
      ], speech: sign(text, body.selected_language ?? 'en'),
      sources: [{ evidence_id: 'e1', kind: 'official_source', publisher: 'INEC', url: 'https://inec.gov.ng/faq' }],
    } } }).catch(() => {}) // the app gave this request up
  })
  await context.route('**/api/v1/voice/speak', (route) => {
    const { text } = route.request().postDataJSON()
    log.spoken.push(text)
    return route.fulfill({ status: 200, contentType: 'audio/wav', body: reply(text.startsWith('Answer') ? replySeconds : text === LANGUAGES_OFFERED ? 3 : 1) })
  })
  return log
}
