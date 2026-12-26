import test from 'node:test';
import assert from 'node:assert';
import { SpeechDetector } from '../src/services/speechDetector.ts';
import { encodeWav } from '../src/services/wav.ts';
import { background, clip, cough, FRAME, knock, leak, loudnessTo, mmhmm, random, RATE, speech, VOICES } from './support/soundLab.mjs';

/** Milliseconds from the start of `person` (at 1.5 s) until speech is confirmed, or null. */
function listen({ person, own = null, echoDb = -90, delay = 80, noise = 'quiet', noiseDb = -65, mode = 'interrupting', seed = 1 }) {
  const detector = new SpeechDetector();
  const room = background(random(seed), noise, noiseDb);
  const echo = leak(echoDb, delay);
  const from = 1.5 * RATE;
  const total = own ? own.length : from + person.length + RATE / 2;
  for (let at = 0; at + FRAME <= total; at += FRAME) {
    const mic = new Float32Array(FRAME);
    const out = new Float32Array(FRAME);
    for (let i = 0; i < FRAME; i += 1) {
      out[i] = own?.[at + i] ?? 0;
      mic[i] = person?.[at + i - from] ?? 0;
    }
    room(mic);
    echo(out, mic);
    if (detector.push(mic, out, mode).speech) return { at: ((at + FRAME - from) / RATE) * 1000, leaky: detector.leaky };
  }
  return { at: null, leaky: detector.leaky };
}
const share = (n, hit) => Array.from({ length: n }, (_, i) => hit(i + 1)).filter(Boolean).length / n;

test('speech is confirmed quickly, in a quiet and in a noisy room', () => {
  for (const [noise, noiseDb] of [['quiet', -65], ['hiss', -45], ['hum', -42]]) {
    const heard = share(40, (seed) => {
      const { at } = listen({ person: speech(random(seed), 1500, -22), noise, noiseDb, seed });
      return at !== null && at < 1100;
    });
    assert.ok(heard >= 0.9, `${noise}: ${heard}`);
  }
});

test('"stop" and "abeg wait" are short, but heard', () => {
  for (const voice of VOICES) {
    for (const name of ['stop', 'abeg_wait']) {
      const { at } = listen({ person: loudnessTo(clip(voice, name), -22), mode: 'listening' });
      assert.ok(at !== null, `${voice} ${name}`);
    }
  }
});

test('coughs, knocks, "mm-hmm" and steady noise are not speech', () => {
  assert.equal(share(60, (seed) => listen({ person: cough(random(seed)), seed }).at !== null), 0);
  assert.equal(share(60, (seed) => listen({ person: knock(random(seed)), seed }).at !== null), 0);
  assert.equal(share(60, (seed) => listen({ person: mmhmm(random(seed)), seed }).at !== null), 0);
  for (const noise of ['hiss', 'hum']) {
    assert.equal(share(20, (seed) => listen({ person: new Float32Array(2 * RATE), noise, noiseDb: -34, seed }).at !== null), 0);
  }
});

test('InfoTrust’s own voice is never a person, at any loudness and delay', () => {
  for (const echoDb of [-60, -30, -25, -20, -10, -3]) {
    for (let seed = 1; seed <= 6; seed += 1) {
      const own = speech(random(seed), 7000, -20);
      const { at, leaky } = listen({ own, echoDb, delay: [20, 120, 300][seed % 3], noiseDb: -50, noise: 'hiss', seed });
      assert.equal(at, null, `${echoDb} dB, seed ${seed}`);
      if (echoDb >= -10) assert.equal(leaky, true);
      if (echoDb <= -25) assert.equal(leaky, false);
    }
  }
});

test('a person is heard over a quiet leak of InfoTrust’s voice', () => {
  const heard = share(40, (seed) => {
    const own = speech(random(1000 + seed), 5000, -20);
    const { at } = listen({ person: speech(random(seed), 1500, -22), own, echoDb: -28, seed });
    return at !== null && at > 0 && at < 1100;
  });
  assert.ok(heard >= 0.9, String(heard));
});

test('recordings are sent as 16 kHz mono WAV', async () => {
  const blob = encodeWav([Float32Array.of(0, 0.5), Float32Array.of(-1, 2)]);
  const view = new DataView(await blob.arrayBuffer());
  assert.equal(blob.type, 'audio/wav');
  assert.deepEqual([view.byteLength, view.getUint32(24, true), view.getUint32(40, true)], [52, 16000, 8]);
  assert.deepEqual([44, 46, 48, 50].map((at) => view.getInt16(at, true)), [0, 16383, -32767, 32767]);
});
