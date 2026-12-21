import { InferenceSession, Tensor } from 'onnxruntime-web/wasm';

export interface WakeModelUrls {
  mel: string;
  embedding: string;
  classifier: string;
}

async function infer(session: InferenceSession, data: Float32Array, dims: number[]) {
  const input = new Tensor('float32', data, dims);
  const result = await session.run({ [session.inputNames[0]]: input });
  return result[session.outputNames[0]].data as Float32Array;
}

/**
 * openWakeWord's streaming pipeline: 16 kHz audio → mel spectrogram → speech
 * embeddings → the InfoTrust classifier. Feed 1280 samples (80 ms) at a time, scaled
 * like 16-bit audio; once enough audio has been heard, each frame returns a score
 * from 0 to 1.
 */
export async function loadWakeModel(urls: WakeModelUrls) {
  const load = (url: string) => InferenceSession.create(url, { executionProviders: ['wasm'] });
  const [mel, embedding, classifier] = await Promise.all([load(urls.mel), load(urls.embedding), load(urls.classifier)]);

  // The mel step needs 480 samples of earlier audio for each new 1280.
  const pcm = new Float32Array(480 + 1280);
  const mels = new Float32Array(76 * 32);
  const embeddings = new Float32Array(16 * 96);
  let melRows = 0;
  let embeddingRows = 0;

  return async (frame: Float32Array): Promise<number | null> => {
    pcm.copyWithin(0, 1280);
    pcm.set(frame, 480);
    const bins = await infer(mel, pcm, [1, pcm.length]);
    if (bins.length !== 8 * 32) throw new Error('Unexpected mel output');
    mels.copyWithin(0, bins.length);
    for (let i = 0; i < bins.length; i++) mels[mels.length - bins.length + i] = bins[i] / 10 + 2;
    melRows += 8;
    if (melRows < 76) return null;

    const vector = await infer(embedding, mels, [1, 76, 32, 1]);
    if (vector.length !== 96) throw new Error('Unexpected embedding output');
    embeddings.copyWithin(0, 96);
    embeddings.set(vector, embeddings.length - 96);
    if (++embeddingRows < 16) return null;

    const scores = await infer(classifier, embeddings, [1, 16, 96]);
    if (scores.length !== 1 || !Number.isFinite(scores[0])) throw new Error('Invalid wake score');
    return scores[0];
  };
}
