/**
 * Decides on this device whether a person is speaking to InfoTrust. UI-free and
 * browser-free: it is given sound, 32 ms at a time, and keeps none of it.
 *
 * Speech has to be louder than the room, voiced (a pitch), open-mouthed at some point,
 * and last. That leaves out knocks, steady noise, most coughs, and hums like "mm-hmm".
 * A word as short as "stop" cannot last, so it needs a steadier pitch than a cough has.
 *
 * While InfoTrust talks, its own voice may leak from the loudspeaker into the microphone
 * when echo cancellation is weak. Each frame therefore comes with what InfoTrust was
 * playing at that moment. From the last seconds of both, the detector learns whether the
 * microphone follows InfoTrust's voice, how late, and how loudly. Sound that this explains
 * never counts as a person. When the leak is nearly as loud as a person, nothing can tell
 * them apart safely: `leaky` is then true and only a tap may interrupt.
 */

export const SAMPLE_RATE = 16000;
/** 32 ms, and a power of two for the transform. */
export const FRAME_SIZE = 512;
export const FRAME_MS = (FRAME_SIZE / SAMPLE_RATE) * 1000;

/** `listening`: a turn is expected. `interrupting`: InfoTrust is busy, so be stricter. */
export type DetectorMode = 'listening' | 'interrupting';

export interface Heard {
  /** Loudness of the frame, 0..1. */
  rms: number;
  /** Louder than the room. */
  sound: boolean;
  /** With a pitch, as a voice has. */
  voiced: boolean;
  /** Speech is confirmed as of this frame. */
  speech: boolean;
  /** Frames since its first sound, this one included: speech may take a second to confirm. */
  since: number;
  /** It sounds like speech, but InfoTrust's own voice explains it (or may, so early on). */
  echo: boolean;
  /** InfoTrust's voice or a beep may be reaching the microphone at this moment. */
  own: boolean;
  /** A voice that InfoTrust's own does not explain, also while a person is being recorded. */
  person: boolean;
}

const BANDS = 14;
const LOW_HZ = 150;
const HIGH_HZ = 5000;
/** Recent frames kept for a decision: 0.77 s. */
const WINDOW = 24;
/** Echo reaches the microphone up to this much later (loudspeaker, room, Bluetooth). */
const MAX_LAG = 14;
/** The room's loudness is learned from the last 3 s outside speech. */
const ROOM_FRAMES = 94;
const FLOOR_DB = -75;

interface Need {
  /** Voiced frames that must be present, */
  voiced: number;
  /** of which open-mouthed, */
  open: number;
  /** which means at least this much energy above the lowest tones, in dB. */
  openDb: number;
}
const NEED: Record<DetectorMode, Need> = {
  // A deep voice saying one short word must be heard. A hum may get through: nothing is cut off.
  listening: { voiced: 3, open: 1, openDb: -11.5 },
  // Hums stay below this; most spoken words reach above it.
  interrupting: { voiced: 4, open: 2, openDb: -8.5 },
};
/** Two open frames this regular are enough: "stop". The pitch of a cough is rougher. */
const VOICED = 0.55;
const CLEAR = 0.65;
const CLEAR_FRAMES = 2;
/** Below this the frame is silence whatever the room is like. */
export const MIN_RMS = 0.004;
/** Quiet frames inside a run of sound: between the parts of a word, and between words. */
const GAP = 4;
const PAUSE = 20;
/** Constant noise must not make a run endless: 2.4 s. */
export const LONGEST_RUN = 75;
const OVER_ROOM = 2.5;
/** InfoTrust's voice and the microphone compared over the last 3 s of it talking. */
const ECHO_FRAMES = 94;
/** Every half second. */
const LEARN_EVERY = 16;
/** The least overlap worth comparing: 0.4 s. */
const ECHO_KNOWN = 13;
/** Only now could even a late echo have shown itself: 0.9 s, once in a conversation. */
const ECHO_SETTLED = MAX_LAG + ECHO_KNOWN;
/** A person has to be this much louder than the leak, in dB, */
const OVER_ECHO_DB = 9;
/** in this many bands. */
const OVER_ECHO_BANDS = 5;
/** Enough to say for the whole conversation that the leak is too loud: 2 s. */
const ECHO_CERTAIN = 62;
/** A leak louder than this, about 12 dB under a person at arm's length, is too loud. */
const LEAKY_RMS = 0.012;

interface Frame {
  at: number;
  sound: boolean;
  voiced: boolean;
  /** In dB; see `openness`. */
  open: number;
  /** Open, and with the steady pitch of a word. */
  clear: boolean;
  rms: number;
  mic: Float32Array;
  own: Float32Array;
  ownLoud: boolean;
}

interface EchoPath {
  lag: number;
  /** What each band of InfoTrust's voice loses on its way to the microphone, in dB. */
  gain: Float32Array;
}

