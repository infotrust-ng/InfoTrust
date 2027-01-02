/**
 * Microphone capture for ONLINE transcription. Records with MediaRecorder and
 * hands the audio to the backend; nothing is recognised or synthesised on the
 * device. Browser-only (not loaded by Node tests).
 */
import type { LevelSource, Playback, RecorderLike, Recording } from './voiceAssistant';
import { outputBus, primeAudioContext, runningAudioContext } from './audioContext.ts';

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

function disconnect(node: AudioNode | null) {
  try {
    node?.disconnect();
  } catch {
    /* already disconnected */
  }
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
  let meterSource: AudioNode | null = null;
  let level: LevelSource | null = null;
  let cancelled = false;

  const release = () => {
    stream?.getTracks().forEach((t) => t.stop());
    stream = null;
    level = null;
    disconnect(meterSource);
    meterSource = null;
    // The shared AudioContext stays open for the next turn; only this graph is torn down.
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
        // The shared context was unlocked by the gesture that started recording, so
        // creating the meter here does not trip the browser autoplay policy.
        const context = primeAudioContext();
        if (context) {
          // A context created on pointerdown may still be resuming when the
          // microphone stream arrives. Wait for it, otherwise the analyser
          // reports zeros for the first part of the recording.
          if (context.state === 'suspended') {
            await context.resume().catch(() => {});
          }
          const analyser = makeAnalyser(context);
          meterSource = context.createMediaStreamSource(stream);
          meterSource.connect(analyser);
          level = analyser;
        }
      } catch {
        meterSource = null;
        level = null; // Recording still works; the waveform stays flat.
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
  // Route the answer through the already-running shared context for the orb. If the
  // context is not running (e.g. autoplay still locked), play without metering rather
  // than creating a suspended context that would silence the element.
  let level: LevelSource | null = null;
  let source: AudioNode | null = null;
  let analyserNode: AnalyserNode | null = null;
  try {
    const context = runningAudioContext();
    if (context) {
      analyserNode = makeAnalyser(context);
      source = context.createMediaElementSource(el);
      source.connect(analyserNode);
      analyserNode.connect(outputBus(context));
      level = analyserNode;
    }
  } catch {
    source = null;
    analyserNode = null;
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
    disconnect(source);
    disconnect(analyserNode);
    source = null;
    analyserNode = null;
  };
  el.onended = () => {
    cleanup();
    finish();
  };
  el.onerror = () => {
    cleanup();
    fail(new Error('playback failed'));
  };
  let paused = false;
  const start = () =>
    el.play().catch((e) => {
      // A noise paused it before it had begun. That is no failure: resume() starts it again.
      if (paused && e?.name === 'AbortError') return;
      cleanup();
      fail(e);
    });
  void start();
  return {
    done,
    get level() {
      return level;
    },
    pause() {
      paused = true;
      el.pause();
    },
    resume() {
      void start();
    },
    stop() {
      el.pause();
      cleanup();
      finish();
    },
  };
}
