/**
 * Recordings as Opus in an Ogg file: about a tenth of the size of WAV, which matters on mobile
 * data. The browser's own encoder does the work (WebCodecs), faster than real time; the file
 * around it is written here. Null where the browser cannot do it: the recording goes out as WAV.
 */
import { FRAME_SIZE, SAMPLE_RATE } from './speechDetector.ts';

/** What the microphone was recorded with before (MediaRecorder): 32 kbit/s. Speech needs less. */
const BITRATE = 24_000;
/** Opus always counts time in 48 kHz samples; one packet is 20 ms. */
const CLOCK = 48_000;
const PACKET = 960;
/** An encoder that has not finished by now never will. */
const PATIENCE_MS = 1500;
/** Packets in one page of the file: 1 s. */
const PER_PAGE = 50;

export async function encodeOpus(frames: Float32Array[]): Promise<Blob | null> {
  if (typeof AudioEncoder === 'undefined' || typeof AudioData === 'undefined' || !frames.length) return null;
  const config: AudioEncoderConfig = {
    codec: 'opus', sampleRate: SAMPLE_RATE, numberOfChannels: 1, bitrate: BITRATE,
    opus: { application: 'voip', frameDuration: 20_000 },
  } as AudioEncoderConfig;
  let encoder: AudioEncoder | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    if (!(await AudioEncoder.isConfigSupported(config)).supported) return null;
    const packets: Uint8Array[] = [];
    let head: Uint8Array | null = null;
    const failed = new Promise<never>((_, fail) => {
      timer = setTimeout(() => fail(new Error('slow')), PATIENCE_MS);
      encoder = new AudioEncoder({
        output: (chunk, meta) => {
          const packet = new Uint8Array(chunk.byteLength);
          chunk.copyTo(packet);
          packets.push(packet);
          head ??= opusHead(meta?.decoderConfig?.description);
        },
        error: fail,
      });
    });
    failed.catch(() => {});
    encoder!.configure(config);
    // Enough silence after the last word for the encoder to let go of all of it.
    const samples = new Float32Array(frames.length * FRAME_SIZE + SAMPLE_RATE / 25);
    frames.forEach((frame, i) => samples.set(frame, i * FRAME_SIZE));
    const data = new AudioData({
      format: 'f32-planar', sampleRate: SAMPLE_RATE, numberOfFrames: samples.length, numberOfChannels: 1, timestamp: 0, data: samples,
    });
    encoder!.encode(data);
    data.close();
    await Promise.race([encoder!.flush(), failed]);
    // Every 20 ms must be there: a recording with a hole in it is worse than a large one.
    if (packets.length < Math.floor((samples.length / SAMPLE_RATE) * (CLOCK / PACKET))) return null;
    return new Blob([oggOpus(packets, head)], { type: 'audio/ogg' });
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
    if (encoder && (encoder as AudioEncoder).state !== 'closed') (encoder as AudioEncoder).close();
  }
}

/** The encoder's own header, if it gave one: it says how much of the start is not yet sound. */
function opusHead(description?: AllowSharedBufferSource): Uint8Array | null {
  if (!description) return null;
  const bytes = ArrayBuffer.isView(description)
    ? new Uint8Array(description.buffer, description.byteOffset, description.byteLength)
    : new Uint8Array(description);
  return bytes.length >= 19 && ascii(bytes.subarray(0, 8)) === 'OpusHead' ? bytes.slice() : null;
}

/** An Ogg file with these Opus packets of 20 ms, one channel (RFC 3533 and RFC 7845). */
export function oggOpus(packets: Uint8Array[], head: Uint8Array | null = null): Uint8Array<ArrayBuffer> {
  const pages = [page([head ?? defaultHead()], 0, 0, 2), page([tags()], 0, 1, 0)];
  for (let at = 0; at < packets.length; at += PER_PAGE) {
    const some = packets.slice(at, at + PER_PAGE);
    pages.push(page(some, (at + some.length) * PACKET, pages.length, at + PER_PAGE >= packets.length ? 4 : 0));
  }
  const out = new Uint8Array(pages.reduce((sum, item) => sum + item.length, 0));
  let at = 0;
  for (const item of pages) {
    out.set(item, at);
    at += item.length;
  }
  return out;
}

const ascii = (bytes: Uint8Array) => String.fromCharCode(...bytes);
const bytesOf = (text: string) => Uint8Array.from(text, (letter) => letter.charCodeAt(0));

function defaultHead(): Uint8Array {
  const out = new Uint8Array(19);
  out.set(bytesOf('OpusHead'));
  const view = new DataView(out.buffer);
  view.setUint8(8, 1); // version
  view.setUint8(9, 1); // channels
  view.setUint16(10, 312, true); // samples before the sound begins, as libopus needs them
  view.setUint32(12, SAMPLE_RATE, true);
  return out;
}

function tags(): Uint8Array {
  const vendor = bytesOf('InfoTrust');
  const out = new Uint8Array(8 + 4 + vendor.length + 4);
  out.set(bytesOf('OpusTags'));
  new DataView(out.buffer).setUint32(8, vendor.length, true);
  out.set(vendor, 12);
  return out;
}

/** `flags`: 2 for the first page, 4 for the last. */
function page(packets: Uint8Array[], samples: number, number: number, flags: number): Uint8Array {
  // Each packet's length, in bytes of 255 and a remainder.
  const lengths = packets.flatMap(({ length }) => [...new Array<number>(Math.floor(length / 255)).fill(255), length % 255]);
  const out = new Uint8Array(27 + lengths.length + packets.reduce((sum, item) => sum + item.length, 0));
  const view = new DataView(out.buffer);
  out.set(bytesOf('OggS'));
  view.setUint8(5, flags);
  view.setUint32(6, samples, true); // below 2^32 for a day of sound
  view.setUint32(14, 1, true); // stream
  view.setUint32(18, number, true);
  view.setUint8(26, lengths.length);
  out.set(lengths, 27);
  let at = 27 + lengths.length;
  for (const item of packets) {
    out.set(item, at);
    at += item.length;
  }
  view.setUint32(22, checksum(out), true);
  return out;
}

const CRC = Uint32Array.from({ length: 256 }, (_, i) => {
  let value = i << 24;
  for (let bit = 0; bit < 8; bit += 1) value = value & 0x80000000 ? (value << 1) ^ 0x04c11db7 : value << 1;
  return value >>> 0;
});

function checksum(bytes: Uint8Array): number {
  let value = 0;
  for (const byte of bytes) value = ((value << 8) ^ CRC[((value >>> 24) ^ byte) & 255]) >>> 0;
  return value;
}