export class SpeechDetector {
  /** The last frames, whatever they hold. */
  private frames: Frame[] = [];
  /** The last frames in which InfoTrust could be heard, for learning the echo. */
  private talk: Frame[] = [];
  /** The very last frames, a person's included: as many as the latest echo needs. */
  private past: Frame[] = [];
  private count = 0;
  /** Frames since the first sound of what may become speech, and since the last one. */
  private runLength = 0;
  private runQuiet = 0;
  private sinceOwn = Infinity;
  private room: number[] = [];
  private roomLevel = 0;
  private path: EchoPath | null = null;
  /** For each delay, how closely the microphone has followed InfoTrust's voice so far. */
  private readonly likeness = new Float32Array(MAX_LAG + 1);
  private learnedAt = -Infinity;
  private closest = 0;
  /** Frames the likeness rests on. */
  private compared = 0;
  /** What each band usually loses, and the frames that rests on. */
  private readonly usualGain = new Float32Array(BANDS);
  private readonly heardIn = new Float32Array(BANDS);
  private tooLoud = false;
  private comesBack = false;
  private follows = false;

  /** Echo cancellation is not good enough here to interrupt by voice. */
  get leaky(): boolean {
    return this.tooLoud;
  }

  /** InfoTrust's voice does reach the microphone, loudly enough to be transcribed with a person's. */
  get hearsItself(): boolean {
    return this.comesBack;
  }

  /** The microphone follows InfoTrust's voice, however faintly: a speech service may still hear it. */
  get echoes(): boolean {
    return this.follows;
  }

  /** Forget the sound so far, but neither the room nor the echo. */
  reset() {
    this.frames = [];
    this.runLength = 0;
  }

  push(mic: Float32Array, own: Float32Array | null, mode: DetectorMode, talking = false): Heard {
    this.count += 1;
    const rms = loudness(mic);
    const ownLoud = own !== null && loudness(own) > 0.0005;
    this.sinceOwn = ownLoud ? 0 : this.sinceOwn + 1;
    const ownHeard = this.sinceOwn <= MAX_LAG;
    if (!talking && !ownHeard) this.learnRoom(rms);
    const sound = rms > Math.max(MIN_RMS, this.roomLevel * OVER_ROOM);
    const spectrum = sound || ownHeard ? powerSpectrum(mic) : null;
    const pitch = sound ? pitchStrength(mic) : 0;
    const open = sound ? openness(spectrum!) : -Infinity;
    const frame: Frame = {
      at: this.count,
      sound,
      voiced: pitch > VOICED,
      open,
      clear: open > NEED.interrupting.openDb && pitch > CLEAR,
      rms,
      mic: spectrum ? bandLevels(spectrum) : SILENT,
      own: ownLoud ? bandLevels(powerSpectrum(own!)) : SILENT,
      ownLoud,
    };
    this.frames.push(frame);
    if (this.frames.length > WINDOW) this.frames.shift();
    this.past.push(frame);
    if (this.past.length > MAX_LAG + 3) this.past.shift();
    // Not while a person speaks: their voice says nothing about the echo.
    if (ownHeard && !talking) {
      this.talk.push(frame);
      if (this.talk.length > ECHO_FRAMES) this.talk.shift();
      if (this.talk.length >= ECHO_SETTLED && this.count % LEARN_EVERY === 0) this.learnEcho();
    }

    // How far back a sentence reaches, words too weak to confirm it included, but not InfoTrust's.
    const theirs = sound && !(ownHeard && this.path && !this.beyondEcho(frame));
    this.runQuiet = theirs ? 0 : this.runQuiet + 1;
    if (this.runQuiet > PAUSE) this.runLength = 0;
    else if (theirs || this.runLength) this.runLength = Math.min(LONGEST_RUN, this.runLength + 1);

    const heard: Heard = { rms, sound, voiced: frame.voiced, speech: false, since: 0, echo: false, own: this.sinceOwn <= (this.path ? this.path.lag + 2 : MAX_LAG), person: false };
    heard.person = heard.voiced && (!heard.own || (this.path !== null && this.beyondEcho(frame, this.past)));
    if (!sound || talking) return heard;
    const run = this.frames.slice(this.start());
    const need = NEED[mode];
    const enough = (list: Frame[]) =>
      (list.length >= need.voiced && list.filter((item) => item.open > need.openDb).length >= need.open) ||
      // Not where InfoTrust's own voice comes back: a stray syllable of it is as short.
      (!this.comesBack && list.filter((item) => item.clear).length >= CLEAR_FRAMES);
    const voiced = run.filter((item) => item.voiced);
    if (!enough(voiced)) return heard;
    const settled = this.path !== null || this.talk.length >= ECHO_SETTLED;
    if (ownHeard && !settled) return { ...heard, echo: true };
    // The evidence may still hold the end of what InfoTrust said, after it has fallen silent.
    if (voiced.some((item) => this.talk.includes(item))) {
      this.learnEcho();
      const theirsOnly = voiced.filter((item) => !this.talk.includes(item) || (settled && this.beyondEcho(item)));
      if (!enough(theirsOnly)) return { ...heard, echo: true };
    }
    const since = Math.max(run.length, this.runLength);
    this.talk = this.talk.filter((item) => item.at <= this.count - since); // that was a person
    return { ...heard, speech: true, since };
  }

