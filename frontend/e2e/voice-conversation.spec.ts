import { devices, expect, test, type Page } from '@playwright/test'
import { setHost } from './support/helpers'
import { FILES, watchConsole, withMic } from './support/fakeMic'
import { SOUND, givePerson, inPage, say, scriptApi } from './support/person'

/**
 * Simulation B: whole conversations in a real Chromium, with a synthetic person who can
 * speak at any moment (support/person.ts) and a scripted API. No provider is called.
 */

const orb = (page: Page) => page.getByTestId('voice-orb')
const phase = (page: Page, value: string | RegExp) => expect(orb(page)).toHaveAttribute('data-phase', value, { timeout: 15_000 })
const answer = (page: Page) => page.locator('.voice-answer')

async function openVoice(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  await page.getByRole('button', { name: 'Start listening' }).click()
  await phase(page, 'listening')
  // The microphone opens with the greeting, which is about a second long.
  await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1], { timeout: 15_000 }).toBe('off')
  await phase(page, 'listening')
}
/** From the person's first sound, and from the confirmation, until InfoTrust was silent. */
async function silenceAfter(page: Page, spokeAt: number) {
  await expect.poll(async () => (await inPage(page)).own.some(([t, what]) => what === 'off' && t > spokeAt), { timeout: 10_000 }).toBe(true)
  const { own, phases } = await inPage(page)
  const off = own.find(([t, what]) => what === 'off' && t > spokeAt)![0]
  const confirmed = phases.find(([t, what]) => what === 'listening' && t > spokeAt)?.[0]
  return { fromFirstSound: off - spokeAt, fromConfirmation: confirmed === undefined ? null : off - confirmed }
}

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Runs in its own Chromium; phone sizes are set in the test')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

test('talking over an answer stops it at once, and the new question is answered', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(90_000)
  const errors = watchConsole(page)
  const lines = ['When is the presidential election?', 'When is the governorship election?', 'What time do polls open?', 'Who can vote?', 'Where do I vote?']
  const log = await scriptApi(context, lines.map((transcript) => ({ transcript, language: 'en' })))
  await givePerson(page)
  await openVoice(page)
  await say(page, 'question')
  const stops = []
  for (let i = 1; i < lines.length; i++) {
    await phase(page, 'speaking')
    await expect(answer(page)).toContainText(`Answer ${i} to: ${lines[i - 1]}`)
    await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1]).toBe('on')
    await page.waitForTimeout([150, 1000, 2200, 3500][i - 1]) // at the start, in the middle, near the end
    stops.push(await silenceAfter(page, await say(page, 'question')))
    // Nothing of the answer that was cut off stays on the screen as if it were the new one.
    await expect(answer(page).getByText(`Answer ${i} to`)).toHaveCount(0)
  }
  await expect(answer(page)).toContainText(`Answer 5 to: ${lines[4]}`, { timeout: 15_000 })
  test.info().annotations.push({ type: 'ms to silence', description: JSON.stringify(stops) })
  console.log('ms to silence', JSON.stringify(stops.map((s) => ({ fromFirstSound: Math.round(s.fromFirstSound), fromConfirmation: Math.round(s.fromConfirmation ?? NaN) }))))
  for (const { fromConfirmation } of stops) expect(fromConfirmation).toBeLessThanOrEqual(300)
  expect(log.asked.map((body) => body.text)).toEqual(lines)
  // One microphone, asked for once, for the whole conversation.
  expect((await inPage(page)).requests).toBe(1)
  expect(errors).toEqual([])
}))

/** What is really in an upload: the browser's own decoder, back to 16 kHz. */
const decoded = (page: Page, body: Buffer) => page.evaluate(async (b64) => {
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
  const sound = await new OfflineAudioContext(1, 16000, 16000).decodeAudioData(bytes.buffer)
  return Array.from(sound.getChannelData(0))
}, body.toString('base64'))

/** Where `part` is in `whole`, in samples, and how alike the two are there (1 is the same). */
function find(part: Float32Array, whole: number[]) {
  let best = { at: 0, alike: 0 }
  const power = part.reduce((sum, v) => sum + v * v, 0)
  for (let at = 0; at + part.length <= whole.length; at += 1) {
    let both = 0
    let there = 0
    for (let i = 0; i < part.length; i += 1) { both += part[i] * whole[at + i]; there += whole[at + i] ** 2 }
    const alike = both / Math.sqrt(power * there || 1)
    if (alike > best.alike) best = { at, alike }
  }
  return best
}

