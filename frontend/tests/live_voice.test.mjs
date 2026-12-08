import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { ASK_INFOTRUST, ConversationSession, SYSTEM_INSTRUCTION, conversationSetup } from '../src/services/conversationSession.ts';
import { LIVE_URL, base64ToPcm, makeLiveConnector, mintLease, pcmToBase64, wireSetup } from '../src/services/liveTransport.ts';
import { isAffirmative, makeConversationHost } from '../src/services/conversationHost.ts';
import { makeVoiceMetrics, summarize } from '../src/services/voiceMetrics.ts';

const tick = () => new Promise(resolve => setImmediate(resolve));
async function settle(n = 6) { for (let i = 0; i < n; i++) await tick(); }

class FakeSocket {
  static all = [];
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.sent = [];
    FakeSocket.all.push(this);
    queueMicrotask(() => { this.readyState = 1; this.onopen?.(); });
  }
  send(data) { this.sent.push(JSON.parse(data)); }
  close(code = 1000) {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.onclose?.({ code, reason: '' });
  }
  server(message) { this.onmessage({ data: JSON.stringify(message) }); }
  drop(code, reason) { this.readyState = 3; this.onclose({ code, reason }); }
  of(kind) { return this.sent.filter(m => m[kind]).map(m => m[kind]); }
}
const pcm = Int16Array.of(1200, -1200, 32767, -32768);
const b64 = pcmToBase64(pcm);

function linkEvents() {
  const log = [];
  return { log, events: {
    interrupted: () => log.push('interrupted'), activity: () => log.push('activity'),
    resumeHandle: h => log.push('handle ' + h), dropped: q => log.push('dropped ' + q),
  } };
}
function handlers() {
  const log = [];
  return { log, handlers: {
    audio: p => log.push(['audio', p.length]), turnEnd: i => log.push(['turnEnd', i]),
    inputText: t => log.push(['in', t]), outputText: t => log.push(['out', t]),
    toolCall: c => log.push(['tool', c]), toolCancel: ids => log.push(['cancel', ids]), bargeIn: () => log.push(['bargeIn']),
  } };
}
async function open(h = handlers(), e = linkEvents(), setup = conversationSetup('handle-1')) {
  FakeSocket.all = [];
  const connect = makeLiveConnector(h.handlers, FakeSocket);
  const pending = connect({ value: 'auth_tokens/t 1', newSessionExpiresAt: 1e15 }, setup, e.events, new AbortController().signal);
  await tick();
  const ws = FakeSocket.all[0];
  ws.server({ setupComplete: {} });
  return { link: await pending, ws, h, e };
}

test('frontend session config matches the config the backend locks into every token', async () => {
  const locked = JSON.parse(await readFile(new URL('../../backend/app/services/voice_live_config.json', import.meta.url), 'utf8'));
  const setup = conversationSetup();
  assert.equal(setup.model, locked.model);
  assert.equal(SYSTEM_INSTRUCTION, locked.config.systemInstruction);
  assert.deepEqual(setup.config.tools, locked.config.tools);
  assert.deepEqual(ASK_INFOTRUST, locked.config.tools[0].functionDeclarations[0]);
  assert.deepEqual(setup.config.speechConfig, locked.config.speechConfig);
  assert.deepEqual(setup.config.responseModalities, locked.config.responseModalities);
  assert.equal(conversationSetup(undefined, 'gemini-x-live').model, 'gemini-x-live');
});