  /** Where the sound to judge began. */
  private start(): number {
    let first = this.frames.length - 1;
    let quiet = 0;
    for (let i = this.frames.length - 1; i >= 0 && quiet <= GAP; i -= 1) {
      if (this.frames[i].sound) {
        first = i;
        quiet = 0;
      } else quiet += 1;
    }
    return first;
  }

  private learnRoom(rms: number) {
    this.room.push(rms);
    if (this.room.length > ROOM_FRAMES) this.room.shift();
    // The quieter part of the last seconds: steady noise raises it, a few words do not.
    if (this.room.length >= 8) this.roomLevel = percentile(this.room, 0.2);
  }

  private learnEcho() {
    const talk = this.talk;
    const learning = talk.length >= ECHO_SETTLED && this.count - this.learnedAt >= LEARN_EVERY;
    if (learning) {
      // The delay belongs to the phone and does not change. A few seconds of one voice can
      // resemble themselves at a wrong delay, so the whole conversation decides.
      this.compared = Math.min(this.compared + talk.length, 12 * ECHO_FRAMES);
      const share = talk.length / this.compared;
      this.closest = 0;
      for (let late = 0; late <= MAX_LAG; late += 1) {
        const likeness = alike(talk, late);
        this.likeness[late] += share * (likeness - this.likeness[late]);
        this.closest = Math.max(this.closest, likeness);
      }
      this.learnedAt = this.count;
    }
    const best = this.closest;
    const lag = this.likeness.indexOf(Math.max(...this.likeness));
    if (lag !== this.path?.lag) this.heardIn.fill(0); // what was learned belongs to another delay
    // Used even when nothing is alike: noise can hide a leak that its loudest moments still
    // carry over. With no leak at all the gain comes out so low that every person is beyond it.
    const gain = new Float32Array(BANDS);
    for (let band = 0; band < BANDS; band += 1) {
      const lost: number[] = [];
      for (let i = lag; i < talk.length; i += 1) {
        if (talk[i - lag].own[band] > -45) lost.push(talk[i].mic[band] - talk[i - lag].own[band]);
      }
      const now = lost.length ? percentile(lost, 0.5) : null;
      if (now !== null && learning) {
        this.heardIn[band] = Math.min(this.heardIn[band] + lost.length, 6 * ECHO_FRAMES);
        this.usualGain[band] += (lost.length / this.heardIn[band]) * (now - this.usualGain[band]);
      }
      // The louder of the usual leak and the present one: the phone may have been turned up.
      const usual = this.heardIn[band] ? this.usualGain[band] : -20;
      gain[band] = now === null ? usual : this.heardIn[band] ? Math.max(usual, now) : now;
    }
    this.path = { lag, gain };
    const leak: number[] = [];
    for (let i = lag; i < talk.length; i += 1) if (talk[i - lag].ownLoud) leak.push(talk[i].rms);
    if (leak.length >= ECHO_KNOWN && best > 0.4) {
      this.follows = true;
      if (percentile(leak, 0.6) > MIN_RMS) this.comesBack = true;
    }
    if (leak.length >= ECHO_CERTAIN && best > 0.5 && percentile(leak, 0.6) > LEAKY_RMS) this.tooLoud = true;
  }

  /** Louder than InfoTrust's own voice would be at this moment. */
  private beyondEcho(frame: Frame, among = this.talk): boolean {
    const at = among.indexOf(frame);
    if (at < 0) return true;
    const { lag, gain } = this.path!;
    let over = 0;
    for (let band = 0; band < BANDS; band += 1) {
      let own = FLOOR_DB;
      for (let late = Math.max(0, lag - 1); late <= lag + 2; late += 1) {
        if (at - late >= 0) own = Math.max(own, among[at - late].own[band]);
      }
      if (frame.mic[band] > Math.max(own + gain[band], -60) + OVER_ECHO_DB) over += 1;
    }
    return over >= OVER_ECHO_BANDS;
  }
}

function percentile(values: number[], share: number): number {
  return [...values].sort((a, b) => a - b)[Math.floor(values.length * share)];
}

const SILENT = new Float32Array(BANDS).fill(FLOOR_DB);

export function loudness(samples: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i += 1) sum += samples[i] * samples[i];
  return Math.sqrt(sum / (samples.length || 1));
}

