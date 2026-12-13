/**
 * infoTrust voice assistant engine — ONLINE ONLY.
 *
 * Flow: microphone recording -> backend transcription (Gemini, server-side
 * credentials) -> the user confirms or edits the transcript -> the existing
 * grounded QA endpoint -> the validated answer is shown -> backend speech of
 * that exact answer text (bound by the answer's `speech_token`) -> playback.
 *
 * There is deliberately NO fallback: no on-device models, no browser speech
 * recognition, no browser speech synthesis. If the online service is missing,
 * fails, times out or the device is offline, the engine enters the
 * `unavailable` state with VOICE_UNAVAILABLE_MESSAGE and the user can type.
 *
 * The engine is UI-free and receives everything it touches as dependencies,
 * so it can be tested without a microphone or network.
 */

export const VOICE_UNAVAILABLE_MESSAGE = 'Voice is unavailable — online service required.';
export const MIC_BLOCKED_MESSAGE = 'Microphone access is blocked. Allow the microphone for this site, then try again.';
export const MIC_FAILED_MESSAGE = 'The microphone could not start recording in this browser. Check the microphone, then try again.';

/** Permission refusals get the "blocked" message; other start failures (no device, unsupported recorder) do not. */
function micStartMessage(error: unknown): string {
  const name = (error as { name?: unknown } | null)?.name;
  return name === 'NotAllowedError' || name === 'SecurityError' ? MIC_BLOCKED_MESSAGE : MIC_FAILED_MESSAGE;
}

/**
 * Read-only amplitude tap for the waveform (a Web Audio AnalyserNode in the
 * browser). It only drives the visualizer: nothing is recognised or
 * synthesised on the device.
 */
export interface LevelSource {
  readonly frequencyBinCount: number;
  readonly context?: { readonly sampleRate: number };
  /** Present on a real AnalyserNode; used for voice-activity detection. */
  readonly fftSize?: number;
  getByteFrequencyData(array: Uint8Array<ArrayBuffer>): void;
  getFloatTimeDomainData?(array: Float32Array<ArrayBuffer>): void;
}

export type VoiceLanguage = 'en' | 'pcm' | 'ha' | 'yo' | 'ig';

export type VoiceSupport = 'supported' | 'experimental' | 'unsupported';

/**
 * Owner decision 2026-12-11: Hausa and Igbo voice failed round-trip checks and
 * stay unsupported until verified; Pidgin and Yoruba are experimental. Typed
 * questions remain available in every language.
 */
export const VOICE_LANGUAGES: Array<{ code: VoiceLanguage; label: string; support: VoiceSupport }> = [
  { code: 'en', label: 'English', support: 'supported' },
  { code: 'pcm', label: 'Nigerian Pidgin', support: 'experimental' },
  { code: 'yo', label: 'Yoruba', support: 'experimental' },
  { code: 'ha', label: 'Hausa', support: 'unsupported' },
  { code: 'ig', label: 'Igbo', support: 'unsupported' },
];

export const voiceLanguageLabel = (l: { label: string; support: VoiceSupport }) =>
  l.support === 'supported' ? l.label : `${l.label} (${l.support === 'experimental' ? 'experimental' : 'not yet supported'})`;

export interface SpeechBinding {
  text: string;
  language: VoiceLanguage;
  speech_token: string;
}

export interface VoiceAnswer {
  outcome: string;
  display?: Array<{ role: string; text: string | { text: string } }>;
  speech?: SpeechBinding | null;
  /** Publisher/URL citations from the grounded QA response, shown (not read) in voice mode. */
  sources?: Array<{ publisher?: string; url?: string }>;
}

export interface Recording {
  audio: Blob;
  mimeType: string;
  durationMs: number;
}

export interface RecorderLike {
  start(): Promise<void>;
  stop(): Promise<Recording>;
  cancel(): void;
  /** Live microphone level while recording, when the browser supports it. */
  readonly level?: LevelSource | null;
}

export interface Playback {
  done: Promise<void>;
  stop(): void;
  /** Level of the generated answer audio while it plays, when supported. */
  readonly level?: LevelSource | null;
}

export type VoiceState =
  | 'checking'
  | 'unavailable'
  | 'idle'
  | 'requesting'
  | 'recording'
  | 'transcribing'
  | 'confirming'
  | 'thinking'
  | 'speaking';

export interface VoiceTurn {
  id: number;
  role: 'user' | 'assistant';
  text: string;
}

