import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';
import { CheckedVoicePlayback, ConfirmedVoiceClaim } from '../src/services/conversationFacts.ts';
import { ConversationSession, silenceDuration } from '../src/services/conversationSession.ts';

const display = [
  { role: 'statement', text: { text: 'The test record lists 5 centres.', lang: 'en' } },
  { role: 'caveat', text: 'The record is provisional.' },
  { role: 'source', text: 'Source: Example Office, published 2 May.' },
];
const lines = display.map(b => typeof b.text === 'string' ? b.text : b.text.text);
const pcm = new Int16Array([301, -701]);

function output(manual = false, requestSentence) {
  const requests = [], played = [], device = [], routes = [], starts = [];
  const engine = new CheckedVoicePlayback({
    requestSentence: requestSentence ?? (({ text, instruction }, signal, receive) => {
      requests.push({ text, instruction, signal, receive });
      if (!manual) receive({ pcm, transcriptDelta: text, complete: true });
    }),
    play(frames, start, end) { played.push({ frames, start, end }); },
    clearPlayback() {}, cancel() {},
    speak(text, lang, end, fail, _rate, start) { device.push({ text, lang, end, fail, start }); },
    route(index, reason) { routes.push([index, reason]); },
    firstCheckedSpeech(ms) { starts.push(ms); },
  });
  function match(index) {
    const { text, receive } = requests[index];
    receive({ pcm, transcriptDelta: text, complete: true });
  }
  return { engine, requests, match, played, device, routes, starts };
}

test('tool requires a finished read-back and explicit confirmation of the same claim and language', async () => {
  const tool = new ConfirmedVoiceClaim(output().engine);
  const calls = [];
  const ask = async body => { calls.push(body); return { display }; };
  let finish;
  const reading = tool.readBack('First draft', 'en', () => new Promise(resolve => { finish = resolve; }));
  tool.yes();
  const call = (text, lang) => tool.ask_infotrust(text, lang, ask);
  assert.equal((await call('First draft', 'en')).status, 'confirmation_required');
  await tool.readBack('Corrected draft', 'en', async line => assert.ok(line.includes('Corrected draft')));
  finish();
  await reading;
  assert.equal((await call('Corrected draft', 'en')).status, 'confirmation_required');
  tool.yes();
  assert.equal((await call('Corrected draft', 'pcm')).status, 'confirmation_required');
  assert.equal((await call('First draft', 'en')).status, 'confirmation_required');
  assert.equal((await call('Corrected draft', 'en')).blocks.length, 3);
  assert.equal((await call('Corrected draft', 'en')).status, 'confirmation_required');
  assert.deepEqual(calls, [{ text: 'Corrected draft', selected_language: 'en',
    entered_by: 'voice', transcript_confirmed: true }]);
});

test('a corrected or interrupted claim discards late QA results', async () => {
  const tool = new ConfirmedVoiceClaim(output().engine);
  await tool.readBack('Draft claim', 'en', async () => {});
  tool.yes();
  let resolve, signal;
  const pending = tool.ask_infotrust('Draft claim', 'en', (_, s) => {
    signal = s;
    return new Promise(done => { resolve = done; });
  });
  tool.reset();
  assert.equal(signal.aborted, true);
  resolve({ display });
  assert.deepEqual(await pending, { status: 'cancelled', blocks: [] });
});

test('matching verdict, caveat and source play in the session voice after final verification', () => {
  const h = output(true);
  h.engine.begin([{ role: 'headline', text: 'Here is what our sources say.' }, ...display]);
  for (let i = 0; i < lines.length; i++) {
    const r = h.requests[i];
    assert.equal(r.text, lines[i]);
    assert.match(r.instruction, /verbatim/);
    const audio = Int16Array.of(i + 10);
    r.receive({ pcm: audio, transcriptDelta: r.text });
    audio.fill(777);
    assert.equal(h.played.length, i);
    r.receive({ complete: true });
    assert.deepEqual(h.played[i].frames, [Int16Array.of(i + 10)]);
    h.played[i].start();
    h.played[i].end();
  }
  assert.equal(h.starts.length, 1);
  assert.deepEqual(h.device, []);
  assert.deepEqual(h.routes, [[0,'matched'], [1,'matched'], [2,'matched']]);
});

