/**
 * Synthetic sound for the voice tests: speech-like phrases, hums, coughs, knocks, room
 * noise and InfoTrust's own voice leaking into the microphone. Nothing here is a recording
 * of a person. The same seed always gives the same sound.
 */
import { readFileSync } from 'node:fs';

export const RATE = 16000;
export const FRAME = 512;

/** mulberry32: small, seedable and good enough for tests. */
export function random(seed) {
  let a = seed >>> 0;
  const next = () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return Object.assign(next, {
    between: (low, high) => low + (high - low) * next(),
    int: (low, high) => Math.floor(low + (high - low + 1) * next()),
    pick: (list) => list[Math.floor(next() * list.length)],
    chance: (p) => next() < p,
  });
}

function resonator(freq, width) {
  const r = Math.exp((-Math.PI * width) / RATE);
  const c = 2 * r * Math.cos((2 * Math.PI * freq) / RATE);
  let a = 0;
  let b = 0;
  return (x) => {
    const y = x * (1 - r) + c * a - r * r * b;
    b = a;
    a = y;
    return y;
  };
}

function join(parts) {
  const out = new Float32Array(parts.reduce((sum, part) => sum + part.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

/** Scale so that the loud parts have this level (dB below full scale). */
export function loudnessTo(samples, db) {
  let sum = 0;
  let n = 0;
  let peak = 1e-9;
  for (const v of samples) peak = Math.max(peak, Math.abs(v));
  for (const v of samples) {
    if (Math.abs(v) > peak * 0.05) {
      sum += v * v;
      n += 1;
    }
  }
  const gain = 10 ** (db / 20) / Math.sqrt(sum / Math.max(1, n));
  return samples.map((v) => Math.max(-1, Math.min(1, v * gain)));
}

const CLIPS = new URL('../fixtures/voices/', import.meta.url);
const clips = new Map();

/** One synthetic word or sentence (Flite), as samples from -1 to 1. */
export function clip(voice, name) {
  const key = `${voice}-${name}`;
  if (!clips.has(key)) {
    const bytes = readFileSync(new URL(`${key}.s16le`, CLIPS));
    clips.set(key, Float32Array.from({ length: bytes.length >> 1 }, (_, i) => bytes.readInt16LE(i * 2) / 32768));
  }
  return clips.get(key);
}

/** Flite voices: plain, high, fast and deep. See fixtures/voices/NOTICE.md. */
export const VOICES = ['slt', 'slt_high', 'rms', 'rms_quick', 'awb', 'awb_deep'];

/** The same words, higher and faster or lower and slower. */
function retuned(samples, rate) {
  return Float32Array.from({ length: Math.floor((samples.length - 1) / rate) }, (_, i) => {
    const at = i * rate;
    const k = Math.floor(at);
    return samples[k] + (samples[k + 1] - samples[k]) * (at - k);
  });
}

export const newVoice = (rnd) => ({ name: rnd.pick(VOICES), rate: rnd.between(0.88, 1.15) });

/** Synthetic speech of about this length. `first` fixes the opening word. */
export function speech(rnd, ms, db = -24, voice = newVoice(rnd), first = null) {
  const total = Math.round((ms / 1000) * RATE);
  const parts = [];
  let length = 0;
  while (length < total) {
    const word = !length && first ? first : rnd.pick(['q1', 'q1', 'abeg_wait', 'no', 'wait']);
    const part = retuned(clip(voice.name, word), voice.rate);
    parts.push(part);
    length += part.length;
  }
  return loudnessTo(join(parts).slice(0, total), db);
}

/** One whole word, such as "stop". */
export const word = (rnd, name, db = -24, voice = newVoice(rnd)) =>
  loudnessTo(retuned(clip(voice.name, name), voice.rate), db);

/** "mm-hmm" or "mmm". */
export const mmhmm = (rnd, db = -26, voice = newVoice(rnd)) => word(rnd, rnd.pick(['hum_mmhmm', 'hum_mm']), db, voice);

/** One to three bursts of rough noise. */
export function cough(rnd, db = -18) {
  const parts = [];
  for (let i = rnd.int(1, 3); i > 0; i -= 1) {
    const n = Math.round(rnd.between(0.12, 0.28) * RATE);
    const filters = [resonator(rnd.between(400, 700), 500), resonator(rnd.between(1300, 1900), 900), resonator(3200, 1500)];
    parts.push(Float32Array.from({ length: n }, (_, k) => {
      const x = rnd() - 0.5;
      return filters.reduce((sum, f) => sum + f(x), 0) * Math.min(1, k / 60) * Math.exp((-4 * k) / n);
    }), new Float32Array(Math.round(rnd.between(0.08, 0.2) * RATE)));
  }
  return loudnessTo(join(parts), db);
}

/** A cough with some voice in it, as many have: a short rough "uh" inside the noise. */
export function voicedCough(rnd, db = -18) {
  const parts = [];
  for (let i = rnd.int(1, 2); i > 0; i -= 1) {
    const n = Math.round(rnd.between(0.18, 0.32) * RATE);
    const filters = [resonator(rnd.between(450, 750), 200), resonator(rnd.between(1100, 1700), 400), resonator(2800, 900)];
    const share = rnd.between(0.2, 0.8);
    const from = Math.round(n * rnd.between(0.15, 0.35));
    const to = from + Math.round(rnd.between(0.05, 0.13) * RATE);
    let period = RATE / rnd.between(130, 320);
    let next = from;
    parts.push(Float32Array.from({ length: n }, (_, k) => {
      let x = (rnd() - 0.5) * (k >= from && k < to ? 1 - share : 1);
      if (k >= next && k < to) {
        x += share * 6;
        period *= rnd.between(0.94, 1.08); // rough, never quite regular
        next += period;
      }
      return filters.reduce((sum, f) => sum + f(x), 0) * Math.min(1, k / 60) * Math.exp((-3 * k) / n);
    }), new Float32Array(Math.round(rnd.between(0.08, 0.2) * RATE)));
  }
  return loudnessTo(join(parts), db);
}

/**
 * Another cough, built differently: a blast, a breathy middle and a voiced end whose voice fades
 * towards the high tones. The detector was not tuned with it, and takes most of them for a word.
 */
export function deepCough(rnd, db = -18) {
  const parts = [];
  for (let i = rnd.int(1, 3); i > 0; i -= 1) {
    const n = Math.round(rnd.between(0.2, 0.42) * RATE);
    const filters = [resonator(rnd.between(350, 900), 180), resonator(rnd.between(1000, 1900), 300), resonator(rnd.between(2300, 3200), 500)];
    const blast = rnd.between(0.02, 0.05) * RATE;
    const from = n * rnd.between(0.35, 0.6);
    const rough = rnd.between(0.02, 0.12);
    const breath = rnd.between(0.15, 0.7);
    const dull = rnd.between(0.2, 0.75);
    let period = RATE / rnd.between(95, 280);
    let next = from;
    let voice = 0;
    let air = 0;
    parts.push(Float32Array.from({ length: n }, (_, k) => {
      const noise = rnd() - 0.5;
      if (k >= next) {
        voice += 1;
        period *= 1 + rnd.between(-rough, rough);
        next += period;
      }
      voice *= 0.9;
      air += (1 - dull) * (noise - air);
      const loud = k < blast ? k / blast : k < from ? 0.45 + 0.55 * Math.exp(-(k - blast) / 700) : 0.6 * Math.exp((-2.5 * (k - from)) / (n - from));
      const x = loud * (k < from ? air * 2 : breath * air * 2 + (1 - breath) * voice * 1.5);
      return filters.reduce((sum, f) => sum + f(x), 0);
    }), new Float32Array(Math.round(rnd.between(0.06, 0.25) * RATE)));
  }
  return loudnessTo(join(parts), db);
}

/** InfoTrust's own "done" beep, as `voiceCue.ts` makes it. */
export function beep(tones = [[740, 0], [494, 0.1]]) {
  const out = new Float32Array(Math.round(0.21 * RATE));
  for (const [freq, at] of tones) {
    for (let k = 0; k < 0.09 * RATE; k += 1) {
      const t = k / RATE;
      const gain = t < 0.01 ? 0.0001 * 1500 ** (t / 0.01) : 0.15 * 1500 ** (-(t - 0.01) / 0.08);
      out[Math.round(at * RATE) + k] += gain * Math.sin(2 * Math.PI * freq * t);
    }
  }
  return out;
}

/** A door, a cup on a table. */
export function knock(rnd, db = -16) {
  const n = Math.round(rnd.between(0.05, 0.11) * RATE);
  const ring = resonator(rnd.between(180, 900), 120);
  return loudnessTo(Float32Array.from({ length: n }, (_, k) => ring(k < 40 ? rnd() - 0.5 : 0) * Math.exp((-5 * k) / n)), db);
}

/** Endless background: `hiss` (rain, fan), `hum` (generator) or `quiet`. */
export function background(rnd, kind, db) {
  const gain = 10 ** (db / 20);
  const low = resonator(rnd.between(250, 600), 900);
  const pitch = rnd.between(48, 62);
  let t = 0;
  return (out) => {
    for (let i = 0; i < out.length; i += 1) {
      t += 1 / RATE;
      let v = (rnd() - 0.5) * 2;
      v *= 1.73; // so that `db` is the real level
      if (kind === 'hiss') v = low(v) * 2.2 + v * 0.4;
      if (kind === 'hum') {
        v *= 0.25;
        for (let k = 1; k <= 8; k += 1) v += Math.sin(2 * Math.PI * pitch * k * t) / k;
        v *= 1.1;
      }
      out[i] += v * gain;
    }
  };
}

/**
 * InfoTrust's voice as it reaches the microphone: later, coloured by the loudspeaker and
 * the room, and quieter by `db`. -60 is good echo cancellation, -6 is none.
 */
export function leak(db, delayMs) {
  const gain = 10 ** (db / 20);
  const room = [[delayMs, 0.75], [delayMs + 11, 0.4], [delayMs + 27, 0.25], [delayMs + 46, 0.12]]
    .map(([ms, g]) => [Math.round((ms / 1000) * RATE), g]);
  const memory = new Float32Array(RATE);
  let at = 0;
  let previous = 0;
  return (own, out) => {
    for (let i = 0; i < own.length; i += 1) {
      memory[at] = own[i];
      let v = 0;
      for (const [delay, g] of room) v += memory[(at - delay + RATE) % RATE] * g;
      at = (at + 1) % RATE;
      const bright = v - 0.6 * previous; // small loudspeakers have little bass
      previous = v;
      out[i] += Math.tanh(bright * 1.5) * gain;
    }
  };
}
