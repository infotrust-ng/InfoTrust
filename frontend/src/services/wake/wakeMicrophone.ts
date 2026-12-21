import melUrl from './models/melspectrogram.onnx?url';
import embeddingUrl from './models/embedding_model.onnx?url';
import classifierUrl from './models/infotrust.onnx?url';
import workletUrl from './wakePcm.worklet.js?url&no-inline';

export type WakeFailure = 'denied' | 'unsupported' | 'failed';

export interface WakeListenerEvents {
  onReady: () => void;
  onScore: (score: number) => void;
  onFailure: (reason: WakeFailure) => void;
}

/**
 * Opens the microphone and scores it on this device, until `signal` is aborted.
 * No audio leaves the device: frames go only to a local worker running the model.
 */
export function listenForWake(signal: AbortSignal, events: WakeListenerEvents) {
  let worker: Worker | undefined;
  let context: AudioContext | undefined;
  let stream: MediaStream | undefined;
  let node: AudioWorkletNode | undefined;
  let busy = false;
  const queue: Float32Array[] = [];
  let failed = false;
  const fail = (reason: WakeFailure = 'failed') => {
    if (signal.aborted || failed) return;
    failed = true;
    events.onFailure(reason);
  };
  // Loading can be slow on a phone. Once streaming, a stalled worker or a suspended
  // audio context must not leave the switch saying it is listening.
  let deadline = performance.now() + 30000;
  const watchdog = setInterval(() => {
    if (performance.now() >= deadline) fail();
  }, 1000);

  signal.addEventListener(
    'abort',
    () => {
      clearInterval(watchdog);
      worker?.terminate();
      stream?.getTracks().forEach((track) => track.stop());
      node?.port.close();
      node?.disconnect();
      if (context) void context.close().catch(() => {});
      queue.length = 0;
    },
    { once: true }
  );

  async function capture() {
    const audio = context!;
    await audio.audioWorklet.addModule(workletUrl);
    if (signal.aborted) return;
    let mic: MediaStream;
    try {
      mic = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
    } catch (error) {
      const name = (error as { name?: string } | null)?.name;
      fail(name === 'NotAllowedError' || name === 'SecurityError' ? 'denied' : 'failed');
      return;
    }
    if (signal.aborted) {
      mic.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = mic;
    for (const track of mic.getAudioTracks()) track.onended = () => fail();
    node = new AudioWorkletNode(audio, 'infotrust-wake-pcm', { channelCount: 1, channelCountMode: 'explicit' });
    node.onprocessorerror = () => fail();
    node.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
      if (signal.aborted) return;
      if (!busy) {
        busy = true;
        worker!.postMessage(data, [data.buffer]);
      } else if (queue.length < 4) queue.push(data);
      else fail(); // This device cannot keep up.
    };
    // Firefox cannot connect a microphone to a 16 kHz context.
    try {
      audio.createMediaStreamSource(mic).connect(node);
    } catch {
      fail('unsupported');
      return;
    }
    node.connect(audio.destination); // The worklet outputs silence.
    await audio.resume();
    deadline = performance.now() + 5000;
    events.onReady();
  }

  try {
    if (typeof AudioWorkletNode === 'undefined' || !navigator.mediaDevices?.getUserMedia || typeof Worker === 'undefined') {
      fail('unsupported');
      return;
    }
    context = new AudioContext({ sampleRate: 16000 });
    if (context.sampleRate !== 16000) {
      fail('unsupported');
      return;
    }
    worker = new Worker(new URL('./wakeWorker.ts', import.meta.url), { type: 'module' });
    worker.onerror = () => fail();
    worker.onmessageerror = () => fail();
    worker.onmessage = ({ data }: MessageEvent<'ready' | 'failed' | number | null>) => {
      if (signal.aborted) return;
      if (data === 'failed') return fail();
      if (data === 'ready') {
        void capture().catch(() => fail());
        return;
      }
      deadline = performance.now() + 5000;
      if (data !== null) events.onScore(data);
      if (signal.aborted) return;
      const next = queue.shift();
      busy = !!next;
      if (next) worker!.postMessage(next, [next.buffer]);
    };
    const base = location.href;
    worker.postMessage({
      mel: new URL(melUrl, base).href,
      embedding: new URL(embeddingUrl, base).href,
      classifier: new URL(classifierUrl, base).href,
    });
  } catch {
    fail();
  }
}