test('one opener is preempted by the confirmed QA result', async () => {
  const h = output(true), tool = new ConfirmedVoiceClaim(h.engine);
  let resolve;
  const ask = () => new Promise(done => { resolve = done; });
  await tool.readBack('Check this claim', 'en', async () => {});
  tool.yes();
  const result = tool.ask_infotrust('Check this claim', 'en', ask);
  assert.deepEqual(h.requests.map(r => r.text), ['Okay, let me check that…']);
  assert.equal((await tool.ask_infotrust('Check this claim','en',ask)).status, 'confirmation_required');
  resolve({ display });
  await result;
  assert.equal(h.requests[0].signal.aborted, true);
  h.match(0);
  assert.equal(h.played.length, 0);
  assert.equal(h.requests[1].text, lines[0]);
  tool.reset();
});

test('five injected mismatches each fall back for exactly one sentence', () => {
  for (const [bad, altered] of [[0,'This is false.'], [0,lines[0].replace('5','50')],
    [2,lines[2].replace('2 May','3 May')], [2,lines[2].replace('Example','Other')], [1,'']]) {
    const h = output(true);
    h.engine.begin(display);
    for (let i = 0; i < lines.length; i++) {
      if (i === bad) {
        h.requests[i].receive({ pcm: Int16Array.of(777), transcriptDelta: altered, complete: true });
        h.match(i); // stale duplicate
        assert.deepEqual(h.device.map(u => u.text), [lines[i]]);
        h.device[0].end();
      } else {
        h.match(i);
        h.played.at(-1).end();
      }
    }
    assert.deepEqual(h.requests.map(r => r.text), lines);
    assert.deepEqual(h.routes, lines.map((_, i) => [i, i === bad ? 'different_transcript' : 'matched']));
    assert.equal(h.played.length, 2);
    assert.ok(h.played.every(p => p.frames[0][0] === pcm[0]));
  }
});

test('malformed evidence fails closed and raw URLs preserve their surrounding caveats', () => {
  for (const invalid of [[], [{role:'invented',text:'invented'}]]) {
    const h = output();
    h.engine.begin(invalid);
    assert.deepEqual(h.requests.map(r=>r.text), ["I couldn't find a checked answer for that."]);
  }
  const h = output();
  h.engine.begin([display[0], {role:'caveat',text:'See https://example.test for exclusions.'}, display[2]]);
  for (const item of h.played) item.end();
  assert.deepEqual(h.requests.map(r=>r.text), [lines[0], 'See link for exclusions.', lines[2]]);
});

test('oversized output, missing audio and timeout each trigger one logged fallback', t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const h = output(true);
  h.engine.begin(display);
  h.requests[0].receive({ pcm: new Int16Array(720001) });
  h.device[0].end();
  h.requests[1].receive({ transcriptDelta: lines[1], complete:true });
  h.device[1].end();
  t.mock.timers.tick(12000);
  assert.deepEqual(h.routes, [[0,'output_limit'],[1,'no_audio'],[2,'timeout']]);
  assert.equal(h.played.length, 0);
  assert.deepEqual(h.device.map(u=>u.text), lines);
});

function session(overrides = {}) {
  const log = [];
  const connections = [];
  let leases = 0;
  const deps = {
    consent: async () => true,
    now: () => 0,
    mint: async () => ({ value: String(++leases), newSessionExpiresAt: 60000 }),
    connect: async (lease, setup, events) => {
      connections.push({ lease, setup, events });
      return { close: () => log.push('closed'), send: () => log.push('sent') };
    },
    interrupt: () => log.push('interrupt'), micActive: value => log.push('mic ' + value),
    warn: reason => log.push(reason), fallback: () => log.push('talk'), rest: () => log.push('wake'),
    latency: ms => log.push(ms), ...overrides,
  };
  return { engine: new ConversationSession(deps), connections, log };
}