test('token fetch: relative expiry, refusals hand over to Talk, network errors stay retryable', async () => {
  const calls = [];
  const reply = (status, body) => async (url, init) => { calls.push({ url, init }); return Response.json(body, { status }); };
  const lease = await mintLease(new AbortController().signal,
    reply(200, { data: { token: 'auth_tokens/abc', model: 'gemini-3.8-live', new_session_expires_in: 60 } }), 'https://api.test', () => 1000);
  assert.deepEqual(lease, { value: 'auth_tokens/abc', model: 'gemini-3.8-live', newSessionExpiresAt: 61000 });
  assert.equal(calls[0].url, 'https://api.test/api/v1/voice/token');
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].init.credentials, 'omit');
  for (const [status, body] of [[429, { error: { code: 'VOICE_RATE_LIMITED' } }], [503, { error: { code: 'VOICE_UNAVAILABLE' } }],
    [502, {}], [200, { data: { token: 'AIza-not-a-token', new_session_expires_in: 60 } }]]) {
    await assert.rejects(mintLease(new AbortController().signal, reply(status, body), ''), e => e.fallback === true);
  }
  await assert.rejects(mintLease(new AbortController().signal, async () => { throw new TypeError('offline'); }, ''),
    e => !e.fallback);
});

test('a refused token ends the session in Talk at once, without retries', async () => {
  let mints = 0;
  const log = [];
  const session = new ConversationSession({
    consent: async () => true, now: () => 0,
    mint: async () => { mints++; throw Object.assign(new Error('refused'), { fallback: true, status: 429 }); },
    connect: async () => assert.fail('must not connect'),
    interrupt: () => log.push('interrupt'), micActive: () => {}, rest: () => log.push('rest'),
    fallback: () => log.push('talk'), warn: () => log.push('warn'),
  });
  await session.start();
  assert.equal(mints, 1);
  assert.deepEqual(log, ['interrupt', 'talk']);
});

test('wire: constrained endpoint, token in query, setup shape, audio frames and tool replies', async () => {
  const { link, ws } = await open();
  assert.equal(ws.url, `${LIVE_URL}?access_token=auth_tokens%2Ft%201`);
  assert.match(ws.url, /v1alpha\.GenerativeService\.BidiGenerateContentConstrained\?access_token=/);
  const [setup] = ws.of('setup');
  assert.deepEqual(setup, wireSetup(conversationSetup('handle-1')));
  assert.equal(setup.model, 'models/gemini-3.8-live');
  assert.deepEqual(setup.generationConfig.responseModalities, ['AUDIO']);
  assert.equal(setup.systemInstruction.parts[0].text, SYSTEM_INSTRUCTION);
  assert.deepEqual(setup.sessionResumption, { handle: 'handle-1' });
  link.send(pcm);
  const [input] = ws.of('realtimeInput');
  assert.equal(input.audio.mimeType, 'audio/pcm;rate=16000');
  assert.deepEqual(base64ToPcm(input.audio.data), pcm);
  link.toolResponse([{ id: 'c1', name: 'ask_infotrust', response: { status: 'confirmation_required' }, scheduling: 'SILENT' }]);
  assert.deepEqual(ws.of('toolResponse'), [{ functionResponses: [
    { id: 'c1', name: 'ask_infotrust', response: { status: 'confirmation_required' }, scheduling: 'SILENT' }] }]);
  link.close();
});

test('the connection resolves only after setupComplete and rejects quota before setup', async () => {
  FakeSocket.all = [];
  const connect = makeLiveConnector(handlers().handlers, FakeSocket);
  let resolved = false;
  const pending = connect({ value: 'auth_tokens/x' }, conversationSetup(), linkEvents().events, new AbortController().signal)
    .then(() => { resolved = true; }, error => error);
  await tick();
  assert.equal(resolved, false);
  FakeSocket.all[0].drop(1011, 'RESOURCE_EXHAUSTED: quota exceeded');
  const error = await pending;
  assert.equal(error.status, 429);
  assert.equal(error.code, 'RESOURCE_EXHAUSTED');
  const aborted = new AbortController();
  const later = connect({ value: 'auth_tokens/x' }, conversationSetup(), linkEvents().events, aborted.signal);
  aborted.abort();
  await assert.rejects(later);
});

