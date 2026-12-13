/**
 * Voice-first session controller.
 *
 * One continuous conversation instead of press-record/press-stop:
 *   listening → (silence) → thinking (grounded RAG) → speaking → listening …
 *
 * It is deliberately UI-free and receives every side effect as a dependency so
 * Node tests can drive it without a microphone, network or Web Audio.
 *
 * Privacy and safety:
 * - the microphone is open only while the phase is `listening`;
 * - speech is transcribed server-side by ElevenLabs Scribe, never on-device;
 * - the answer comes from the existing grounded QA pipeline, and only its
 *   validated `speech` text (bound by the backend's `speech_token`) is spoken;
 * - there is no browser speech recognition or synthesis fallback. If the
 *   service is missing, the session says so and points the user at typing.
 */
import type { LevelSource, Playback, Recording, RecorderLike, SpeechBinding, VoiceAnswer } from './voiceAssistant';

export type VoicePhase = 'idle' | 'checking' | 'requesting' | 'listening' | 'thinking' | 'speaking' | 'error' | 'unavailable';

export interface VoiceSessionSnapshot {
  phase: VoicePhase;
  /** What the citizen said (final transcript of the current/previous turn). */
  transcript: string;
  /** The validated answer text that was spoken. */
  answer: string;
  sources: Array<{ publisher?: string; url?: string }>;
  /** 0..1 amplitude for the orb, from the microphone or the answer audio. */
  level: number;
  message: string | null;
  muted: boolean;
  wakePhrase: string;
  provider: string | null;
  language: VoiceLanguageCode;
  turns: number;
}

export type VoiceLanguageCode = 'en' | 'pcm' | 'ha' | 'yo' | 'ig';

export interface VoiceSessionStatus {
  available: boolean;
  code?: string | null;
  message?: string | null;
  provider?: string | null;
  wake_phrase?: string;
  agent?: { available: boolean } | null;
  speech_languages?: VoiceLanguageCode[];
}

export interface VoiceSessionDeps {
  checkStatus: () => Promise<VoiceSessionStatus>;
  createRecorder: () => RecorderLike | null;
  transcribe: (rec: Recording, language: VoiceLanguageCode) => Promise<{ transcript: string; language?: string | null }>;
  ask: (text: string, language: VoiceLanguageCode) => Promise<VoiceAnswer>;
  synthesize: (binding: SpeechBinding) => Promise<Blob>;
  play: (audio: Blob) => Playback;
  isOnline: () => boolean;
  cue?: (cue: 'listen' | 'done' | 'error') => void;
  /** Timers, injectable for tests. */
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
  now?: () => number;
  /** The phrase that starts a turn ("Hey InfoTrust"). */
  wakePhrase?: string;
  /** A pause this long after the last word ends the turn. */
  silenceMs?: number;
  /** If nobody speaks within this window, close the microphone. */
  noSpeechMs?: number;
  /** Hard cap on one listening turn. */
  maxTurnMs?: number;
  /** How often the level/VAD loop runs. */
  vadIntervalMs?: number;
  /** Ambient calibration frames before speech detection arms. */
  calibrateFrames?: number;
  /** Below this, treat as silence regardless of ambient noise. */
  minRms?: number;
  /** After an answer, wait this long before listening again (lets audio drain). */
  resumeDelayMs?: number;
}

export const VOICE_UNAVAILABLE = 'Voice is unavailable — online service required.';
export const MIC_BLOCKED = 'Microphone access is blocked. Allow the microphone for this site, then try again.';
export const MIC_FAILED = 'The microphone could not start recording in this browser.';
export const NO_SPEECH = "I didn't hear a question. Tap the orb and try again.";
export const TOO_SHORT = 'That was too short to check. Try a full question.';
export const THINKING = 'Checking approved sources…';

const DEFAULT_WAKE = 'hey infotrust';

/**
 * Turn a backend ``VOICE_*`` code into a message a citizen can act on.
 *
 * Citizens cannot fix provider keys or plans, so these messages say what
 * happened and what to do now (wait, retry or type). Operators diagnose the
 * cause from the API's ``voice.provider.rejected`` log event.
 */
