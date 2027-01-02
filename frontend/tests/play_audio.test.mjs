import test from 'node:test';
import assert from 'node:assert';
import { playAudio } from '../src/services/voiceRecorder.ts';

/** A sound that has not begun yet. As in browsers, pausing it then rejects play() with AbortError. */
class SlowAudio {
  static last;
  waiting = [];
  constructor() { SlowAudio.last = this; }
  play() { return new Promise((resolve, reject) => this.waiting.push({ resolve, reject })); }
  pause() { for (const { reject } of this.waiting.splice(0)) reject(Object.assign(new Error('interrupted by a call to pause()'), { name: 'AbortError' })); }
  begin() { for (const { resolve } of this.waiting.splice(0)) resolve(); }
}

const start = () => {
  globalThis.Audio = SlowAudio;
  const playback = playAudio(new Blob(['sound']));
  const state = { value: 'playing' };
  playback.done.then(() => { state.value = 'ended'; }, (error) => { state.value = `failed: ${error.name}`; });
  return { playback, state, sound: SlowAudio.last };
};
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

test('a noise just as the answer starts pauses it, and it goes on afterwards', async () => {
  for (const wait of [settle, async () => {}]) {
    const { playback, state, sound } = start();
    playback.pause();
    await wait();
    playback.resume();
    await settle();
    assert.strictEqual(state.value, 'playing');
    sound.begin();
    sound.onended();
    await settle();
    assert.strictEqual(state.value, 'ended');
  }
});

test('a sound that the browser refuses to play is still a failure', async () => {
  for (const name of ['NotAllowedError', 'AbortError']) {
    const { state, sound } = start();
    sound.waiting[0].reject(Object.assign(new Error('refused'), { name }));
    await settle();
    assert.strictEqual(state.value, `failed: ${name}`);
  }
});
