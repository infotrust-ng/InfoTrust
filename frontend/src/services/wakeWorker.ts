import { env } from 'onnxruntime-web/wasm';
import wasmUrl from 'onnxruntime-web/ort-wasm-simd-threaded.wasm?url';
import { loadWakeModel } from './wakeModel';

env.wasm.numThreads = 1;
env.wasm.wasmPaths = { wasm: new URL(wasmUrl, self.location.href).href };
let predict: Awaited<ReturnType<typeof loadWakeModel>>;

self.onmessage = async ({ data }: MessageEvent<string | Float32Array>) => {
  try {
    if (typeof data === 'string') {
      predict = await loadWakeModel(data);
      self.postMessage('ready');
    } else {
      self.postMessage(await predict(data));
    }
  } catch {
    self.postMessage('failed');
  }
};