export function voiceFailureMessage(code?: string | null): string {
  switch (code) {
    case 'VOICE_FORBIDDEN':
      return 'The voice service refused this request, so voice is off for now. You can type your question instead.';
    case 'VOICE_NOT_CONFIGURED':
      return 'Voice is not set up on this site yet. You can type your question instead.';
    case 'VOICE_RATE_LIMITED':
      return 'The voice service is busy right now. Wait a moment and try again.';
    case 'VOICE_PROVIDER_TIMEOUT':
      return 'The voice service took too long to respond. Try again.';
    case 'VOICE_AGENT_NOT_CONFIGURED':
      return 'The real-time voice agent is not enabled on this site.';
    default:
      return VOICE_UNAVAILABLE;
  }
}

/** Only transient provider failures keep the session open for a retry. */
export function voiceFailureIsRetryable(code?: string | null): boolean {
  return code === 'VOICE_RATE_LIMITED' || code === 'VOICE_PROVIDER_TIMEOUT' || code === 'VOICE_PROVIDER_ERROR';
}

/** Remove a leading wake phrase. Returns the remaining text and whether it was present. */
export function stripWakePhrase(text: string, phrase: string = DEFAULT_WAKE): { text: string; present: boolean } {
  const normalized = text.replace(/\s+/g, ' ').trim();
  const clean = phrase.replace(/\s+/g, ' ').trim().toLowerCase();
  if (!clean || !normalized.toLowerCase().startsWith(clean)) return { text: normalized, present: false };
  return { text: normalized.slice(clean.length).replace(/^[\s,.:;!?—–-]+/, ''), present: true };
}

/** RMS of the analyser's time-domain data, or a coarse fallback from frequency bins. */
export function readLevel(level: LevelSource | null | undefined): number {
  if (!level) return 0;
  const bins = new Uint8Array(level.frequencyBinCount || 32);
  if (typeof level.getFloatTimeDomainData === 'function') {
    const samples = new Float32Array(level.fftSize || 1024);
    level.getFloatTimeDomainData(samples);
    let sum = 0;
    for (let i = 0; i < samples.length; i += 1) sum += samples[i] * samples[i];
    return Math.min(1, Math.sqrt(sum / samples.length) * 4);
  }
  level.getByteFrequencyData(bins);
  let sum = 0;
  for (let i = 0; i < bins.length; i += 1) sum += bins[i];
  return bins.length ? Math.min(1, sum / bins.length / 255) : 0;
}

const micMessage = (error: unknown): string => {
  const name = (error as { name?: unknown } | null)?.name;
  return name === 'NotAllowedError' || name === 'SecurityError' ? MIC_BLOCKED : MIC_FAILED;
};

const levelText = (answer: VoiceAnswer): string => {
  if (answer.speech?.text) return answer.speech.text;
  return (answer.display || [])
    .map((block) => (typeof block.text === 'string' ? block.text : block.text?.text || ''))
    .filter(Boolean)
    .join(' ');
};

export class VoiceSession {
  private deps: Required<Omit<VoiceSessionDeps, 'cue'>> & Pick<VoiceSessionDeps, 'cue'>;
  private snap: VoiceSessionSnapshot;
  private listeners = new Set<() => void>();
  private seq = 0;
  private recorder: RecorderLike | null = null;
  private playback: Playback | null = null;
  private vadTimer: unknown = null;
  private deadlineTimer: unknown = null;
  private resumeTimer: unknown = null;
  private playingTimer: unknown = null;
  private ambient = 0;
  private ambientFrames = 0;
  private calibrated = false;
  private above = 0;
  private heardSpeech = false;
  private lastSpeechAt = 0;
  private startedAt = 0;
  /** True once checkStatus() confirmed the voice service is usable. */
  private statusChecked = false;

