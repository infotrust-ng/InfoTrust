import test from 'node:test';
import assert from 'node:assert/strict';
import { HandsFree, HANDS_FREE_KEY } from '../src/services/wake/handsFree.ts';
import { WakeGate } from '../src/services/wake/wakeGate.ts';

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: (key) => data.delete(key),
  };
}

function harness({ stored = {}, activated = true } = {}) {
  const runs = [];
  let clock = 0;
  const storage = memoryStorage(stored);
  const hf = new HandsFree({
    listen: (signal, events) => runs.push({ signal, events }),
    now: () => clock,
    storage,
    userActivated: () => activated,
  });
  const wakes = [];
  hf.onWake(() => wakes.push(clock));
  const current = () => runs.at(-1);
  const say = (scores) => {
    for (const score of scores) {
      clock += 80;
      current().events.onScore(score);
    }
  };
  return { hf, runs, storage, wakes, current, say };
}

test('the gate needs three scores in a row above 0.8, then waits two seconds', () => {
  const gate = new WakeGate();
  const at = (score, ms) => gate.accept(score, ms);
  assert.equal(at(0.9, 0), false);
  assert.equal(at(0.9, 80), false);
  assert.equal(at(0.5, 160), false); // the run is broken
  assert.equal(at(0.9, 240), false);
  assert.equal(at(0.81, 320), false);
  assert.equal(at(0.95, 400), true);
  assert.equal(at(0.95, 480), false); // cool-down
  assert.equal(at(0.95, 2399), false);
  assert.equal(at(0.95, 2400), false);
  assert.equal(at(0.95, 2480), false);
  assert.equal(at(0.95, 2560), true);
  assert.equal(new WakeGate().accept(Number.NaN, 0), false);
});

test('off by default: no microphone until the switch is turned on', () => {
  const h = harness();
  assert.equal(h.hf.getState(), 'off');
  assert.equal(h.runs.length, 0);
  h.hf.setEnabled(true);
  assert.equal(h.runs.length, 1);
  assert.equal(h.hf.getState(), 'loading');
  h.current().events.onReady();
  assert.equal(h.hf.getState(), 'listening');
  assert.equal(h.storage.data.get(HANDS_FREE_KEY), 'on');
  h.hf.setEnabled(false);
  assert.equal(h.runs[0].signal.aborted, true);
  assert.equal(h.hf.getState(), 'off');
  assert.equal(h.storage.data.has(HANDS_FREE_KEY), false);
});

test('hearing “InfoTrust” lets go of the microphone, opens voice, and listens again after', () => {
  const h = harness();
  h.hf.setEnabled(true);
  h.current().events.onReady();
  h.say([0.2, 0.9, 0.9, 0.9]);
  assert.equal(h.wakes.length, 1);
  assert.equal(h.runs[0].signal.aborted, true, 'the microphone is free for voice');
  assert.equal(h.hf.getState(), 'paused');
  h.hf.pause('voice'); // the app opens voice
  assert.equal(h.runs.length, 1);
  h.hf.resume('voice'); // voice closed
  assert.equal(h.runs.length, 2);
  assert.equal(h.runs[1].signal.aborted, false);
});

test('scores from a stopped run are ignored', () => {
  const h = harness();
  h.hf.setEnabled(true);
  const old = h.current();
  h.hf.pause('hidden');
  old.events.onScore(1);
  old.events.onScore(1);
  old.events.onScore(1);
  assert.equal(h.wakes.length, 0);
});

test('a hidden page does not hold the microphone', () => {
  const h = harness();
  h.hf.setEnabled(true);
  h.hf.pause('hidden');
  assert.equal(h.runs[0].signal.aborted, true);
  assert.equal(h.hf.getState(), 'paused');
  h.hf.resume('hidden');
  assert.equal(h.runs.length, 2);
});

test('switched on in an earlier visit, it waits for a tap before starting', () => {
  const h = harness({ stored: { [HANDS_FREE_KEY]: 'on' }, activated: false });
  assert.equal(h.hf.getState(), 'waiting-for-tap');
  assert.equal(h.runs.length, 0);
  h.hf.activate();
  assert.equal(h.runs.length, 1);
});

test('a blocked microphone or unsupported browser switches it off; other failures can be retried', () => {
  for (const [reason, state] of [['denied', 'denied'], ['unsupported', 'unsupported']]) {
    const h = harness();
    h.hf.setEnabled(true);
    h.current().events.onFailure(reason);
    assert.equal(h.hf.getState(), state);
    assert.equal(h.hf.isEnabled(), false);
    assert.equal(h.storage.data.has(HANDS_FREE_KEY), false);
  }
  const h = harness();
  h.hf.setEnabled(true);
  h.current().events.onFailure('failed');
  assert.equal(h.hf.getState(), 'failed');
  h.hf.resume('voice');
  assert.equal(h.runs.length, 1, 'no silent retry loop');
  h.hf.setEnabled(false);
  h.hf.setEnabled(true);
  assert.equal(h.runs.length, 2);
  assert.equal(h.hf.getState(), 'loading');
});

test('storage that throws (private browsing) still lets the switch work', () => {
  const hf = new HandsFree({
    listen: () => {},
    now: () => 0,
    storage: { getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); }, removeItem() { throw new Error('denied'); } },
    userActivated: () => true,
  });
  hf.setEnabled(true);
  assert.equal(hf.getState(), 'loading');
});
