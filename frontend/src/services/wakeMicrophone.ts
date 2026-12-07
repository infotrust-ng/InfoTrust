/** The engine aborts this session on every exit from wake listening. */
export function listenForWake(signal: AbortSignal, onScore: (score: number) => void, onFailure: () => void) {
  const base = new URL(import.meta.env.BASE_URL, location.origin).href;
  let worker: Worker | undefined;
  let context: AudioContext | undefined;
  let stream: MediaStream | undefined;
  let node: AudioWorkletNode | undefined;
  let busy = false;
  const queue: Float32Array[] = [];
  const fail = () => { if (!signal.aborted) onFailure(); };
  // Initial loading can be slow. Once streaming, a suspended context or stalled
  // worker must give the transcript matcher control again.
  let deadline = performance.now() + 30000;
  const watchdog = setInterval(() => { if (performance.now() >= deadline) fail(); }, 1000);

  signal.addEventListener('abort', () => {
    clearInterval(watchdog);
    worker?.terminate();
    stream?.getTracks().forEach(track => track.stop());
    node?.port.close();
    node?.disconnect();
    if (context) void context.close().catch(() => {});
    queue.length = 0;
  }, { once: true });

  async function capture() {
    if (signal.aborted) return;
    const audio = context!;
    await audio.audioWorklet.addModule(base + 'wake-pcm.js');
    if (signal.aborted) return;
    const mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } });
    if (signal.aborted) { mic.getTracks().forEach(track => track.stop()); return; }
    stream = mic;
    for (const track of mic.getAudioTracks()) track.onended = fail;
    node = new AudioWorkletNode(audio, 'infotrust-wake-pcm', { channelCount: 1, channelCountMode: 'explicit' });
    node.onprocessorerror = fail;
    node.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
      if (signal.aborted) return;
      if (!busy) {
        busy = true;
        worker!.postMessage(data, [data.buffer]);
      } else if (queue.length < 4) queue.push(data);
      else fail(); // A device that cannot keep up uses the transcript fallback.
    };
    audio.createMediaStreamSource(mic).connect(node);
    node.connect(audio.destination); // Worklet outputs silence.
  }

  try {
    context = new AudioContext({ sampleRate: 16000 });
    if (context.sampleRate !== 16000) throw new Error('16 kHz capture unavailable');
    void context.resume().catch(fail);
    worker = new Worker(new URL('./wakeWorker.ts', import.meta.url), { type: 'module' });
    worker.onerror = fail;
    worker.onmessageerror = fail;
    worker.onmessage = ({ data }: MessageEvent<'ready' | 'failed' | number | null>) => {
      if (signal.aborted) return;
      if (data === 'failed') return fail();
      if (data === 'ready') { void capture().catch(fail); return; }
      deadline = performance.now() + 3000;
      if (data !== null) onScore(data);
      if (signal.aborted) return;
      const next = queue.shift();
      busy = !!next;
      if (next) worker!.postMessage(next, [next.buffer]);
    };
    worker.postMessage(base);
  } catch { fail(); }
}