test('interrupted drops held PCM and rejects late audio and transcripts five times', async t => {
  const h = output(true);
  const { engine, connections } = session({ interrupt: () => h.engine.interrupted() });
  t.after(() => engine.stop());
  await engine.start();
  for (let i = 0; i < 5; i++) {
    h.engine.begin(display);
    const r = h.requests.at(-1);
    r.receive({ pcm });
    connections[0].events.interrupted();
    assert.equal(r.signal.aborted, true);
    r.receive({ pcm, transcriptDelta: r.text, complete: true });
  }
  assert.deepEqual(h.routes, []);
  assert.equal(h.played.length + h.device.length, 0);
});

test('near-expiry lease refreshed before connect, fresh token and latest handle used on reconnect', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  let n = 0;
  const { engine, connections, log } = session({
    mint: async () => ({ value: String(++n), newSessionExpiresAt: n === 1 ? 2000 : 60000 }),
  });
  t.after(() => engine.stop());
  await engine.start();
  const first = connections[0];
  assert.equal(first.lease.value, '2');
  assert.equal(first.setup.model, 'gemini-3.8-live');
  const config = first.setup.config;
  assert.deepEqual(config.realtimeInputConfig.automaticActivityDetection, {
    disabled: false, startOfSpeechSensitivity: 'START_SENSITIVITY_HIGH', silenceDurationMs: 700 });
  assert.deepEqual(config.responseModalities, ['AUDIO']);
  assert.deepEqual(config.inputAudioTranscription, {});
  assert.deepEqual(config.outputAudioTranscription, {});
  assert.deepEqual(config.contextWindowCompression, { slidingWindow: {} });
  assert.deepEqual(config.tools.flatMap(t => t.functionDeclarations.map(f => [f.name, f.behavior])),
    [['ask_infotrust', 'NON_BLOCKING']]);
  first.events.resumeHandle('context-a');
  engine.capture(pcm);
  first.events.dropped(false);
  engine.capture(pcm);
  t.mock.timers.tick(250);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(connections.map(c => [c.lease.value, c.setup.config.sessionResumption.handle]), [['2', undefined], ['3', 'context-a']]);
  first.events.dropped(true);
  assert.deepEqual(log, ['mic true', 'sent', 'closed', 'mic false', 'interrupt']);
});

test('quota at mint and mid-session closes capture and invokes Talk once', async () => {
  const mintFailure = session({ mint: async () => { throw { status: 429 }; } });
  await mintFailure.engine.start();
  assert.deepEqual(mintFailure.log, ['quota', 'interrupt', 'talk']);
  const { engine, connections, log } = session();
  await engine.start();
  engine.capture(pcm);
  connections[0].events.dropped(true);
  connections[0].events.dropped(true);
  engine.capture(pcm);
  assert.deepEqual(log, ['mic true', 'sent', 'quota', 'closed', 'mic false', 'interrupt', 'talk']);
});

test('activity resets idle timeout, silence ends at 20 seconds, latency measured once per turn', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { engine, connections, log } = session();
  await engine.start();
  engine.userStopped(100);
  engine.playbackStarted(820);
  engine.playbackStarted(920);
  t.mock.timers.tick(18000);
  connections[0].events.activity();
  t.mock.timers.tick(19999);
  assert.deepEqual(log, [720]);
  t.mock.timers.tick(1);
  assert.deepEqual(log, [720, 'closed', 'interrupt', 'wake']);
  assert.deepEqual(['500', '900', '901', '', '10'].map(silenceDuration), [500, 900, 700, 700, 700]);
});