export interface VoiceSnapshot {
  state: VoiceState;
  turns: VoiceTurn[];
  /** Transcript awaiting the user's confirmation (editable in the UI). */
  draft: string;
  language: VoiceLanguage;
  message: string | null;
}

export type Cue = 'listen' | 'done' | 'error';

export interface VoiceDeps {
  checkStatus: () => Promise<{ available: boolean }>;
  createRecorder: () => RecorderLike | null;
  transcribe: (rec: Recording, language: VoiceLanguage) => Promise<{ transcript: string }>;
  ask: (text: string, language: VoiceLanguage) => Promise<VoiceAnswer>;
  synthesize: (binding: SpeechBinding) => Promise<Blob>;
  play: (audio: Blob) => Playback;
  isOnline: () => boolean;
  cue?: (cue: Cue) => void;
  /** Recording auto-stops after this long. */
  maxRecordingMs?: number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
}

/** Errors that mean the online speech service cannot be used right now. */
export function isVoiceServiceFailure(err: unknown): boolean {
  const e = err as { code?: string; statusCode?: number } | null;
  if (!e) return true;
  if (typeof e.code === 'string' && e.code.startsWith('VOICE_')) return true;
  if (e.code === 'NETWORK_ERROR' || e.statusCode === 0) return true;
  return typeof e.statusCode !== 'number' || e.statusCode >= 500;
}

const plain = (v: string | { text: string } | undefined): string => (!v ? '' : typeof v === 'string' ? v : v.text || '');

/** The text shown for an answer: the backend's validated speech text, else its display blocks. */
export function answerText(answer: VoiceAnswer): string {
  if (answer.speech?.text) return answer.speech.text;
  return (answer.display || []).map((b) => plain(b.text)).filter(Boolean).join(' ');
}

export class VoiceAssistant {
  private deps: VoiceDeps & Required<Pick<VoiceDeps, 'maxRecordingMs' | 'setTimer' | 'clearTimer' | 'cue'>>;
  private snap: VoiceSnapshot = { state: 'checking', turns: [], draft: '', language: 'en', message: null };
  private listeners = new Set<() => void>();
  private recorder: RecorderLike | null = null;
  private playback: Playback | null = null;
  private timer: unknown = null;
  private seq = 0;
  private turnId = 0;