/** 0..1: how regular the wave is at the pitch of a human voice (68 to 400 Hz).
 * Lower, and the hum of a generator would pass for a voice. */
export function pitchStrength(samples: Float32Array): number {
  // Half the sampling rate is enough for pitch and a quarter of the work.
  const n = samples.length >> 1;
  const x = new Float32Array(n);
  let mean = 0;
  for (let i = 0; i < n; i += 1) mean += x[i] = samples[2 * i] + samples[2 * i + 1];
  mean /= n;
  for (let i = 0; i < n; i += 1) x[i] -= mean;
  let best = 0;
  for (let lag = 20; lag <= 118; lag += 1) {
    let both = 0;
    let first = 1e-9;
    let second = 1e-9;
    for (let i = 0; i + lag < n; i += 1) {
      both += x[i] * x[i + lag];
      first += x[i] * x[i];
      second += x[i + lag] * x[i + lag];
    }
    best = Math.max(best, both / Math.sqrt(first * second));
  }
  return best;
}

/**
 * Energy at 450 to 3000 Hz against 125 to 350 Hz, in dB. With the mouth closed ("mm")
 * almost everything is in the lower part, whatever the voice.
 */
export function openness(power: Float32Array): number {
  let low = 1e-9;
  let mid = 1e-9;
  for (let i = 4; i < power.length; i += 1) {
    const hz = i * (SAMPLE_RATE / FRAME_SIZE);
    if (hz <= 350) low += power[i];
    else if (hz >= 450 && hz <= 3000) mid += power[i];
  }
  return 10 * Math.log10(mid / low);
}

const EDGES = Array.from({ length: BANDS + 1 }, (_, i) =>
  Math.round((LOW_HZ * (HIGH_HZ / LOW_HZ) ** (i / BANDS)) / (SAMPLE_RATE / FRAME_SIZE))
);

function bandLevels(power: Float32Array): Float32Array {
  const out = new Float32Array(BANDS);
  for (let b = 0; b < BANDS; b += 1) {
    const from = EDGES[b];
    const to = Math.max(from + 1, EDGES[b + 1]);
    let sum = 0;
    for (let i = from; i < to; i += 1) sum += power[i];
    out[b] = Math.max(FLOOR_DB, 10 * Math.log10(sum / (to - from) + 1e-12));
  }
  return out;
}

/** -1..1: how closely the microphone follows InfoTrust's voice `lag` frames later. */
function alike(talk: Frame[], lag: number): number {
  const n = talk.length - lag;
  if (n < ECHO_KNOWN) return 0;
  let both = 0;
  let first = 1e-6;
  let second = 1e-6;
  for (let band = 0; band < BANDS; band += 1) {
    let micMean = 0;
    let ownMean = 0;
    for (let i = lag; i < talk.length; i += 1) {
      micMean += talk[i].mic[band] / n;
      ownMean += talk[i - lag].own[band] / n;
    }
    for (let i = lag; i < talk.length; i += 1) {
      const x = talk[i].mic[band] - micMean;
      const y = talk[i - lag].own[band] - ownMean;
      both += x * y;
      first += x * x;
      second += y * y;
    }
  }
  return both / Math.sqrt(first * second);
}

const HANN = Float32Array.from({ length: FRAME_SIZE }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / FRAME_SIZE));
const COS = Float32Array.from({ length: FRAME_SIZE / 2 }, (_, i) => Math.cos((2 * Math.PI * i) / FRAME_SIZE));
const SIN = Float32Array.from({ length: FRAME_SIZE / 2 }, (_, i) => -Math.sin((2 * Math.PI * i) / FRAME_SIZE));

/** Power of each frequency in one frame (radix-2 FFT). */
export function powerSpectrum(samples: Float32Array): Float32Array {
  const n = FRAME_SIZE;
  const re = new Float32Array(n);
  const im = new Float32Array(n);
  for (let i = 0, j = 0; i < n; i += 1) {
    re[j] = (samples[i] ?? 0) * HANN[i];
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
  }
  for (let size = 2; size <= n; size *= 2) {
    const half = size / 2;
    const step = n / size;
    for (let from = 0; from < n; from += size) {
      for (let k = 0; k < half; k += 1) {
        const p = from + k;
        const q = p + half;
        const tr = re[q] * COS[k * step] - im[q] * SIN[k * step];
        const ti = re[q] * SIN[k * step] + im[q] * COS[k * step];
        re[q] = re[p] - tr;
        im[q] = im[p] - ti;
        re[p] += tr;
        im[p] += ti;
      }
    }
  }
  const power = new Float32Array(n / 2);
  for (let i = 0; i < n / 2; i += 1) power[i] = (re[i] * re[i] + im[i] * im[i]) / n;
  return power;
}
