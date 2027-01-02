/**
 * A phone for the voice tests: a clock, a microphone in a room, and a loudspeaker whose
 * sound may leak back into the microphone. Time moves only with `advance`, 32 ms of sound
 * at a time, so a conversation of minutes runs in a moment and always the same way.
 */
import { background, FRAME, leak, RATE } from './soundLab.mjs';

export const FRAME_MS = (FRAME / RATE) * 1000;

/** Lets everything that is waiting only for a promise go on. */
export async function settle(rounds = 30) {
  for (let i = 0; i < rounds; i += 1) await null;
}

export function fakePhone({
  random = () => 0.5, noise = 'quiet', noiseDb = -65, echoDb = -70, echoDelay = 60, echoCancelled = true,
} = {}) {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  const people = []; // sound reaching the microphone from outside: { at (in samples), samples }
  const playing = new Set();
  const room = background(random, noise, noiseDb);
  let echo = leak(echoDb, echoDelay);
  let listener = null;
  let samplesDone = 0;

  const phone = {
    opened: 0,
    refuse: null,
    get micOpen() { return listener !== null; },
    /** What is being said, or was paused, and how far it has got. */
    get answer() { return [...playing].find((item) => item.answer) ?? null; },
    get playing() { return [...playing].some((item) => item.answer && !item.paused); },
    now: () => now,
    setTimer(fn, ms) {
      timers.set(nextId, { at: now + ms, fn });
      return nextId++;
    },
    clearTimer: (id) => void timers.delete(id),
    setEcho(db, delay = echoDelay) { echo = leak(db, delay); },

    /** A person, a cough, a door: from `inMs` from now. Returns when it ends. */
    sound(samples, inMs = 0) {
      const at = samplesDone + Math.round((inMs / 1000) * RATE);
      people.push({ at, samples });
      return now + inMs + (samples.length / RATE) * 1000;
    },

    createMic: () => ({
      async open(events) {
        if (phone.refuse) throw phone.refuse;
        phone.opened += 1;
        listener = events;
        this.events = events;
        return { echoCancelled };
      },
      close() { if (listener && listener === this.events) listener = null; },
    }),
    unplug: () => listener?.onLost(),

    /** Plays samples through the loudspeaker. */
    play(samples, { answer = true, onEnd } = {}) {
      let finish;
      const done = new Promise((resolve) => { finish = resolve; });
      const item = { samples, at: 0, paused: false, answer, end() { playing.delete(item); onEnd?.(); finish(); } };
      playing.add(item);
      return {
        done, level: null, item,
        pause() { item.paused = true; },
        resume() { item.paused = false; },
        stop() { if (playing.has(item)) item.end(); },
      };
    },

    async advance(ms) {
      const end = now + ms;
      while (now < end) {
        const next = now + FRAME_MS;
        for (;;) {
          let due = null;
          for (const [id, timer] of timers) if (timer.at <= next && (!due || timer.at < due[1].at)) due = [id, timer];
          if (!due) break;
          timers.delete(due[0]);
          now = Math.max(now, due[1].at);
          await due[1].fn();
          await settle();
        }
        now = next;
        const own = new Float32Array(FRAME);
        let ended = false;
        for (const item of [...playing]) {
          if (item.paused) continue;
          for (let i = 0; i < FRAME; i += 1) own[i] += item.samples[item.at + i] ?? 0;
          item.at += FRAME;
          if (item.at >= item.samples.length) {
            item.end();
            ended = true;
          }
        }
        const mic = new Float32Array(FRAME);
        for (let k = people.length - 1; k >= 0; k -= 1) {
          const { at, samples } = people[k];
          for (let i = Math.max(0, at - samplesDone); i < FRAME; i += 1) {
            const from = samplesDone + i - at;
            if (from >= samples.length) break;
            mic[i] += samples[from];
          }
          if (at + samples.length <= samplesDone) people.splice(k, 1);
        }
        samplesDone += FRAME;
        room(mic);
        echo(own, mic);
        if (ended) await settle();
        phone.onFrame?.();
        listener?.onFrame(mic, own);
        await settle();
      }
    },

    async until(condition, limitMs = 60_000) {
      const end = now + limitMs;
      while (!condition() && now < end) await phone.advance(FRAME_MS);
      return condition();
    },
  };
  return phone;
}
