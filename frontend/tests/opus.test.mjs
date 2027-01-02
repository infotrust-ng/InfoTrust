import assert from 'node:assert/strict';
import test from 'node:test';
import { encodeOpus, oggOpus } from '../src/services/opus.ts';

/** The pages of an Ogg file, read back as RFC 3533 describes them. */
function pagesOf(bytes) {
  const view = new DataView(bytes.buffer);
  const pages = [];
  for (let at = 0; at < bytes.length;) {
    assert.equal(String.fromCharCode(...bytes.subarray(at, at + 4)), 'OggS');
    const count = bytes[at + 26];
    const lengths = [...bytes.subarray(at + 27, at + 27 + count)];
    const size = 27 + count + lengths.reduce((sum, n) => sum + n, 0);
    const whole = bytes.slice(at, at + size);
    whole.fill(0, 22, 26);
    let crc = 0; // bit by bit, unlike the code it checks
    for (const byte of whole) {
      crc ^= byte << 24;
      for (let i = 0; i < 8; i += 1) crc = crc & 0x80000000 ? (crc << 1) ^ 0x04c11db7 : crc << 1;
    }
    assert.equal(view.getUint32(at + 22, true), crc >>> 0, 'checksum');
    const packets = [];
    let from = at + 27 + count;
    let length = 0;
    for (const n of lengths) {
      length += n;
      if (n === 255) continue;
      packets.push([...bytes.subarray(from, from + length)]);
      from += length;
      length = 0;
    }
    assert.equal(length, 0, 'no packet runs on to the next page');
    pages.push({ flags: bytes[at + 5], samples: view.getUint32(at + 6, true), number: view.getUint32(at + 18, true), packets });
    at += size;
  }
  return pages;
}

test('an Ogg file holds every packet, whatever its length, in numbered pages with correct checksums', () => {
  const packets = [0, 1, 60, 254, 255, 256, 510, 700, ...new Array(120).fill(61)].map((n, i) => new Uint8Array(n).fill(i + 1));
  const pages = pagesOf(oggOpus(packets));
  assert.deepEqual(pages.map((page) => page.number), [0, 1, 2, 3, 4]);
  assert.deepEqual(pages.map((page) => page.flags), [2, 0, 0, 0, 4]);
  assert.equal(String.fromCharCode(...pages[0].packets[0].slice(0, 8)), 'OpusHead');
  assert.equal(String.fromCharCode(...pages[1].packets[0].slice(0, 8)), 'OpusTags');
  assert.deepEqual(pages.slice(2).flatMap((page) => page.packets), packets.map((packet) => [...packet]));
  assert.equal(pages.at(-1).samples, packets.length * 960);
});

/** A stand-in for the browser's encoder, one packet for each 20 ms. */
function pretend({ supported = true, lose = 0, fail = false, hang = false } = {}) {
  globalThis.AudioData = class { constructor(init) { Object.assign(this, init); } close() {} };
  globalThis.AudioEncoder = class {
    static async isConfigSupported() { return { supported }; }
    state = 'unconfigured';
    constructor(use) { this.use = use; }
    configure() { this.state = 'configured'; }
    encode(data) { this.count = Math.ceil(data.numberOfFrames / 320); }
    async flush() {
      if (hang) return new Promise(() => {});
      if (fail) return this.use.error(new Error('no'));
      for (let i = 0; i < this.count - lose; i += 1) this.use.output({ byteLength: 60, copyTo: (to) => to.fill(7) }, {});
    }
    close() { this.state = 'closed'; }
  };
}

test('a recording is compressed only when the browser returns all of it', async () => {
  const frames = Array.from({ length: 100 }, () => new Float32Array(512).fill(0.1));
  assert.equal(await encodeOpus(frames), null, 'no encoder in this browser');
  try {
    pretend();
    const file = await encodeOpus(frames);
    assert.equal(file.type, 'audio/ogg');
    const pages = pagesOf(new Uint8Array(await file.arrayBuffer()));
    assert.ok(pages.at(-1).samples / 48 >= 3200, 'all 3.2 s');
    assert.equal(await encodeOpus([]), null);
    for (const wrong of [{ supported: false }, { lose: 5 }, { fail: true }, { hang: true }]) {
      pretend(wrong);
      assert.equal(await encodeOpus(frames), null, JSON.stringify(wrong));
    }
  } finally {
    delete globalThis.AudioEncoder;
    delete globalThis.AudioData;
  }
});