test('sentence requests never overlap a model turn and each gets only its own audio and transcript', async () => {
  const { link, ws, h } = await open();
  ws.server({ serverContent: { modelTurn: { parts: [{ inlineData: { data: b64, mimeType: 'audio/pcm;rate=24000' } }] } } });
  const got = [[], []];
  const first = new AbortController();
  link.requestSentence({ text: 'The record lists 5 centres.', instruction: 'Read verbatim.' }, first.signal, p => got[0].push(p));
  link.requestSentence({ text: 'Source: Example Office.', instruction: 'Read verbatim.' }, new AbortController().signal, p => got[1].push(p));
  assert.equal(ws.of('clientContent').length, 0, 'waits for the model turn to finish');
  ws.server({ serverContent: { outputTranscription: { text: 'Hello there' } } });
  ws.server({ serverContent: { turnComplete: true } });
  assert.deepEqual(h.log, [['audio', 4], ['out', 'Hello there'], ['turnEnd', false]]);
  const [request] = ws.of('clientContent');
  assert.deepEqual(request, { turns: [{ role: 'user', parts: [{ text: 'Read verbatim.\n\nThe record lists 5 centres.' }] }], turnComplete: true });
  ws.server({ serverContent: { modelTurn: { parts: [{ inlineData: { data: b64, mimeType: 'audio/pcm;rate=24000' } }] } } });
  ws.server({ serverContent: { outputTranscription: { text: 'The record lists 5 centres.' } } });
  first.abort(); // Abandoned mid-turn: the next request must still wait for this turn to complete.
  ws.server({ serverContent: { outputTranscription: { text: ' extra' } } });
  assert.equal(ws.of('clientContent').length, 1);
  ws.server({ serverContent: { turnComplete: true } });
  assert.equal(ws.of('clientContent').length, 2);
  assert.deepEqual(got[0].map(p => p.pcm ? 'pcm' : p.transcriptDelta), ['pcm', 'The record lists 5 centres.']);
  ws.server({ serverContent: { outputTranscription: { text: 'Source: Example Office.' } } });
  ws.server({ serverContent: { turnComplete: true } });
  assert.deepEqual(got[1], [{ transcriptDelta: 'Source: Example Office.' }, { complete: true }]);
  assert.equal(h.log.length, 3, 'request output never reaches the free-speech handlers');
  link.close();
});

test('barge-in, tool calls, resumption handles, goAway and mid-session quota', async () => {
  const { link, ws, h, e } = await open();
  const got = [];
  link.requestSentence({ text: 'A.', instruction: 'Read.' }, new AbortController().signal, p => got.push(p));
  ws.server({ serverContent: { inputTranscription: { text: 'wait' }, interrupted: true } });
  assert.deepEqual(e.log, ['activity', 'interrupted']);
  assert.deepEqual(h.log.slice(-2), [['in', 'wait'], ['bargeIn']]);
  ws.server({ serverContent: { turnComplete: true } });
  assert.deepEqual(got, [], 'no completion for an interrupted request');
  ws.server({ toolCall: { functionCalls: [{ id: 'c9', name: 'ask_infotrust', args: { claim: 'X', language: 'pcm' } }] } });
  assert.deepEqual(h.log.at(-1), ['tool', [{ id: 'c9', name: 'ask_infotrust', args: { claim: 'X', language: 'pcm' } }]]);
  ws.server({ toolCallCancellation: { ids: ['c9'] } });
  assert.deepEqual(h.log.at(-1), ['cancel', ['c9']]);
  ws.server({ sessionResumptionUpdate: { newHandle: 'h2', resumable: true } });
  ws.server({ sessionResumptionUpdate: { newHandle: 'h3', resumable: false } });
  assert.equal(e.log.filter(x => x.startsWith('handle')).join(), 'handle h2');
  ws.server({ serverContent: { turnComplete: true } }); // ends the tool-call turn
  ws.server({ goAway: { timeLeft: '10s' } });
  assert.equal(e.log.at(-1), 'dropped false');
  const second = await open();
  second.ws.drop(1011, 'RESOURCE_EXHAUSTED');
  assert.equal(second.e.log.at(-1), 'dropped true');
});