for (const small of [true, false]) {
  test(`the ${small ? 'compressed' : 'uncompressed'} recording of an interruption has its first words`, () => withMic(FILES.silence, {}, async (page, context) => {
    const log = await scriptApi(context, ['When is the presidential election?', 'When is the governorship election?'].map((transcript) => ({ transcript, language: 'en' })))
    if (!small) await page.addInitScript(() => { delete (window as unknown as { AudioEncoder?: unknown }).AudioEncoder }) // an older browser
    await givePerson(page)
    await openVoice(page)
    await say(page, 'question')
    await phase(page, 'speaking')
    await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1]).toBe('on')
    await page.waitForTimeout(1500)
    const words = SOUND.question()
    await say(page, words)
    await expect(answer(page)).toContainText('Answer 2 to: When is the governorship election?', { timeout: 15_000 })
    expect(log.uploads.map((upload) => upload.type)).toEqual(small ? ['audio/ogg', 'audio/ogg'] : ['audio/wav', 'audio/wav'])
    const { body, ms } = log.uploads[1]
    const sound = await decoded(page, body)
    expect(Math.abs(sound.length / 16 - ms)).toBeLessThan(100) // nothing is cut off, at either end
    // Their first 0.3 s are there, after what is kept from before them (2.7 s at the most).
    const begins = words.findIndex((v) => Math.abs(v) > 0.02)
    const { at, alike } = find(words.slice(begins, begins + 4800), sound.slice(0, 48_000))
    const perTen = (body.length / ms) * 10
    console.log(small ? 'compressed' : 'uncompressed', JSON.stringify({ ms, kbPer10s: +perTen.toFixed(1), firstWordsAtMs: Math.round(at / 16), alike: +alike.toFixed(2) }))
    expect(alike).toBeGreaterThan(0.8)
    expect(at / 16).toBeLessThan(2700)
    if (small) expect(perTen).toBeLessThanOrEqual(73) // twice the 36.5 KB of the recordings before
  }))
}

test('talking while it thinks: the late answer is neither shown nor spoken', () => withMic(FILES.silence, {}, async (page, context) => {
  const log = await scriptApi(context, [{ transcript: 'When is the presidential election?', language: 'en' }, { transcript: 'When is the governorship election?', language: 'en' }], { askMs: [6000, 200] })
  await givePerson(page)
  await openVoice(page)
  await say(page, 'question')
  await expect.poll(() => log.asked.length, { timeout: 15_000 }).toBe(1)
  await say(page, 'question')
  await expect(answer(page)).toContainText('Answer 2 to: When is the governorship election?', { timeout: 15_000 })
  await page.waitForTimeout(6000) // the first answer has come back by now
  await expect(page.getByText('Answer 1 to')).toHaveCount(0)
  expect(log.spoken.filter((text) => text.startsWith('Answer'))).toEqual(['Answer 2 to: When is the governorship election?'])
}))

test('asking for a language, then simply speaking another one; no language controls on screen', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(90_000)
  const log = await scriptApi(context, [
    { transcript: 'Speak Yoruba', language: 'en' },
    { transcript: 'Ìgbà wo ni ìdìbò ààrẹ?', language: 'yo' },
    { transcript: 'Lagos', language: 'en', language_clear: false },
    { transcript: 'When is the governorship election?', language: 'en' },
  ], { replySeconds: 1 })
  await givePerson(page)
  await openVoice(page)
  const turn = async (asked: number) => {
    await phase(page, 'listening')
    await page.waitForTimeout(600)
    await say(page, 'question')
    if (asked) await expect.poll(() => log.asked.length, { timeout: 15_000 }).toBe(asked)
    await phase(page, 'speaking')
  }
  await turn(0)
  await expect.poll(() => log.spoken.at(-1)).toBe('yo reply')
  await turn(1)
  await turn(2)
  await turn(3)
  expect(log.asked.map((body) => body.selected_language)).toEqual(['yo', 'yo', 'en'])
  const screen = page.getByRole('dialog', { name: 'InfoTrust Voice' })
  await expect(screen.getByRole('combobox')).toHaveCount(0)
  await expect(screen.getByRole('radio')).toHaveCount(0)
  await expect(screen.getByRole('button', { name: /English|Pidgin|Hausa|Yor[uù]b[aá]|Igbo/i })).toHaveCount(0)
}))

