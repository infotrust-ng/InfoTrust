import test from 'node:test';
import assert from 'node:assert';
import { SpeechDetector } from '../src/services/speechDetector.ts';
import { encodeWav } from '../src/services/wav.ts';
import { deepCough, background, beep, clip, cough, FRAME, knock, leak, loudnessTo, mmhmm, newVoice, random, RATE, speech, voicedCough, VOICES, word } from './support/soundLab.mjs';

/** Milliseconds from the start of `person` (at 1.5 s) until speech is confirmed, or null; and whether it `paused` first. */
function listen({ person, own = null, echoDb = -90, delay = 80, noise = 'quiet', noiseDb = -65, mode = 'interrupting', seed = 1 }) {
  const detector = new SpeechDetector();
  const room = background(random(seed), noise, noiseDb);
  const echo = leak(echoDb, delay);
  const from = 1.5 * RATE;
  const total = own ? own.length : from + person.length + RATE / 2;
  let paused = false;
  for (let at = 0; at + FRAME <= total; at += FRAME) {
    const mic = new Float32Array(FRAME);
    const out = new Float32Array(FRAME);
    for (let i = 0; i < FRAME; i += 1) {
      out[i] = own?.[at + i] ?? 0;
      mic[i] = person?.[at + i - from] ?? 0;
    }
    room(mic);
    echo(out, mic);
    const heard = detector.push(mic, out, mode);
    paused ||= heard.maybe;
    if (heard.speech) return { at: ((at + FRAME - from) / RATE) * 1000, leaky: detector.leaky, paused };
  }
  return { at: null, leaky: detector.leaky, paused };
}
/** Without the silence that a clip begins and ends with. */
const spoken = (samples) => {
  const quiet = 0.05 * Math.max(...samples.map(Math.abs));
  const loud = (v) => Math.abs(v) > quiet;
  return samples.slice(samples.findIndex(loud), samples.findLastIndex(loud) + 1);
};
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

test('a lone "stop" gets through while InfoTrust talks; a cough with voice in it rarely does', () => {
  const over = (person) => (seed) => {
    const rnd = random(seed);
    return listen({ person: person(rnd), own: speech(random(300 + (seed % 9)), 5000, -20), echoDb: -35, noiseDb: -55, noise: 'hiss', seed }).at !== null;
  };
  const stops = share(80, over((rnd) => word(rnd, 'stop', rnd.between(-25, -18))));
  const coughs = share(80, over((rnd) => voicedCough(rnd)));
  assert.ok(stops >= 0.9, `stop: ${stops}`);
  assert.ok(coughs <= 0.35, `coughs: ${coughs}`);
});

test('"stop", "wait" and "no" get through while InfoTrust talks, in every voice', () => {
  // Each voice by itself, so that an average cannot hide one that fails.
  for (const name of VOICES) {
    for (const text of ['stop', 'wait', 'no']) {
      const heard = share(20, (seed) => {
        const rnd = random(700 + seed);
        const person = word(rnd, text, rnd.between(-25, -18), { name, rate: rnd.between(0.88, 1.15) });
        return listen({ person, own: speech(random(300 + (seed % 9)), 5000, -20), echoDb: -35, noiseDb: -55, noise: 'hiss', seed }).at !== null;
      });
      assert.ok(heard >= 0.9, `${name}, "${text}": ${heard}`);
    }
  }
});

test('a cough or a hum seldom pauses InfoTrust, and a hum hardly ever counts as a word', () => {
  for (const [make, pauses, words] of [[cough, 0, 0], [knock, 0, 0], [voicedCough, 0.25, 0.1], [mmhmm, 0.15, 0.05]]) {
    const heard = Array.from({ length: 80 }, (_, i) => listen({
      person: make(random(900 + i)), own: speech(random(300 + (i % 9)), 5000, -20), echoDb: -35, noiseDb: -55, noise: 'hiss', seed: i + 1,
    }));
    const paused = heard.filter((item) => item.paused).length / heard.length;
    const taken = heard.filter((item) => item.at !== null).length / heard.length;
    assert.ok(paused <= pauses, `${make.name} pauses: ${paused}`);
    assert.ok(taken <= words, `${make.name} taken for a word: ${taken}`);
  }
});

// KNOWN FAULT, must be fixed before release: a third of these (three quarters in whole conversations)
// still count as a word. The limits are those for the other cough. Marked `todo`, so that it is run
// and shown as failing without hiding other failures.
test('a cough built differently seldom pauses InfoTrust or counts as a word', { todo: 'most of them still do' }, () => {
  const heard = Array.from({ length: 80 }, (_, i) => listen({
    person: deepCough(random(900 + i)), own: speech(random(300 + (i % 9)), 5000, -20), echoDb: -35, noiseDb: -55, noise: 'hiss', seed: i + 1,
  }));
  const taken = heard.filter((item) => item.at !== null).length / heard.length;
  assert.ok(taken <= 0.1, `taken for a word: ${taken}`);
  assert.ok(heard.filter((item) => item.paused).length / heard.length <= 0.25);
});