  constructor(deps: VoiceSessionDeps) {
    this.deps = {
      ...deps,
      setTimer: deps.setTimer ?? ((fn, ms) => setTimeout(fn, ms)),
      clearTimer: deps.clearTimer ?? ((id) => clearTimeout(id as ReturnType<typeof setTimeout>)),
      now: deps.now ?? (() => Date.now()),
      silenceMs: deps.silenceMs ?? 1200,
      noSpeechMs: deps.noSpeechMs ?? 9000,
      maxTurnMs: deps.maxTurnMs ?? 30000,
      vadIntervalMs: deps.vadIntervalMs ?? 90,
      calibrateFrames: deps.calibrateFrames ?? 6,
      minRms: deps.minRms ?? 0.02,
      resumeDelayMs: deps.resumeDelayMs ?? 350,
      wakePhrase: deps.wakePhrase || DEFAULT_WAKE,
    };
    this.snap = {
      phase: 'idle',
      transcript: '',
      answer: '',
      sources: [],
      level: 0,
      message: null,
      muted: false,
      wakePhrase: deps.wakePhrase || DEFAULT_WAKE,
      provider: null,
      language: 'en',
      turns: 0,
    };
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  getSnapshot = () => this.snap;

  private set(patch: Partial<VoiceSessionSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    this.listeners.forEach((fn) => fn());
  }

  setLanguage(language: VoiceLanguageCode) {
    this.set({ language });
  }

  toggleMute(): boolean {
    const muted = !this.snap.muted;
    this.set({ muted });
    if (muted) this.stop();
    return muted;
  }

  /** Check the service and leave the session ready (idle) when voice is configured. */
  async init(): Promise<void> {
    this.statusChecked = false;
    this.set({ phase: 'checking', message: null, level: 0 });
    if (!this.deps.isOnline() || !this.deps.createRecorder()) {
      this.fail(VOICE_UNAVAILABLE);
      return;
    }
    try {
      const status = await this.deps.checkStatus();
      if (!status.available) {
        this.fail(status.message || voiceFailureMessage(status.code) || VOICE_UNAVAILABLE);
        return;
      }
      this.set({
        phase: 'idle',
        provider: status.provider ?? null,
        wakePhrase: status.wake_phrase || this.snap.wakePhrase,
        message: null,
      });
      this.statusChecked = true;
    } catch {
      this.fail(VOICE_UNAVAILABLE);
    }
  }

  /**
   * Start an explicit listening turn.
   *
   * The microphone is acquired **before** any network await. Browsers (Safari in
   * particular) only allow `getUserMedia` while the click's transient activation
   * is alive; awaiting `/voice/status` first consumed it, so the permission
   * prompt never appeared. The capability check now happens after the stream
   * exists; if voice is not configured the stream is released immediately.
   */
  async start(): Promise<void> {
    // A stale "microphone off" flag from an earlier session must never prevent
    // an explicit start: the button that set it is gone.
    if (this.snap.muted) this.set({ muted: false });
    if (this.snap.phase === 'listening' || this.snap.phase === 'requesting') return;
    if (this.snap.phase === 'thinking' || this.snap.phase === 'speaking') return;
    this.stopPlayback();
    const seq = ++this.seq;
    const recorder = this.deps.createRecorder();
    if (!recorder) {
      this.fail(VOICE_UNAVAILABLE);
      return;
    }
    this.set({ phase: 'requesting', message: null, level: 0 });
    try {
      await recorder.start();
    } catch (error) {
      recorder.cancel();
      if (seq !== this.seq) return;
      this.fail(micMessage(error), true);
      return;
    }
    if (seq !== this.seq) {
      recorder.cancel();
      return;
    }
    this.recorder = recorder;
    // Only now check the voice service. This is the first await after the
    // microphone request, so the browser still sees the click gesture.
    // `init()` may mark the session unavailable; its teardown releases the
    // stream we just acquired.
    if (!this.statusChecked) {
      await this.init();
    }
    if (seq !== this.seq) {
      recorder.cancel();
      this.recorder = null;
      return;
    }
    if (this.snap.phase === 'unavailable') {
      recorder.cancel();
      this.recorder = null;
      return;
    }
    this.beginListening();
  }

  /**
   * End the current listening turn now instead of waiting for the silence
   * threshold. The manual control in the orb uses this; it is also the
   * push-to-talk fallback for anyone who prefers an explicit end.
   */
  finish(): void {
    if (this.snap.phase === 'listening') void this.finishTurn(this.heardSpeech);
  }

  async retry(): Promise<void> {
    this.seq += 1;
    this.teardown();
    // start() acquires the mic before checking status, preserving the gesture.
    await this.start();
  }

  /** One listening turn: record until silence, then transcribe/answer/speak. */
  private async listen(): Promise<void> {
    if (this.snap.muted || !this.deps.isOnline()) return;
    this.stopPlayback();
    const seq = ++this.seq;
    const recorder = this.deps.createRecorder();
    if (!recorder) {
      this.fail(VOICE_UNAVAILABLE);
      return;
    }
    this.set({ phase: 'requesting', message: null, level: 0 });
    try {
      await recorder.start();
    } catch (error) {
      recorder.cancel();
      if (seq !== this.seq) return;
      this.fail(micMessage(error), true);
      return;
    }
    if (seq !== this.seq) {
      recorder.cancel();
      return;
    }
    this.recorder = recorder;
    this.beginListening();
  }

  /** Common tail for an already-acquired recorder: cue, calibrate, listen. */
  private beginListening(): void {
    const recorder = this.recorder;
    if (!recorder) return;
    this.deps.cue?.('listen');
    this.ambient = 0;
    this.ambientFrames = 0;
    this.calibrated = false;
    this.above = 0;
    this.heardSpeech = false;
    this.startedAt = this.deps.now();
    this.lastSpeechAt = this.startedAt;
    this.set({ phase: 'listening', transcript: '', message: null });
    this.startVad();
    this.deadlineTimer = this.deps.setTimer(() => {
      if (this.snap.phase === 'listening') void this.finishTurn(this.heardSpeech);
    }, this.deps.noSpeechMs);
  }

  private startVad() {
    const tick = () => {
      if (this.snap.phase !== 'listening' || !this.recorder) return;
      const recorder = this.recorder;
      const level = readLevel(recorder.level);
      const now = this.deps.now();
      this.set({ level });

      if (!this.calibrated) {
        this.ambient += level;
        this.ambientFrames += 1;
        if (this.ambientFrames >= this.deps.calibrateFrames) {
          this.ambient /= this.ambientFrames;
          this.calibrated = true;
        }
        // Keep the loop alive across calibration; only finishTurn stops it.
        this.vadTimer = this.deps.setTimer(tick, this.deps.vadIntervalMs);
        return;
      }
      // Ambient is measured from whatever is already playing when the turn opens,
      // which may be the speaker's first word. Cap its influence so a loud first
      // word cannot raise the threshold above the voice itself, while a noisy room
      // still raises it a little.
      const threshold = Math.max(
        this.deps.minRms,
        Math.min(this.ambient * 1.5, this.deps.minRms * 4)
      );
      if (level > threshold) {
        this.above += 1;
        this.heardSpeech = true;
        this.lastSpeechAt = now;
      } else {
        this.above = 0;
      }
      if (this.deadlineTimer && this.heardSpeech) {
        this.deps.clearTimer(this.deadlineTimer);
        this.deadlineTimer = null;
      }
      if (now - this.startedAt > this.deps.maxTurnMs) {
        void this.finishTurn(true);
        return;
      }
      if (this.heardSpeech && now - this.lastSpeechAt > this.deps.silenceMs) {
        void this.finishTurn(true);
        return;
      }
      // No analyser (or a silent room): end on the hard cap instead of holding the mic.
      if (!recorder.level && now - this.startedAt > this.deps.silenceMs + 4000) {
        void this.finishTurn(true);
        return;
      }
      this.vadTimer = this.deps.setTimer(tick, this.deps.vadIntervalMs);
    };
    this.vadTimer = this.deps.setTimer(tick, this.deps.vadIntervalMs);
  }

  private async finishTurn(hadSpeech: boolean) {
    if (this.snap.phase !== 'listening' || !this.recorder) return;
    this.clearTimers();
    const recorder = this.recorder;
    this.recorder = null;
    const seq = ++this.seq;
    this.deps.cue?.('done');
    this.set({ phase: 'thinking', level: 0, message: 'Transcribing…' });
    let recording: Recording;
    let transcript = '';
    try {
      recording = await recorder.stop();
      if (seq !== this.seq) return;
      if (!this.deps.isOnline()) {
        this.fail(VOICE_UNAVAILABLE);
        return;
      }
      transcript = (await this.deps.transcribe(recording, this.snap.language)).transcript.trim();
    } catch (error) {
      if (seq !== this.seq) return;
      const code = (error as { code?: string } | null)?.code;
      if (typeof code === 'string' && code.startsWith('VOICE_')) {
        this.fail(voiceFailureMessage(code), voiceFailureIsRetryable(code));
        return;
      }
      this.fail("Sorry, that recording couldn't be used. Try again.", true);
      return;
    }
    if (seq !== this.seq) return;
    if (!hadSpeech || !transcript) {
      this.fail(NO_SPEECH, true);
      return;
    }
    const { text, present } = stripWakePhrase(transcript, this.snap.wakePhrase);
    if (present && !text) {
      // Just the wake phrase: acknowledge by listening again, not by asking RAG.
      this.set({ transcript: '', phase: 'listening', message: null });
      this.deps.setTimer(() => void this.listen(), 120);
      return;
    }
    if (text.length < 3) {
      this.fail(TOO_SHORT, true);
      return;
    }
    this.set({ transcript: text, message: THINKING, phase: 'thinking' });
    let answer: VoiceAnswer;
    try {
      answer = await this.deps.ask(text, this.snap.language);
    } catch (error) {
      if (seq !== this.seq) return;
      const code = (error as { code?: string } | null)?.code;
      if (code === 'QA_NOT_CONFIGURED') {
        this.fail('Grounded answers are not configured on this deployment yet. You can still search approved sources.');
      } else {
        this.fail("Sorry, I couldn't check the records just now. Please try again.", true);
      }
      return;
    }
    if (seq !== this.seq) return;
    const spoken = levelText(answer);
    this.set({
      answer: spoken || "I don't have an answer to that yet.",
      sources: (answer.sources || []).map((s) => ({ publisher: s.publisher, url: s.url })),
      transcript: text,
      turns: this.snap.turns + 1,
    });
    if (!answer.speech) {
      this.set({ phase: 'idle', message: 'That answer is shown as text only.' });
      return;
    }
    await this.speak(answer.speech, seq);
  }

  private async speak(binding: SpeechBinding, seq: number) {
    if (seq !== this.seq) return;
    this.set({ phase: 'speaking', message: 'Speaking…', level: 0 });
    try {
      const audio = await this.deps.synthesize(binding);
      if (seq !== this.seq) return;
      const playback = this.deps.play(audio);
      this.playback = playback;
      this.playingTimer = this.deps.setTimer(() => {
        this.set({ level: readLevel(playback.level) });
      }, 90);
      await playback.done;
    } catch (error) {
      if (seq !== this.seq) return;
      const code = (error as { code?: string } | null)?.code;
      const isVoiceCode = typeof code === 'string' && code.startsWith('VOICE_');
      this.fail(
        isVoiceCode ? voiceFailureMessage(code) : 'The answer could not be played. Try again.',
        isVoiceCode ? voiceFailureIsRetryable(code) : true
      );
      return;
    }
    if (seq !== this.seq) return;
    this.teardownPlayback();
    if (this.snap.muted) {
      this.set({ phase: 'idle', level: 0, message: null });
      return;
    }
    this.set({ phase: 'idle', level: 0, message: null });
    this.resumeTimer = this.deps.setTimer(() => void this.listen(), this.deps.resumeDelayMs);
  }

  /** Stop everything and close the microphone. */
  stop() {
    this.seq += 1;
    this.teardown();
    this.set({ phase: 'idle', level: 0, message: null });
  }

  dispose() {
    this.seq += 1;
    this.teardown();
    this.listeners.clear();
  }

  private fail(message: string, keepSession = false) {
    this.seq += 1;
    this.teardown();
    this.deps.cue?.('error');
    this.set({ phase: keepSession ? 'error' : 'unavailable', message, level: 0 });
  }

  private clearTimers() {
    for (const id of [this.vadTimer, this.deadlineTimer, this.resumeTimer, this.playingTimer]) {
      if (id !== null && id !== undefined) this.deps.clearTimer(id);
    }
    this.vadTimer = null;
    this.deadlineTimer = null;
    this.resumeTimer = null;
    this.playingTimer = null;
  }

  private stopPlayback() {
    this.playback?.stop();
    this.playback = null;
    this.teardownPlayback();
  }

  private teardownPlayback() {
    if (this.playingTimer !== null && this.playingTimer !== undefined) {
      this.deps.clearTimer(this.playingTimer);
      this.playingTimer = null;
    }
    this.playback = null;
  }

  private teardown() {
    this.clearTimers();
    this.recorder?.cancel();
    this.recorder = null;
    this.stopPlayback();
  }
}