test('PCM worklets capture 30 ms at 16 kHz and clear current and queued 24 kHz samples', async () => {
  const processors = {};
  const messages = [];
  const module = await readFile(new URL('../public/conversation-pcm.js', import.meta.url), 'utf8');
  vm.runInNewContext(module, {
    Int16Array, AudioWorkletProcessor: class { port = { postMessage: value => messages.push(value) }; },
    registerProcessor: (name, fn) => { processors[name] = fn; },
  });
  const capture = new processors['infotrust-conversation-capture']();
  for (let i = 0; i < 3; i++) capture.process([[new Float32Array(128).fill(-1)]]);
  assert.equal(messages.length, 0);
  capture.process([[new Float32Array(128).fill(1)]]);
  assert.equal(messages[0].length, 480);
  assert.equal(messages[0][0], -32768);
  assert.equal(messages[0][479], 32767);
  const playback = new processors['infotrust-conversation-playback']();
  const samples = new Float32Array(128);
  for (let i = 0; i < 5; i++) {
    playback.port.onmessage({ data: new Int16Array(960).fill(16384) });
    playback.process([], [[samples]]);
    assert.ok(samples.every(x => x === 0.5));
    playback.port.onmessage({ data: 'clear' });
    playback.process([], [[samples]]);
    assert.ok(samples.every(x => x === 0));
  }
  messages.length = 0;
  playback.port.onmessage({ data: new Int16Array(129).fill(8192) });
  playback.port.onmessage({ data: 'finish' });
  assert.equal(playback.process([], [[samples]]), true);
  assert.deepEqual(messages, ['started']);
  assert.equal(playback.process([], [[samples]]), false);
  assert.equal(samples[0], .25);
  assert.deepEqual(messages, ['started', 'ended']);
  assert.equal(playback.process([], [[samples]]), false);
  assert.deepEqual(messages, ['started', 'ended']);
});

test('default QA path sends one confirmed request and preserves its source', async t => {
  const tool = new ConfirmedVoiceClaim(output().engine);
  let count = 0;
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    count++;
    assert.equal(url, '/api/v1/qa/ask');
    assert.deepEqual(JSON.parse(options.body), { text: 'Check this record', selected_language: 'en',
      entered_by: 'voice', transcript_confirmed: true });
    return Response.json({ data: { display } });
  });
  await tool.readBack('Check this record', 'en', async () => {});
  assert.equal(count, 0);
  tool.yes();
  const answer = await tool.ask_infotrust('Check this record', 'en');
  assert.equal(count, 1);
  assert.equal(answer.blocks.at(-1).text, lines.at(-1));
});

test('an exact prefix cannot release extra unverified audio', () => {
  const h = output(true);
  h.engine.begin(display);
  h.requests[0].receive({ pcm, transcriptDelta: lines[0] });
  h.requests[0].receive({ pcm, transcriptDelta: ' Invented content. ' });
  assert.equal(h.played.length, 0);
  assert.deepEqual(h.routes, [[0, 'different_transcript']]);
  h.engine.interrupted();
  h.device[0].end();
  assert.equal(h.requests.length, 1);
});

test('sentence requests use the current session link and late replies after stop are ignored', async () => {
  const sent = [];
  const { engine } = session({ connect: async () => ({
    close() {}, send() {}, requestSentence: (request, signal, receive) => sent.push({ request, signal, receive }),
  }) });
  await engine.start();
  const h = output(true, engine.requestSentence);
  h.engine.begin(display);
  assert.equal(sent[0].request.text, lines[0]);
  sent[0].receive({ pcm, transcriptDelta: lines[0], complete: true });
  h.played[0].end();
  assert.equal(sent[1].request.text, lines[1]);
  engine.stop();
  sent[1].receive({ pcm, transcriptDelta: lines[1], complete: true });
  h.engine.interrupted();
  assert.deepEqual(h.routes, [[0, 'matched']]);
});

