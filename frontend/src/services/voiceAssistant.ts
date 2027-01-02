/**
 * Shared voice types and helpers — ONLINE ONLY.
 *
 * Used by the voice-first orb (`voiceSession.ts`), the homepage claim-bar
 * microphone and the read-aloud controls. Speech is transcribed and spoken by
 * InfoTrust's online speech service through the backend; there is deliberately
 * no on-device model, no browser speech recognition and no browser speech
 * synthesis. If the service is missing, fails or the device is offline, callers
 * show VOICE_UNAVAILABLE_MESSAGE and the user can type instead.
 */

import type { QALanguage } from '../types/api';

export const VOICE_UNAVAILABLE_MESSAGE = 'Voice is unavailable — online service required.';

/** Said when the device is offline. Typing and the saved questions still work. */
export const VOICE_NEEDS_INTERNET =
  'Hearing a new question needs the internet. Offline, you can type your question or open “My past questions”.';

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

export interface SpeechBinding {
  text: string;
  /** Language of the validated answer, as the QA response reports it. */
  language: QALanguage;
  speech_token: string;
}

export interface VoiceAnswer {
  outcome: string;
  display?: Array<{ role: string; text: string | { text: string } }>;
  speech?: SpeechBinding | null;
  /** Publisher/URL citations from the grounded QA response, shown (not read) in voice mode. */
  sources?: Array<{ publisher?: string; url?: string }>;
  understood_as?: string;
  original_language?: string;
  /** The answer and its notices in the person's language. The only version there is when its voice is switched off. */
  local?: { answer?: string | null; caveats?: string[] } | null;
  clarifications?: Array<{ kind?: string }>;
  /** Not answered yet: this prepared question is, once the person has said yes. */
  did_you_mean?: { question: string; language: QALanguage } | null;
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
  /** Silent at once, and able to go on from the same place. */
  pause(): void;
  resume(): void;
  stop(): void;
  /** Level of the generated answer audio while it plays, when supported. */
  readonly level?: LevelSource | null;
}

/** Errors that mean the online speech service cannot be used right now. */
export function isVoiceServiceFailure(err: unknown): boolean {
  const e = err as { code?: string; statusCode?: number } | null;
  if (!e) return true;
  if (typeof e.code === 'string' && e.code.startsWith('VOICE_')) return true;
  if (e.code === 'NETWORK_ERROR' || e.statusCode === 0) return true;
  return typeof e.statusCode !== 'number' || e.statusCode >= 500;
}