test('affirmation detection accepts English and Pidgin yes, rejects hedges and corrections', () => {
  for (const yes of ['Yes.', 'Yeah, check it', 'Na so', 'Ehen!', 'Okay', 'Correct.', 'Go ahead']) assert.ok(isAffirmative(yes), yes);
  for (const no of ['No', 'Yes but the date is wrong', 'Wait', 'Not that one', 'Actually it was Kano', '', 'Tell me about INEC']) {
    assert.equal(isAffirmative(no), false, no);
  }
});

function hostHarness({ consent = 'allow', mint, ask } = {}) {
  FakeSocket.all = [];
  const store = new Map([['infotrust_google_voice_choice_v1', consent]]);
  const storage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k) };
  const audio = { played: [], streams: [], cleared: 0,
    play(frames, start, end) { audio.played.push({ frames, start, end }); },
    stream(start, end) { const s = { frames: [], start, end, push: f => s.frames.push(f), finish() { s.finished = true; } }; audio.streams.push(s); return s; },
    clearPlayback() { audio.cleared++; }, close() { audio.closed = true; } };
  const device = [];
  const speaker = { speak: (text, lang, end, fail, rate, start) => device.push({ text, lang, end, start }), cancel() {} };
  const asks = [];
  const metrics = makeVoiceMetrics();
  const hooks = {};
  const events = { speaking: [], ended: 0, fellBack: 0 };
  const controller = new AbortController();
  const host = makeConversationHost({
    eligible: true, metrics, storage, speaker, Socket: FakeSocket, confirmWaitMs: 5,
    openAudio: async (signal, onCapture, onPlaybackStart, onError) => { Object.assign(hooks, { onCapture, onPlaybackStart, onError }); return audio; },
    mint: mint ?? (async () => ({ value: 'auth_tokens/live', model: 'gemini-3.8-live', newSessionExpiresAt: Date.now() + 60000 })),
    ask: ask ?? (async body => { asks.push(body); return { display: [
      { role: 'statement', text: 'The test record lists 5 centres.' },
      { role: 'source', text: 'Source: Example Office, published 2 May.' }] }; }),
  });
  host(controller.signal, {
    speaking: on => events.speaking.push(on),
    end: () => { events.ended++; controller.abort(); },
    fallback: () => { events.fellBack++; controller.abort(); },
  });
  const ws = () => FakeSocket.all.at(-1);
  const sentences = () => ws().of('clientContent').map(c => c.turns[0].parts[0].text.split('\n\n')[1]);
  const answerSentence = (said = sentences().at(-1)) => {
    ws().server({ serverContent: { modelTurn: { parts: [{ inlineData: { data: b64, mimeType: 'audio/pcm;rate=24000' } }] } } });
    ws().server({ serverContent: { outputTranscription: { text: said } } });
    ws().server({ serverContent: { turnComplete: true } });
  };
  const finishPlayback = () => { const p = audio.played.at(-1); hooks.onPlaybackStart(); p.start(); p.end(); };
  return { controller, audio, device, asks, metrics, hooks, events, ws, sentences, answerSentence, finishPlayback };
}

async function connected(h) {
  await settle();
  h.ws().server({ setupComplete: {} });
  await settle();
}