test('ineligible, declined or dismissed sessions never request a lease', async () => {
  const { conversationConsent } = await import('../src/services/conversationConsent.ts');
  const values = new Map();
  const store = { getItem: k => values.get(k), setItem: (k, v) => values.set(k, v) };
  let prompts = 0;
  const prompt = async () => { prompts++; return 'decline'; };
  const signal = new AbortController().signal;
  assert.equal(await conversationConsent(false, store, prompt, signal), false);
  assert.equal(prompts, 0);
  assert.equal(await conversationConsent(true, store, prompt, signal), false);
  assert.equal(await conversationConsent(true, store, prompt, signal), false);
  assert.equal(prompts, 1);
  values.clear();
  assert.equal(await conversationConsent(true, store, async () => undefined, signal), false);
  assert.equal(values.size, 0);
  let requested = 0;
  const { engine, log } = session({ consent: async () => false, mint: async () => { requested++; } });
  await engine.start();
  assert.equal(requested, 0);
  assert.deepEqual(log, ['interrupt', 'talk']);
});

test('farewells end a turn only when they stand alone', async () => {
  const { engine, log } = session();
  await engine.start();
  engine.finalUserTranscript('Thank you, can you check that date too?');
  assert.deepEqual(log, []);
  engine.finalUserTranscript('Thank you.');
  assert.equal(log.at(-1), 'wake');
});

test('one-sentence lookahead overlaps verification and preserves ordering across 36 sentences', () => {
  const h = output(true);
  const blocks = Array.from({ length: 36 }, (_, index) => ({
    role: 'statement', text: `This test record lists ${index + 1} centres.`,
  }));
  h.engine.begin(blocks);
  h.match(0);
  let conversationCount = 0;
  let deviceCount = 0;
  for (let i = 0; i < blocks.length; i++) {
    const mismatch = i % 4 === 2;
    const current = mismatch ? h.device[deviceCount++] : h.played[conversationCount++];
    assert.equal(h.routes.length, i + 1);
    assert.equal(h.requests.length, i + 1);
    current.start();
    current.start(); // Duplicate callbacks must not issue another request.
    if (i + 1 < blocks.length) {
      const expected = blocks[i + 1].text;
      assert.equal(h.requests[i + 1].text, expected);
      const nextMismatch = (i + 1) % 4 === 2;
      h.requests[i + 1].receive({ pcm, transcriptDelta: nextMismatch ? expected + ' Extra.' : expected, complete: true });
      assert.equal(h.played.length + h.device.length, i + 1, 'next sentence waits for the speaker');
    }
    assert.equal(h.requests.length, Math.min(i + 2, blocks.length));
    current.end();
    current.end();
  }
  assert.equal(conversationCount, 27);
  assert.equal(deviceCount, 9);
  assert.deepEqual(h.routes, blocks.map((_, i) => [i, i % 4 === 2 ? 'different_transcript' : 'matched']));
});

test('playback finishing before lookahead verification waits without requesting twice', () => {
  const h = output(true);
  h.engine.begin(display);
  h.match(0);
  h.played[0].start();
  h.requests[1].receive({ pcm, transcriptDelta: lines[1] });
  h.played[0].end();
  assert.equal(h.played.length, 1);
  assert.equal(h.requests.length, 2);
  h.requests[1].receive({ complete: true });
  assert.equal(h.played.length, 2);
  h.engine.interrupted();
});

test('interruption discards both pending verification and a prepared sentence, including fallback', () => {
  for (const state of ['pending', 'matched', 'mismatch']) {
    const h = output(true);
    h.engine.begin(display);
    h.match(0);
    h.played[0].start();
    const next = h.requests[1];
    if (state !== 'pending') {
      next.receive({ pcm, transcriptDelta: state === 'matched' ? lines[1] : 'Wrong.', complete: true });
    }
    h.engine.interrupted();
    assert.ok(next.signal.aborted);
    h.engine.begin([display[2]]);
    next.receive({ pcm, transcriptDelta: lines[1], complete: true });
    h.played[0].end();
    h.played[0].start();
    assert.deepEqual(h.routes, [[0, 'matched']]);
    assert.deepEqual(h.device, []);
    h.match(2);
    assert.equal(h.played.length, 2);
    assert.equal(h.requests[2].text, lines[2]);
    h.played[1].end();
  }
});
