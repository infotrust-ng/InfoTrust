import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { WakeGate, WAKE_SETTINGS } from '../src/services/wake/wakeGate.ts';

const models = new URL('../src/services/wake/models/', import.meta.url);

async function detector(t) {
  const { env } = await import('onnxruntime-web/wasm');
  const { loadWakeModel } = await import('../src/services/wake/wakeModel.ts');
  env.wasm.numThreads = 1;
  t.mock.method(globalThis, 'fetch', async (url) => new Response(await readFile(new URL(url))));
  return loadWakeModel({
    mel: new URL('melspectrogram.onnx', models).href,
    embedding: new URL('embedding_model.onnx', models).href,
    classifier: new URL('infotrust.onnx', models).href,
  });
}

/** Stream 16-bit-scaled audio through the model in 80 ms frames; returns wake times in ms. */
async function wakes(predict, pcm) {
  const gate = new WakeGate(WAKE_SETTINGS);
  const found = [];
  for (let i = 0; i + 1280 <= pcm.length; i += 1280) {
    const score = await predict(pcm.subarray(i, i + 1280));
    if (score !== null && gate.accept(score, i / 16)) found.push(i / 16);
  }
  return found;
}

test('the shipped models wake once on a recorded “info trust” after silence', async (t) => {
  const predict = await detector(t);
  // Flite's “slt” voice saying “info trust”: mono 16 kHz signed little-endian PCM.
  const utterance = await readFile(new URL('./fixtures/infotrust-flite-slt.s16le', import.meta.url));
  const pcm = new Float32Array(48000 + utterance.length / 2 + 32000);
  for (let i = 0; i < utterance.length / 2; i++) pcm[48000 + i] = utterance.readInt16LE(i * 2);
  const found = await wakes(predict, pcm);
  assert.equal(found.length, 1);
  assert.ok(found[0] >= 3000, 'not before the word is said');
});

test('silence and steady noise never wake it', async (t) => {
  const predict = await detector(t);
  let seed = 7;
  const random = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648) * 2 - 1;
  const pcm = new Float32Array(16000 * 12);
  for (let i = 16000 * 4; i < pcm.length; i++) pcm[i] = random() * 3000; // 4 s silence, 8 s noise
  assert.deepEqual(await wakes(predict, pcm), []);
});
