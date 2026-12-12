/**
 * Microphone capture for ONLINE transcription. Records with MediaRecorder and
 * hands the audio to the backend; nothing is recognised or synthesised on the
 * device. Browser-only (not loaded by Node tests).
 */
import type { LevelSource, Playback, RecorderLike, Recording } from './voiceAssistant';

/**
 * Waveform metering only: an AnalyserNode reads amplitude so the visualizer
 * can follow real audio. It performs no speech recognition or synthesis.
 */
function makeAnalyser(context: AudioContext): AnalyserNode {
  const analyser = context.createAnalyser();
  analyser.fftSize = 1024;
  analyser.smoothingTimeConstant = 0.5;
  analyser.minDecibels = -90;
  analyser.maxDecibels = -15;
  return analyser;
}

function closeContext(context: AudioContext | null) {
  if (context && context.state !== 'closed') void context.close().catch(() => {});
}

const PREFERRED_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg', 'audio/mp4'];

export function voiceCaptureSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof (window as unknown as { MediaRecorder?: unknown }).MediaRecorder !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia
  );
}

export function createMicRecorder(): RecorderLike | null {
  if (!voiceCaptureSupported()) return null;
  let stream: MediaStream | null = null;
  let recorder: MediaRecorder | null = null;
  let chunks: Blob[] = [];
  let startedAt = 0;
  let meter: AudioContext | null = null;
  let level: LevelSource | null = null;
  let cancelled = false;

  const release = () => {
    stream?.getTracks().forEach((t) => t.stop());
    stream = null;
    level = null;
    closeContext(meter);
    meter = null;
  };

  return {
    get level() {
      return level;
    },
    async start() {
      const granted = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      if (cancelled) {
        // Cancelled while the permission prompt was open: release the microphone at once.
        granted.getTracks().forEach((t) => t.stop());
        throw new Error('cancelled');
      }
      stream = granted;
      try {
        const mimeType = PREFERRED_TYPES.find((t) => MediaRecorder.isTypeSupported(t));
        recorder = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: 32000 } : undefined);
        chunks = [];
        recorder.ondataavailable = (e) => {
          if (e.data && e.data.size) chunks.push(e.data);
        };
        recorder.start();
      } catch (error) {
        // Permission was granted but recording could not start: never leave the microphone on.
        recorder = null;
        release();
        throw error;
      }
      startedAt = performance.now();
      try {
        // Same stream as the recording: no second permission prompt, released with it.
        meter = new AudioContext();
        const analyser = makeAnalyser(meter);
        meter.createMediaStreamSource(stream).connect(analyser);
        if (meter.state === 'suspended') void meter.resume().catch(() => {});
        level = analyser;
      } catch {
        closeContext(meter);
        meter = null; // Recording still works; the waveform stays flat.
      }
    },
    stop(): Promise<Recording> {
      return new Promise((resolve, reject) => {
        const rec = recorder;
        if (!rec) {
          reject(new Error('not recording'));
          return;
        }
        rec.onstop = () => {
          const mimeType = (rec.mimeType || chunks[0]?.type || 'audio/webm').toLowerCase();
          const audio = new Blob(chunks, { type: mimeType });
          release();
          recorder = null;
          resolve({ audio, mimeType, durationMs: performance.now() - startedAt });
        };
        rec.onerror = () => {
          release();
          reject(new Error('recording failed'));
        };
        rec.stop();
      });
    },
    cancel() {
      cancelled = true;
      try {
        if (recorder && recorder.state !== 'inactive') {
          recorder.onstop = null;
          recorder.stop();
        }
      } catch {
        /* already stopped */
      }
      recorder = null;
      release();
    },
  };
}

/** Plays server-generated audio (the validated answer) with an HTMLAudioElement. */
export function playAudio(audio: Blob): Playback {
  const url = URL.createObjectURL(audio);
  const el = new Audio(url);
  // Route the answer through an analyser only when the context is already running:
  // a suspended context would silence the element, so then we play it without metering.
  let meter: AudioContext | null = null;
  let level: LevelSource | null = null;
  let context: AudioContext | null = null;
  try {
    context = new AudioContext();
    if (context.state === 'running') {
      const analyser = makeAnalyser(context);
      context.createMediaElementSource(el).connect(analyser);
      analyser.connect(context.destination);
      meter = context;
      level = analyser;
    } else closeContext(context);
  } catch {
    closeContext(context);
    meter = null;
    level = null;
  }
  let finish: () => void = () => {};
  let fail: (e: unknown) => void = () => {};
  const done = new Promise<void>((resolve, reject) => {
    finish = resolve;
    fail = reject;
  });
  const cleanup = () => {
    URL.revokeObjectURL(url);
    level = null;
    closeContext(meter);
    meter = null;
  };
  el.onended = () => {
    cleanup();
    finish();
  };
  el.onerror = () => {
    cleanup();
    fail(new Error('playback failed'));
  };
  el.play().catch((e) => {
    cleanup();
    fail(e);
  });
  return {
    done,
    get level() {
      return level;
    },
    stop() {
      el.pause();
      cleanup();
      finish();
    },
  };
}