  constructor(deps: VoiceDeps) {
    this.deps = {
      maxRecordingMs: 30000,
      setTimer: (fn, ms) => setTimeout(fn, ms),
      clearTimer: (id) => clearTimeout(id as ReturnType<typeof setTimeout>),
      cue: () => {},
      ...deps,
    };
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = () => this.snap;
  private set(patch: Partial<VoiceSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    this.listeners.forEach((fn) => fn());
  }
  private addTurn(role: VoiceTurn['role'], text: string) {
    this.set({ turns: [...this.snap.turns, { id: ++this.turnId, role, text }].slice(-30) });
  }

  private unavailable() {
    this.seq++;
    this.clearTimer();
    this.recorder?.cancel();
    this.recorder = null;
    this.playback?.stop();
    this.playback = null;
    this.deps.cue('error');
    this.set({ state: 'unavailable', message: VOICE_UNAVAILABLE_MESSAGE, draft: '' });
  }

  get ready(): boolean {
    return this.snap.state !== 'checking' && this.snap.state !== 'unavailable';
  }

  /** Checks that the online voice service is reachable and configured. */
  async init(): Promise<void> {
    this.set({ state: 'checking', message: null });
    if (!this.deps.isOnline() || !this.deps.createRecorder()) {
      this.unavailable();
      return;
    }
    try {
      const status = await this.deps.checkStatus();
      if (!status.available) {
        this.unavailable();
        return;
      }
    } catch {
      this.unavailable();
      return;
    }
    this.set({ state: 'idle', message: null });
  }

  setLanguage(language: VoiceLanguage) {
    // Unsupported voice languages are never sent for transcription.
    if (VOICE_LANGUAGES.find((l) => l.code === language)?.support !== 'supported' &&
        VOICE_LANGUAGES.find((l) => l.code === language)?.support !== 'experimental') return;
    this.set({ language });
  }

  /** Push-to-talk: start recording one question. */
  async startRecording() {
    if (!this.ready || this.snap.state === 'requesting' || this.snap.state === 'recording') return;
    if (!this.deps.isOnline()) return this.unavailable();
    this.stopPlayback();
    const seq = ++this.seq;
    const recorder = this.deps.createRecorder();
    if (!recorder) return this.unavailable();
    // The browser may show its microphone permission prompt now.
    this.set({ state: 'requesting', message: null });
    try {
      await recorder.start();
    } catch (error) {
      recorder.cancel(); // release anything the failed start acquired
      if (seq !== this.seq) return;
      this.deps.cue('error');
      this.set({ state: 'idle', message: micStartMessage(error) });
      return;
    }
    if (seq !== this.seq) {
      recorder.cancel();
      return;
    }
    this.recorder = recorder;
    this.deps.cue('listen');
    this.set({ state: 'recording', message: null, draft: '' });
    this.startTimer(this.deps.maxRecordingMs, () => void this.stopRecording());
  }

  /** Stop recording and send the audio for online transcription. */
  async stopRecording() {
    if (this.snap.state !== 'recording' || !this.recorder) return;
    this.clearTimer();
    const recorder = this.recorder;
    this.recorder = null;
    const seq = ++this.seq;
    this.deps.cue('done');
    this.set({ state: 'transcribing' });
    let transcript = '';
    try {
      const rec = await recorder.stop();
      if (seq !== this.seq) return;
      if (!this.deps.isOnline()) return this.unavailable();
      transcript = (await this.deps.transcribe(rec, this.snap.language)).transcript.trim();
    } catch (err) {
      if (seq !== this.seq) return;
      if (isVoiceServiceFailure(err)) return this.unavailable();
      this.set({ state: 'idle', message: "Sorry, that recording couldn't be used. Please try again or type your question." });
      return;
    }
    if (seq !== this.seq) return;
    if (!transcript) {
      this.set({ state: 'idle', message: "I didn't catch any speech. Please try again." });
      return;
    }
    // Never sent automatically: the user must confirm (or edit) the transcript.
    this.set({ state: 'confirming', draft: transcript, message: null });
  }

  /** The user confirmed the (possibly edited) transcript: ask InfoTrust. */
  async confirm(text: string = this.snap.draft) {
    if (this.snap.state !== 'confirming') return;
    const question = text.trim();
    if (question.length < 3) {
      this.set({ message: 'Please say or type a longer question.' });
      return;
    }
    const seq = ++this.seq;
    this.addTurn('user', question);
    this.set({ state: 'thinking', draft: '', message: null });
    let answer: VoiceAnswer;
    try {
      answer = await this.deps.ask(question, this.snap.language);
    } catch {
      if (seq !== this.seq) return;
      this.set({ state: 'idle', message: "Sorry, I couldn't reach infoTrust to check that. Please try again." });
      return;
    }
    if (seq !== this.seq) return;
    const shown = answerText(answer);
    this.addTurn('assistant', shown || "I don't have an answer to that yet.");
    if (!answer.speech) {
      this.set({ state: 'idle', message: 'This answer is shown as text only.' });
      return;
    }
    if (!this.deps.isOnline()) return this.unavailable();
    this.set({ state: 'speaking' });
    try {
      const audio = await this.deps.synthesize(answer.speech);
      if (seq !== this.seq) return;
      this.playback = this.deps.play(audio);
      await this.playback.done;
    } catch {
      if (seq !== this.seq) return;
      return this.unavailable();
    }
    if (seq !== this.seq) return;
    this.playback = null;
    this.set({ state: 'idle' });
  }

  /** Throw away an unconfirmed transcript. */
  discard() {
    if (this.snap.state !== 'confirming') return;
    this.seq++;
    this.set({ state: 'idle', draft: '' });
  }

  /** Stop recording, waiting or playback. */
  stop() {
    if (!this.ready) return;
    this.seq++;
    this.clearTimer();
    this.recorder?.cancel();
    this.recorder = null;
    this.stopPlayback();
    this.set({ state: 'idle', draft: '' });
  }

  /** The audio the waveform should show right now: the microphone while recording, the answer while it plays. */
  levelSource(): LevelSource | null {
    if (this.snap.state === 'recording') return this.recorder?.level ?? null;
    if (this.snap.state === 'speaking') return this.playback?.level ?? null;
    return null;
  }

  /** Re-check the online service after it was unavailable. */
  retry() {
    return this.init();
  }

  dispose() {
    this.seq++;
    this.clearTimer();
    this.recorder?.cancel();
    this.stopPlayback();
    this.listeners.clear();
  }

  private stopPlayback() {
    this.playback?.stop();
    this.playback = null;
  }

  private startTimer(ms: number, fn: () => void) {
    this.clearTimer();
    this.timer = this.deps.setTimer(fn, ms);
  }

  private clearTimer() {
    if (this.timer !== null) this.deps.clearTimer(this.timer);
    this.timer = null;
  }
}
