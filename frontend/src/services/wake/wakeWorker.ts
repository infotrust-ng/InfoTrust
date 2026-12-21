/// <reference lib="webworker" />
import { env } from 'onnxruntime-web/wasm';
import wasmUrl from 'onnxruntime-web/ort-wasm-simd-threaded.wasm?url';
import { loadWakeModel, type WakeModelUrls } from './wakeModel';

// One thread: several need cross-origin isolation, which the site does not use.
env.wasm.numThreads = 1;
// Warnings only: onnxruntime otherwise logs harmless notices, such as an unknown CPU vendor.
env.logLevel = 'error';
env.wasm.wasmPaths = { wasm: new URL(wasmUrl, self.location.href).href };
let predict: Awaited<ReturnType<typeof loadWakeModel>> | undefined;

self.onmessage = async ({ data }: MessageEvent<WakeModelUrls | Float32Array>) => {
  try {
    if (data instanceof Float32Array) {
      if (!predict) throw new Error('not loaded');
      self.postMessage(await predict(data));
    } else {
      predict = await loadWakeModel(data);
      self.postMessage('ready');
    }
  } catch {
    self.postMessage('failed');
  }
};