test('a question that was nearly understood is answered only after a yes, and a no is not answered at all', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(90_000)
  const question = 'Yaushe ne zaɓen shugaban ƙasa?'
  const check = `Shin kana nufin: “${question}”`
  const log = await scriptApi(context, [
    { transcript: 'Yaushe ne zaben shugaba kasar?', language: 'ha', meant: { question, check } },
    { transcript: "A'a", language: 'ha', language_clear: false },
    { transcript: 'Yaushe ne zaben shugaba kasar?', language: 'ha', meant: { question, check } },
    { transcript: 'Haka ne', language: 'ha', language_clear: false },
  ], { replySeconds: 1 })
  await givePerson(page)
  await openVoice(page)
  const turn = async (heard: number) => {
    await phase(page, 'listening')
    await page.waitForTimeout(600)
    await say(page, 'question')
    await expect.poll(() => log.transcribed, { timeout: 15_000 }).toBe(heard)
  }
  await turn(1)
  await expect(answer(page)).toContainText(check)
  expect(log.spoken.at(-1)).toBe(check)
  await turn(2)
  await page.waitForTimeout(1500)
  expect(log.asked).toHaveLength(1) // a no: nothing is looked up
  await expect(answer(page)).not.toContainText('Answer')
  await turn(3)
  await expect.poll(() => log.asked.length).toBe(2)
  await expect(answer(page)).toContainText(check)
  await turn(4)
  await expect.poll(() => log.asked.length).toBe(3)
  expect(log.asked[2]).toMatchObject({ text: question, selected_language: 'ha' })
  await expect(answer(page)).toContainText(`Answer 3 to: ${question}`)
}))

test('the languages are read out after a silence with the microphone closed, then it opens again', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(90_000)
  const errors = watchConsole(page)
  const log = await scriptApi(context, [{ transcript: 'Hausa', language: 'en', language_clear: false }])
  await givePerson(page, { leakDb: -20 }) // it would hear itself
  await openVoice(page)
  expect((await inPage(page)).micOpen).toBe(true)
  const greeted = (await inPage(page)).own.length
  // Nobody speaks. The microphone is closed for as long as the list is read out.
  await expect.poll(async () => (await inPage(page)).own.slice(greeted).at(-1)?.[1], { timeout: 15_000 }).toBe('on')
  await expect(page.getByText('Tap the orb to interrupt.')).toBeVisible()
  for (let i = 0; i < 4; i++) {
    expect((await inPage(page)).micOpen).toBe(false)
    await page.waitForTimeout(300)
  }
  await phase(page, 'listening')
  expect(await inPage(page)).toMatchObject({ micOpen: true, requests: 2 })
  expect(log.transcribed).toBe(0)
  await say(page, 'stop') // "Hausa", as the scripted service hears it
  await expect.poll(() => log.spoken.at(-1), { timeout: 15_000 }).toBe('ha reply')
  expect(errors).toEqual([])
}))

test('it does not interrupt itself, and coughs and "mm-hmm" do not stop it', () => withMic(FILES.silence, {}, async (page, context) => {
  const log = await scriptApi(context, [{ transcript: 'When do polls open?', language: 'en' }], { replySeconds: 7 })
  await givePerson(page, { leakDb: -25 }) // its own voice comes back through the loudspeaker
  await openVoice(page)
  await say(page, 'question')
  await phase(page, 'speaking')
  await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1]).toBe('on')
  const began = (await inPage(page)).own.at(-1)![0]
  await page.waitForTimeout(1500)
  await say(page, 'cough')
  await page.waitForTimeout(1500)
  await say(page, 'hum')
  await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1], { timeout: 15_000 }).toBe('off')
  const { own } = await inPage(page)
  expect(own.at(-1)![0] - began).toBeGreaterThan(6000) // it was spoken to the end
  await page.waitForTimeout(2000)
  expect(log.transcribed).toBe(1) // and nothing but the question was uploaded
}))