test('host: model tool call → app read-back → spoken yes → one confirmed lookup → verified answer', async () => {
  const h = hostHarness();
  await connected(h);
  h.hooks.onCapture(Int16Array.of(5000));
  h.ws().server({ serverContent: { inputTranscription: { text: 'Is it true INEC has 5 centres?' } } });
  h.ws().server({ toolCall: { functionCalls: [{ id: 'c1', name: 'ask_infotrust', args: { claim: 'INEC has 5 centres', language: 'en' } }] } });
  await settle();
  assert.deepEqual(h.ws().of('toolResponse')[0].functionResponses[0],
    { id: 'c1', name: 'ask_infotrust', response: { status: 'confirmation_required' }, scheduling: 'SILENT' });
  h.ws().server({ serverContent: { turnComplete: true } }); // the tool-call turn ends
  assert.deepEqual(h.sentences(), ['You\'re asking whether “INEC has 5 centres”, right?']);
  h.answerSentence('You’re asking whether INEC has 5 centres, right'); // typography differs; words match
  h.finishPlayback();
  await settle();
  assert.equal(h.asks.length, 0, 'no lookup before the yes');
  h.ws().server({ serverContent: { inputTranscription: { text: 'Yes.' } } });
  h.ws().server({ toolCall: { functionCalls: [{ id: 'c2', name: 'ask_infotrust', args: { claim: 'INEC has 5 centres', language: 'en' } }] } });
  await settle();
  assert.deepEqual(h.asks, [{ text: 'INEC has 5 centres', selected_language: 'en', entered_by: 'voice', transcript_confirmed: true }]);
  h.ws().server({ serverContent: { turnComplete: true } });
  await settle();
  assert.deepEqual(h.sentences().slice(-1), ['The test record lists 5 centres.']);
  const reply = h.ws().of('toolResponse').at(-1).functionResponses[0];
  assert.equal(reply.id, 'c2');
  assert.equal(reply.scheduling, 'SILENT');
  assert.deepEqual(reply.response.display, ['The test record lists 5 centres.', 'Source: Example Office, published 2 May.']);
  h.answerSentence();
  const played = h.audio.played.length;
  h.hooks.onPlaybackStart();
  h.audio.played.at(-1).start();
  assert.equal(h.sentences().at(-1), 'Source: Example Office, published 2 May.', 'next sentence verified during playback');
  h.answerSentence('Source: Other Office, published 2 May.');
  h.audio.played.at(-1).end();
  assert.equal(h.audio.played.length, played, 'mismatch is not played from the session');
  assert.deepEqual(h.device.map(d => d.text), ['Source: Example Office, published 2 May.']);
  const report = h.metrics.report();
  assert.deepEqual([report.option_a.factual_sentences, report.option_a.fell_back], [2, 1]);
  assert.deepEqual(report.option_a.by_reason, { matched: 1, different_transcript: 1 });
  assert.deepEqual(report.option_a.read_backs, { total: 1, fell_back: 0 });
  assert.deepEqual(report.checks.languages_in_order, ['en', 'en']);
  assert.equal(report.latency_user_stop_to_first_audio.turns, 1);
  h.controller.abort();
  assert.equal(h.audio.closed, true);
});

test('host: a spoken yes is enough even if the model only replies with speech', async () => {
  const h = hostHarness();
  await connected(h);
  h.ws().server({ toolCall: { functionCalls: [{ id: 'c1', name: 'ask_infotrust', args: { claim: 'Polls open at 8', language: 'pcm' } }] } });
  await settle();
  h.ws().server({ serverContent: { turnComplete: true } });
  assert.deepEqual(h.sentences(), ['You dey ask whether “Polls open at 8”, abi?']);
  h.answerSentence('You dey ask whether Polls open at 8, abi?');
  h.finishPlayback();
  await settle();
  h.ws().server({ serverContent: { inputTranscription: { text: 'Na so.' } } });
  h.ws().server({ serverContent: { modelTurn: { parts: [{ inlineData: { data: b64 } }] } } });
  await settle();
  assert.equal(h.asks.length, 1);
  assert.equal(h.asks[0].selected_language, 'pcm');
  assert.equal(h.audio.streams.length, 0, 'model filler does not play over the checked answer');
  h.controller.abort();
});

