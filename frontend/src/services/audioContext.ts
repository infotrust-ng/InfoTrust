/**
 * One shared AudioContext, created and resumed on a real user gesture.
 *
 * Why this exists: browsers only allow audio to start while the page has user
 * activation. The previous code created a fresh `AudioContext` after `await`s
 * (after the microphone permission prompt, or after a multi-second retrieval
 * request) and Chrome logged "The AudioContext was not allowed to start".
 * Creating it once on the first pointer/key event makes every later waveform and
 * answer playback work without a warning.
 *
 * Nothing here records, recognises or synthesises anything: it is the audio
 * clock for metering and playback only.
 */

type AudioContextCtor = new () => AudioContext;

function contextCtor(): AudioContextCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as {
    AudioContext?: AudioContextCtor;
    webkitAudioContext?: AudioContextCtor;
  };
  return w.AudioContext ?? w.webkitAudioContext ?? null;
}

let shared: AudioContext | null = null;
let unlockInstalled = false;

/** True when this browser can run Web Audio (the orb and waveform still work without it). */
export function audioSupported(): boolean {
  return contextCtor() !== null;
}

/**
 * Return the shared context, creating it if needed. Call from a user gesture
 * (click/keydown) for the first call; later calls may happen after an await.
 */
export function primeAudioContext(): AudioContext | null {
  const Ctor = contextCtor();
  if (!Ctor) return null;
  try {
    if (!shared || shared.state === 'closed') {
      shared = new Ctor();
    }
    if (shared.state === 'suspended') {
      void shared.resume().catch(() => {
        /* still suspended; a later gesture will resume it */
      });
    }
    return shared;
  } catch {
    shared = null;
    return null;
  }
}

/** The shared context only when it is already running; safe to use for playback routing. */
export function runningAudioContext(): AudioContext | null {
  if (!shared || shared.state !== 'running') return null;
  return shared;
}

let bus: GainNode | null = null;

/**
 * Everything InfoTrust plays goes through here on its way to the loudspeaker, so that an
 * open microphone can tell InfoTrust's own voice from a person's.
 */
export function outputBus(context: AudioContext): GainNode {
  if (bus?.context !== context) {
    bus = context.createGain();
    bus.connect(context.destination);
  }
  return bus!;
}

/**
 * Install the global unlock listeners once. Called from `main.tsx`, before the
 * first render, so the very first tap on the page unlocks audio for the session.
 * Returns a cleanup function (used by tests).
 */
export function installAudioUnlock(): () => void {
  if (typeof window === 'undefined' || unlockInstalled) return () => {};
  unlockInstalled = true;
  const unlock = () => {
    primeAudioContext();
  };
  const opts: AddEventListenerOptions = { passive: true };
  window.addEventListener('pointerdown', unlock, opts);
  window.addEventListener('keydown', unlock, opts);
  window.addEventListener('touchstart', unlock, opts);
  const onVisible = () => {
    if (document.visibilityState === 'visible') unlock();
  };
  document.addEventListener('visibilitychange', onVisible);
  return () => {
    window.removeEventListener('pointerdown', unlock);
    window.removeEventListener('keydown', unlock);
    window.removeEventListener('touchstart', unlock);
    document.removeEventListener('visibilitychange', onVisible);
    unlockInstalled = false;
  };
}

/** Test seam: forget the shared context. */
export function resetAudioContextForTests(): void {
  shared = null;
  bus = null;
  unlockInstalled = false;
}
