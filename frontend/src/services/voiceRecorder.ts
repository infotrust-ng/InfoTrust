/**
 * Microphone capture for ONLINE transcription. Records with MediaRecorder and
 * hands the audio to the backend; nothing is recognised or synthesised on the
 * device. Browser-only (not loaded by Node tests).
 */
import type { Playback, RecorderLike, Recording } from './voiceAssistant';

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

  const release = () => {
    stream?.getTracks().forEach((t) => t.stop());
    stream = null;
  };

  return {
    async start() {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      const mimeType = PREFERRED_TYPES.find((t) => MediaRecorder.isTypeSupported(t));
      recorder = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: 32000 } : undefined);
      chunks = [];
      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size) chunks.push(e.data);
      };
      recorder.start();
      startedAt = performance.now();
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
  let finish: () => void = () => {};
  let fail: (e: unknown) => void = () => {};
  const done = new Promise<void>((resolve, reject) => {
    finish = resolve;
    fail = reject;
  });
  const cleanup = () => URL.revokeObjectURL(url);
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
    stop() {
      el.pause();
      cleanup();
      finish();
    },
  };
}