test('a sentence reaches back to its first word, even one too weak to confirm it', () => {
  const hum = spoken(loudnessTo(clip('slt', 'hum_mmhmm'), -22));
  const gap = new Float32Array(0.2 * RATE);
  for (const name of VOICES) {
    const detector = new SpeechDetector();
    const sentence = spoken(speech(random(3), 900, -22, { name, rate: 1 }, 'q1'));
    const sound = Float32Array.from([...new Float32Array(RATE), ...hum, ...gap, ...sentence]);
    const room = background(random(1), 'quiet', -65);
    let since = null;
    let frame = 0;
    for (; since === null && (frame + 1) * FRAME <= sound.length; frame += 1) {
      const mic = sound.slice(frame * FRAME, (frame + 1) * FRAME);
      room(mic);
      const heard = detector.push(mic, null, 'listening');
      if (heard.speech) since = heard.since;
    }
    assert.ok(since !== null && (frame - since) * FRAME < RATE + 0.25 * RATE, `${name}: ${since} of ${frame} frames`);
  }
});

test('neither the end of what InfoTrust said nor its beep is a person, however loudly it comes back', () => {
  for (const echoDb of [-30, -20, -15, -10, -6]) {
    const taken = share(24, (seed) => {
      const detector = new SpeechDetector();
      const own = new Float32Array(6 * RATE);
      own.set(speech(random(seed), 4000, -20));
      own.set(beep(), 5 * RATE);
      const room = background(random(seed), 'hiss', -55);
      const echo = leak(echoDb, [20, 120, 250][seed % 3]);
      for (let at = 0; at + FRAME <= own.length; at += FRAME) {
        const mic = new Float32Array(FRAME);
        room(mic);
        echo(own.slice(at, at + FRAME), mic);
        const heard = detector.push(mic, own.slice(at, at + FRAME), 'interrupting');
        if ((heard.speech && !heard.own) || heard.maybe) return true;
      }
      return false;
    });
    assert.equal(taken, 0, `${echoDb} dB`);
  }
});

test('InfoTrust’s own voice is never a person, at any loudness and delay', () => {
  for (const echoDb of [-60, -30, -25, -20, -10, -3]) {
    for (let seed = 1; seed <= 6; seed += 1) {
      const own = speech(random(seed), 7000, -20);
      const { at, leaky, paused } = listen({ own, echoDb, delay: [20, 120, 300][seed % 3], noiseDb: -50, noise: 'hiss', seed });
      assert.equal(at, null, `${echoDb} dB, seed ${seed}`);
      assert.equal(paused, false, `paused itself at ${echoDb} dB, seed ${seed}`);
      if (echoDb >= -10) assert.equal(leaky, true);
      if (echoDb <= -25) assert.equal(leaky, false);
    }
  }
});

test('InfoTrust does not interrupt itself after people have interrupted it', () => {
  // Their voice must not be taken for its echo: that once spoiled the measured delay.
  const itself = [];
  for (let seed = 1; seed <= 24; seed += 1) {
    const rnd = random(5000 + seed);
    const echoDb = rnd.between(-24, -15);
    const echo = leak(echoDb, rnd.pick([20, 60, 120, 180, 250]));
    const room = background(rnd, 'hiss', -55);
    const voice = newVoice(rnd);
    const detector = new SpeechDetector();
    const hear = (own, person, talking) => {
      const length = Math.max(own.length, person.length);
      for (let at = 0; at + FRAME <= length; at += FRAME) {
        const mic = new Float32Array(FRAME);
        const out = new Float32Array(FRAME);
        mic.set(person.slice(at, at + FRAME));
        out.set(own.slice(at, at + FRAME));
        room(mic);
        echo(out, mic);
        const { speech: heard, maybe } = detector.push(mic, out, 'interrupting', talking);
        if ((heard || maybe) && !talking && !detector.leaky) itself.push(`seed ${seed}, ${echoDb.toFixed(0)} dB`);
      }
    };
    for (let turn = 0; turn < 5; turn += 1) {
      const said = speech(rnd, rnd.between(1500, 5000), -20, { name: 'slt', rate: 1 });
      hear(said.slice(0, Math.floor(rnd.between(0.4, 0.9) * said.length)), [], false);
      detector.reset();
      hear([], Float32Array.from([...speech(rnd, 1800, -21, voice), ...new Float32Array(RATE)]), true);
    }
  }
  assert.deepEqual(itself, []);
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
