import test from 'node:test';
import assert from 'node:assert/strict';
import { WakeGate, wakeSettings } from '../src/services/wakeDetection.ts';

test('invalid or absent configuration uses the measured defaults', () => {
  const defaults = { threshold: 0.8, patience: 3, cooldownMs: 2000 };
  assert.deepEqual(wakeSettings(), defaults);
  assert.deepEqual(wakeSettings({ VITE_WAKE_THRESHOLD: ' ', VITE_WAKE_PATIENCE: '1.5', VITE_WAKE_COOLDOWN_MS: '-1' }), defaults);
});

test('custom threshold, consecutive frames, reset and cooldown boundary', () => {
  const gate = new WakeGate(wakeSettings({ VITE_WAKE_THRESHOLD: '0.6', VITE_WAKE_PATIENCE: '2', VITE_WAKE_COOLDOWN_MS: '500' }));
  const score = (s, t) => gate.acceptScore(s, t);
  assert.equal(score(0.7, 0), false);
  assert.equal(score(0.6, 80), false);
  assert.equal(score(0.7, 160), false);
  assert.equal(score(0.7, 240), true);
  gate.resetFrames();
  assert.equal(gate.acceptWake(739), false);
  assert.equal(score(1, 739), false);
  assert.equal(score(1, 740), false);
  assert.equal(score(1, 820), true);
});

test('the shipped ONNX models detect a synthetic “info trust” after silence', async t => {
  const { readFile } = await import('node:fs/promises');
  const { env } = await import('onnxruntime-web/wasm');
  const { loadWakeModel } = await import('../src/services/wakeModel.ts');
  env.wasm.numThreads = 1;
  const base = new URL('../public/', import.meta.url);
  t.mock.method(globalThis, 'fetch', async url => new Response(await readFile(new URL(url))));
  const predict = await loadWakeModel(base.href);
  const gate = new WakeGate(wakeSettings());

  // Flite's “slt” voice saying “info trust”, mono 16 kHz signed little-endian PCM.
  const utterance = await readFile(new URL('./fixtures/infotrust-flite-slt.s16le', import.meta.url));
  const pcm = new Float32Array(48000 + utterance.length / 2 + 32000);
  for (let i = 0; i < utterance.length / 2; i++) pcm[48000 + i] = utterance.readInt16LE(i * 2);
  const wakes = [];
  for (let i = 0; i + 1280 <= pcm.length; i += 1280) {
    const score = await predict(pcm.subarray(i, i + 1280));
    if (score !== null && gate.acceptScore(score, i / 16)) wakes.push(i / 16);
  }
  assert.equal(wakes.length, 1);
  assert.ok(wakes[0] >= 3000);
});
