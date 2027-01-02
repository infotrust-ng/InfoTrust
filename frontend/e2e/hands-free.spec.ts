import { test, expect, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { setHost } from './support/helpers'
import { FILES, dir, stubVoiceApi, watchConsole, withMic } from './support/fakeMic'

/**
 * Hands-free wake in a real Chromium: the AudioWorklet, the worker, the WebAssembly
 * runtime and the three ONNX models all run. Only the sound source is a file, played
 * (looped) by Chromium's fake microphone: a synthetic voice saying "info trust".
 */

const RATE = 16000
const WAKE = path.join(dir, 'info-trust.wav')

function writeWav16k(file: string, pcm: Int16Array) {
  const data = Buffer.alloc(pcm.length * 2)
  pcm.forEach((s, i) => data.writeInt16LE(s, i * 2))
  const head = Buffer.alloc(44)
  head.write('RIFF', 0); head.writeUInt32LE(36 + data.length, 4); head.write('WAVE', 8)
  head.write('fmt ', 12); head.writeUInt32LE(16, 16); head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22)
  head.writeUInt32LE(RATE, 24); head.writeUInt32LE(RATE * 2, 28); head.writeUInt16LE(2, 32); head.writeUInt16LE(16, 34)
  head.write('data', 36); head.writeUInt32LE(data.length, 40)
  fs.writeFileSync(file, Buffer.concat([head, data]))
}

// 3 s of quiet, "info trust", then 4 s of quiet; Chromium loops it.
const clip = fs.readFileSync(new URL('../tests/fixtures/infotrust-flite-slt.s16le', import.meta.url))
const wave = new Int16Array(RATE * 3 + clip.length / 2 + RATE * 4)
for (let i = 0; i < clip.length / 2; i++) wave[RATE * 3 + i] = clip.readInt16LE(i * 2)
writeWav16k(WAKE, wave)

const dialog = (page: Page) => page.getByRole('dialog', { name: 'InfoTrust Voice' })
const launcher = (page: Page) => page.locator('.voice-launcher')

async function turnOnHandsFree(page: Page) {
  await page.goto('/')
  await launcher(page).click()
  await expect(dialog(page)).toBeVisible()
  const toggle = page.getByRole('switch', { name: 'Hands-free' })
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  // Voice is open, so the wake listener waits for it to close, and says nothing about it.
  await expect(page.locator('.voice-hands-free')).toHaveAttribute('data-state', 'paused')
  await expect(page.locator('#hands-free-status')).toHaveCount(0)
  await page.getByRole('button', { name: 'Close voice mode' }).click()
  await expect(dialog(page)).toBeHidden()
}

test.beforeEach(async ({ request }, info) => {
  test.skip(info.project.name !== 'chromium', 'Fake capture flags are set per Chromium launch')
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
})

test('saying “InfoTrust” opens voice, which says hello and then listens without a tap', () => withMic(WAKE, {}, async (page, context) => {
  test.setTimeout(90_000)
  const errors = watchConsole(page)
  const calls = await stubVoiceApi(context)
  await turnOnHandsFree(page)
  await expect(launcher(page)).toHaveAttribute('data-hands-free', /loading|listening/)
  await expect(dialog(page)).toBeVisible({ timeout: 45_000 })
  await expect(page.getByTestId('voice-orb')).toHaveAttribute('data-phase', /requesting|listening/, { timeout: 15_000 })
  // The greeting was fetched as speech before the first question was recorded.
  expect(calls.filter((p) => p.endsWith('/voice/speak'))).toHaveLength(1)
  expect(calls.filter((p) => p.endsWith('/voice/transcribe'))).toHaveLength(0)
  expect(errors).toEqual([])
}))

test('silence never opens voice, and the launcher shows it is listening', () => withMic(FILES.silence, {}, async (page, context) => {
  test.setTimeout(60_000)
  await stubVoiceApi(context)
  await turnOnHandsFree(page)
  await expect(launcher(page)).toHaveAttribute('data-hands-free', 'listening', { timeout: 30_000 })
  await expect(launcher(page)).toContainText('Say “InfoTrust”')
  await page.waitForTimeout(8_000)
  await expect(dialog(page)).toBeHidden()

  // Remembered after a reload, but the browser needs a tap before audio can start.
  await page.reload()
  await expect(page.getByText('Tap anywhere to start listening for “InfoTrust”.')).toBeVisible()
  await page.mouse.click(5, 300)
  await expect(launcher(page)).toHaveAttribute('data-hands-free', 'listening', { timeout: 30_000 })

  // Turned off: the launcher goes back to normal.
  await launcher(page).click()
  await page.getByRole('switch', { name: 'Hands-free' }).click()
  await page.getByRole('button', { name: 'Close voice mode' }).click()
  await expect(launcher(page)).toHaveAttribute('data-hands-free', 'off')
  await expect(launcher(page)).toContainText('Talk to InfoTrust')
}))

test('a blocked microphone switches hands-free off and says why', () => withMic(FILES.silence, { grant: false }, async (page, context) => {
  await stubVoiceApi(context)
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Permission denied', 'NotAllowedError'))
  })
  await turnOnHandsFree(page)
  await expect(launcher(page)).toHaveAttribute('data-hands-free', 'denied', { timeout: 30_000 })
  await expect(launcher(page)).toContainText('Talk to InfoTrust')
  await launcher(page).click()
  await expect(page.getByRole('switch', { name: 'Hands-free' })).toHaveAttribute('aria-checked', 'false')
  await expect(page.getByText(/Microphone blocked/)).toBeVisible()
}))

test('the voice screen shows no explanatory text; privacy is one tap away', () => withMic(FILES.silence, {}, async (page, context) => {
  await stubVoiceApi(context)
  await page.goto('/')
  await launcher(page).click()
  await expect(dialog(page)).toBeVisible()
  await expect(page.getByText(/turn ends when you pause/)).toHaveCount(0)
  await expect(page.getByText(/misses about 1 in 4/)).toHaveCount(0)
  await expect(page.locator('#hands-free-status')).toHaveCount(0)
  const note = page.getByText(/sent to a speech company outside InfoTrust/)
  await expect(note).toBeHidden()
  await page.getByText('Privacy', { exact: true }).click()
  await expect(note).toBeVisible()
  await expect(note).toContainText(/may keep what they receive/)
  await expect(page.getByText(/checked on this device only/)).toBeVisible()
}))