test('the screen shows whether the microphone is open; 20 seconds of silence close it, and one tap opens it', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(90_000)
  const log = await scriptApi(context, [{ transcript: 'When do polls open?', language: 'en' }], { replySeconds: 2 })
  await givePerson(page)
  const sign = page.getByTestId('voice-mic')
  await page.goto('/')
  await page.getByRole('button', { name: /Talk to InfoTrust/ }).click()
  await expect(sign).toHaveText('Microphone off. Tap the orb to talk.')
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(sign).toHaveText('Microphone open')
  await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1], { timeout: 15_000 }).toBe('off') // the greeting
  await say(page, 'question')
  await phase(page, 'speaking')
  await expect(sign).toHaveText('Microphone open') // so that it can be interrupted
  await phase(page, 'listening')
  const quiet = Date.now()
  await expect(sign).toHaveText('Microphone off', { timeout: 30_000 })
  await expect(page.getByText('Nobody spoke, so I stopped listening. Tap the orb to talk again.')).toBeVisible()
  expect(Date.now() - quiet).toBeGreaterThan(17_000)
  expect(Date.now() - quiet).toBeLessThan(24_000)
  expect((await inPage(page)).micOpen).toBe(false)
  await expect(answer(page)).toContainText('Answer 1 to: When do polls open?') // it can still be read
  await orb(page).click()
  await expect(sign).toHaveText('Microphone open')
  await phase(page, 'listening')
  expect(await inPage(page)).toMatchObject({ micOpen: true, requests: 2 })
  expect([log.transcribed, log.spoken.length]).toEqual([1, 2]) // one greeting, one answer
}))

test('nothing is uploaded before speech, and closing releases the microphone and stops the voice', () => withMic(FILES.silence, {}, async (page, context) => {
  const log = await scriptApi(context, [{ transcript: 'When do polls open?', language: 'en' }])
  await givePerson(page)
  await openVoice(page)
  await say(page, 'cough')
  await page.waitForTimeout(3000)
  expect(log.transcribed).toBe(0)
  await say(page, 'question')
  await phase(page, 'speaking')
  await page.waitForTimeout(500)
  expect((await inPage(page)).micOpen).toBe(true) // so that it can be interrupted
  await page.getByRole('button', { name: 'Close voice mode' }).click()
  const closed = await page.evaluate(() => performance.now())
  await expect.poll(async () => (await inPage(page)).micOpen).toBe(false)
  await expect.poll(async () => (await inPage(page)).own.at(-1)?.[1]).toBe('off')
  expect((await inPage(page)).own.at(-1)![0] - closed).toBeLessThan(300)
  const before = log.transcribed
  await page.waitForTimeout(2000)
  expect([log.transcribed, (await inPage(page)).own.at(-1)![1]]).toEqual([before, 'off'])
}))

for (const [name, viewport] of [['small phone', { width: 360, height: 640 }], ['Pixel 7', devices['Pixel 7'].viewport]] as const) {
  test(`${name}: without echo cancellation a tap on the orb interrupts, and everything fits`, () => withMic(FILES.silence, { device: { ...devices['Pixel 7'], viewport } }, async (page, context) => {
    const log = await scriptApi(context, [
      { transcript: 'When is the presidential election?', language: 'en' }, { transcript: 'When is the governorship election?', language: 'en' },
    ], { replySeconds: 15 }) // long enough for a slow computer to look around before the tap
    await givePerson(page, { leakDb: -4, cancels: false })
    await openVoice(page)
    await say(page, 'question')
    await phase(page, 'speaking')
    await expect(page.getByText('Tap the orb to interrupt.')).toBeVisible()
    await page.waitForTimeout(1500)
    await phase(page, 'speaking') // however loudly it hears itself
    const fits = async () => {
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width)
      for (const item of [orb(page), page.getByRole('button', { name: 'Close voice mode' })]) {
        const box = (await item.boundingBox())!
        expect(box.x).toBeGreaterThanOrEqual(0)
        expect(box.x + box.width).toBeLessThanOrEqual(viewport.width)
        expect(box.y).toBeGreaterThanOrEqual(0)
        expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(36) // a finger can hit it
      }
    }
    await fits()
    await expect(page.locator('.voice-answer p').nth(1)).toHaveText('Answer 1 to: When is the presidential election?')
    await expect(page.getByText('Here is what our sources say.')).toHaveCount(0)
    await expect(page.getByRole('link', { name: 'INEC · retrieved 18 December 2026' })).toBeVisible()
    await page.screenshot({ path: test.info().outputPath('speaking.png') })
    const tapped = await page.evaluate(() => performance.now())
    // By position: the orb moves with the voice, and tap() waits for it to be still.
    const at = (await orb(page).boundingBox())!
    await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
    await phase(page, 'listening')
    expect((await silenceAfter(page, tapped)).fromFirstSound).toBeLessThan(600) // the tap itself takes a while
    await page.waitForTimeout(400)
    await say(page, 'question')
    await expect(answer(page)).toContainText('Answer 2 to', { timeout: 15_000 })
    await fits()
    expect(log.asked).toHaveLength(2)
  }))
}