test('host: corrections, hedges and barge-in never trigger a lookup; a later yes cannot confirm the old claim', async () => {
  const h = hostHarness();
  await connected(h);
  h.ws().server({ toolCall: { functionCalls: [{ id: 'c1', name: 'ask_infotrust', args: { claim: 'Draft claim', language: 'en' } }] } });
  await settle();
  h.ws().server({ serverContent: { turnComplete: true } });
  h.answerSentence('You\'re asking whether Draft claim, right?');
  h.finishPlayback();
  await settle();
  h.ws().server({ serverContent: { inputTranscription: { text: 'No, I meant Kano.' } } });
  h.ws().server({ serverContent: { modelTurn: { parts: [{ inlineData: { data: b64 } }] } } });
  h.ws().server({ serverContent: { turnComplete: true } });
  h.ws().server({ serverContent: { inputTranscription: { text: 'Yes.' } } });
  h.ws().server({ serverContent: { modelTurn: { parts: [{ inlineData: { data: b64 } }] } } });
  await settle();
  assert.equal(h.asks.length, 0);
  assert.equal(h.audio.streams.length, 2, 'ordinary conversation streams, one per model turn');
  assert.equal(h.audio.streams[0].finished, true);
  h.audio.streams[1].start();
  h.ws().server({ serverContent: { interrupted: true } });
  assert.ok(h.audio.cleared > 0);
  assert.equal(h.metrics.report().interruptions.total, 1);
  assert.equal(h.metrics.report().interruptions.while_assistant_audible, 1);
  h.controller.abort();
});

test('host: refused token and declined consent go straight to Talk without opening a socket', async () => {
  const refused = hostHarness({ mint: async () => { throw Object.assign(new Error('x'), { fallback: true, status: 429 }); } });
  await settle();
  assert.equal(refused.events.fellBack, 1);
  assert.equal(FakeSocket.all.length, 0);
  assert.deepEqual(refused.metrics.report().fallbacks_to_talk, ['token_429', 'session']);
  const declined = hostHarness({ consent: 'decline' });
  await settle();
  assert.equal(declined.events.fellBack, 1);
  assert.equal(FakeSocket.all.length, 0);
});

test('metrics summary: fallback rate excludes read-backs, median and slowest latency, no text stored', () => {
  const events = [
    ...Array.from({ length: 30 }, (_, i) => ({ t: i, type: 'route', index: i % 3, reason: i < 4 ? 'different_transcript' : 'matched' })),
    { t: 0, type: 'route', index: -1, reason: 'timeout' },
    ...[900, 700, 800, 1500].map(ms => ({ t: 0, type: 'first_audio', ms })),
  ];
  const report = summarize(events);
  assert.equal(report.option_a.fallback_rate, 13.3);
  assert.match(report.option_a.decision, /above 10%/);
  assert.deepEqual(report.option_a.read_backs, { total: 1, fell_back: 1 });
  assert.equal(report.latency_user_stop_to_first_audio.median_ms, 850);
  assert.equal(report.latency_user_stop_to_first_audio.slowest_ms, 1500);
  const store = new Map();
  const metrics = makeVoiceMetrics({ getItem: k => store.get(k), setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k) });
  metrics.record('route', { index: 0, reason: 'matched' });
  assert.equal(makeVoiceMetrics({ getItem: k => store.get(k), setItem() {}, removeItem() {} }).events().length, 1);
  metrics.clear();
  assert.equal(store.size, 0);
});

test('a read-back that was never voiced cannot be confirmed', async () => {
  const { CheckedVoicePlayback, ConfirmedVoiceClaim } = await import('../src/services/conversationFacts.ts');
  let unavailable = 0;
  const requests = [];
  const playback = new CheckedVoicePlayback({
    requestSentence: (r, signal, receive) => requests.push(receive),
    play() {}, clearPlayback() {}, cancel() {},
    speak(text, lang, end, fail) { assert.equal(lang, 'en-NG'); fail(); },
    route() {}, unavailable: () => unavailable++,
  });
  const tool = new ConfirmedVoiceClaim(playback);
  const reading = tool.readBack('Polls open at 8', 'pcm', line => playback.say(line, 'en-NG'));
  requests[0]({ pcm: Int16Array.of(1), transcriptDelta: 'Something else', complete: true });
  await reading;
  tool.yes();
  assert.equal(tool.awaiting(), undefined);
  assert.equal((await tool.ask_infotrust('Polls open at 8', 'pcm', async () => assert.fail('no lookup'))).status, 'confirmation_required');
  assert.equal(unavailable, 1);
});

