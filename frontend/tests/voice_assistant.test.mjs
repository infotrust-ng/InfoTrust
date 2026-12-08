import test from 'node:test';
import assert from 'node:assert';
// Node 22.18+ runs this TypeScript file directly (type stripping).
import {
  VoiceAssistant,
  answerToSentences,
  isLikelyEcho,
  matchWakePhrase,
  parseCommand,
  visibleStatus,
  packPolicy,
  isMetered,
  PLAIN_STATUS,
} from '../src/services/voiceAssistant.ts';

// --- wake word -------------------------------------------------------------

test('wake word accepts accented spellings of the full name', () => {
  const heard = [
    'InfoTrust',
    'info trust',
    'Info Trust,',
    'infor trust',
    'imfo trust',
    'in for trust',
    'info tros',
    'infotrus',
    'hey infotrust',
  ];
  for (const h of heard) assert.ok(matchWakePhrase(h).matched, `should wake on "${h}"`);
});

test('wake word keeps a question said in the same breath', () => {
  assert.strictEqual(
    matchWakePhrase('Info Trust when is the Anambra election').remainder,
    'when is the anambra election'.replace('anambra', 'Anambra')
  );
  assert.strictEqual(matchWakePhrase('hey InfoTrust, read updates').remainder, 'read updates');
  assert.strictEqual(matchWakePhrase('InfoTrust, is BVAS used in Kano?').remainder, 'is BVAS used in Kano?');
});

test('wake word ignores ordinary speech', () => {
  const heard = [
    'info', 'hey info', 'Infor', 'ok info', 'abeg info trust', 'Oya info trust',
    'information about the election',
    'I need info about PVC',
    'in front of the house',
    'trust me',
    'industry',
    'infinity',
    'the info trust gave',
  ];
  for (const h of heard) assert.ok(!matchWakePhrase(h).matched, `should not wake on "${h}"`);
});

// --- commands --------------------------------------------------------------

test('short commands in English and Pidgin', () => {
  assert.strictEqual(parseCommand('Stop'), 'stop');
  assert.strictEqual(parseCommand('abeg stop'), 'stop');
  assert.strictEqual(parseCommand('say that again'), 'repeat');
  assert.strictEqual(parseCommand('next one'), 'next');
  assert.strictEqual(parseCommand('read the latest updates'), 'read_updates');
  assert.strictEqual(parseCommand('wetin dey happen'), 'read_updates');
  assert.strictEqual(parseCommand('yes please'), 'yes');
  assert.strictEqual(parseCommand('na so'), 'yes');
  assert.strictEqual(parseCommand('no be so'), 'no');
  assert.strictEqual(parseCommand('when is the next governorship election'), null);
  assert.strictEqual(parseCommand('stop the rigging in Kano'), null);
});

test('echo detection ignores the assistant hearing itself', () => {
  const speaking = 'INEC has not moved the Anambra governorship election.';
  assert.ok(isLikelyEcho('has not moved the anambra', speaking));
  assert.ok(!isLikelyEcho('wait what about Lagos', speaking));
});

test('only validated display blocks are spoken, sources announced', () => {
  const sentences = answerToSentences({
    outcome: 'answered',
    headline: 'IGNORED when display exists',
    statements: [{ text: 'IGNORED' }],
    display: [
      { role: 'headline', text: 'Headline fixture' },
      { role: 'statement', text: { text: 'First sentence. Second sentence.' } },
      { role: 'caveat', text: 'Caveat fixture.' },
      { role: 'source', text: 'Source: fixture. This source has been replaced by a newer one.' },
    ],
  });
  assert.deepStrictEqual(sentences, [
    'Headline fixture',
    'First sentence. Second sentence.',
    'Caveat fixture.',
    'Source: fixture. This source has been replaced by a newer one.',
  ]);
});

// --- engine with a fake microphone and speaker ------------------------------

function makeHarness({ online = true, available = 'available', confidence = 0.95, local = true, cached = !online, installs = true, listenForWake, conversation, browserVoice = false } = {}) {
  const spoken = [];
  const cues = [];
  let feedReads = 0;
  const asked = [];
  const claims = [];
  const rates = [];
  const starts = [];
  let pendingSpeech = null;
  let speechError;
  const timers = new Map();
  let timerId = 0;
  let rec = null;

  class FakeRecognition {
    constructor() {
      rec = this;
      if (local) this.processLocally = false;
      this.started = 0;
      this.running = false;
    }
    start() {
      this.started++;
      this.running = true;
    }
    stop() {
      this.running = false;
    }
    abort() {
      this.running = false;
    }
  }

  const engine = new VoiceAssistant({
    createRecognition: () => new FakeRecognition(),
    createOnlineRecognition: browserVoice ? () => new FakeRecognition() : undefined,
    listenForWake, conversation,
    recognitionStatic: {
      available: async ({ langs }) => (langs[0] === 'en-NG' ? 'unavailable' : available),
      install: async () => installs,
    },
    speak: (text, _lang, onEnd, onError, rate, onStart) => {
      starts.push({ rate, onStart });
      speechError = onError;
      spoken.push(text);
      pendingSpeech = onEnd;
    },
    cancelSpeech: () => {
      pendingSpeech = null;
    },
    checkClaim: async text => { claims.push(text); return { display: [{ role: 'headline', text: 'Claim fixture.' }] }; },
    saveRate: rate => rates.push(rate),
    ask: async (text) => {
      asked.push(text);
      return {
        outcome: 'answered',
        headline: '',
        statements: [],
        display: [
          { role: 'headline', text: 'Test headline.' },
          { role: 'source', text: 'Source: fixture.' },
        ],
      };
    },
    loadUpdates: async () => { feedReads++; return { cached, syncedAt: new Date(Date.now() - 18 * 60000).toISOString(), items: [
      {
        display: [{ role: 'headline', text: 'Public fixture.' }, { role: 'source', text: 'Fixture source.' }],
        claim: 'INEC moved the election',
        label: 'false',
        summary: 'No change was announced.',
        published_at: '2026-11-20T10:00:00Z',
        last_checked_at: '2026-11-29T09:00:00Z',
      },
      {
        display: [{ role: 'headline', text: 'Public fixture.' }, { role: 'source', text: 'Fixture source.' }],
        claim: 'PVC collection extended',
        label: 'true',
        summary: 'INEC extended collection.',
        published_at: '2026-11-21T10:00:00Z',
        last_checked_at: '2026-11-29T09:00:00Z',
      },
    ] }; },
    isOnline: () => online,
    lastSyncedAt: () => new Date(Date.now() - 90 * 60000).toISOString(),
    cue: (c) => cues.push(c),
    setTimer: (fn) => {
      timers.set(++timerId, fn);
      return timerId;
    },
    clearTimer: (id) => timers.delete(id),
  });

  let index = 0;
  const hear = (text, { isFinal = true, conf = confidence } = {}) => {
    const results = [];
    results[index] = Object.assign([{ transcript: text, confidence: conf }], { isFinal });
    rec.onresult({ resultIndex: index, results: { length: index + 1, ...results } });
    if (isFinal) index++;
  };
  const finishSpeaking = async () => {
    while (pendingSpeech) {
      const fn = pendingSpeech;
      pendingSpeech = null;
      fn();
      await new Promise((r) => setImmediate(r));
    }
  };
  const settle = () => new Promise((r) => setImmediate(r));
  return { engine, spoken, cues, asked, claims, rates, starts, feedReads: () => feedReads, hear, finishSpeaking, settle, rec: () => rec,
    end: () => pendingSpeech, failSpeech: () => speechError(),
    runTimers: () => { for (const fn of [...timers.values()]) fn(); },
  };
}

test('voice is refused when on-device recognition is unavailable (no cloud fallback)', async () => {
  const h = makeHarness({ available: 'unavailable' });
  await h.engine.init();
  assert.strictEqual(h.engine.getSnapshot().state, 'unsupported');
});

test('offers the one-time speech pack download, then becomes ready', async () => {
  const h = makeHarness({ available: 'downloadable' });
  await h.engine.init();
  assert.strictEqual(h.engine.getSnapshot().state, 'needs_download');
  assert.strictEqual(h.engine.getSnapshot().lang, 'en-GB');
  await h.engine.installLanguagePack();
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
});

test('wake word -> question -> read-back -> spoken answer -> follow-up', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  assert.strictEqual(h.engine.getSnapshot().state, 'sleeping');
  assert.ok(h.rec().processLocally, 'recognition must run on the device');

  h.hear('info trust', { isFinal: false });
  assert.strictEqual(h.engine.getSnapshot().state, 'listening');
  assert.deepStrictEqual(h.cues, ['listen', 'listen']);

  // Wake turns behave like the search-field mic: question-shaped speech asks which, then waits for yes.
  h.hear('when is the Anambra election');
  assert.strictEqual(h.engine.getSnapshot().state, 'choosing');
  await h.finishSpeaking();
  h.hear('question');
  assert.match(h.spoken.at(-1), /^You said: when is the Anambra election\. Should I answer it\?$/);
  await h.finishSpeaking();
  assert.deepStrictEqual(h.asked, [], 'never sent without a yes');
  h.hear('yes');
  await h.settle();
  await h.finishSpeaking();
  assert.deepEqual(h.asked, ['when is the Anambra election']);
  assert.ok(h.spoken.includes('Checking.'));
  assert.ok(h.spoken.includes('Test headline.'));
  assert.ok(h.spoken.includes('Source: fixture.'));
  assert.strictEqual(h.engine.getSnapshot().state, 'sleeping', 'resume opted-in wake mode');
});

test('user can interrupt (barge-in) and the assistant follows the new topic', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening();
  h.hear('what about Lagos');
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  h.end()(); // Complete only the read-back, leaving the answer in progress.
  await h.settle();
  assert.equal(h.engine.getSnapshot().state, 'speaking');
  const before = h.spoken.length;
  h.hear('actually how do I get my PVC', { isFinal: false });
  assert.strictEqual(h.engine.getSnapshot().state, 'listening');
  h.hear('actually how do I get my PVC');
  await h.settle();
  await h.finishSpeaking();
  assert.strictEqual(h.asked.at(-1), 'actually how do I get my PVC');
  assert.ok(h.spoken.length > before);
});

test('its own voice coming through the speaker does not interrupt it', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening();
  h.hear('when is the Anambra election');
  await h.settle();
  // Read-back ends, answer starts speaking.
  await h.finishSpeaking().catch(() => {});
  h.engine.startListening();
  h.hear('when is the Anambra election');
  await h.settle();
  const state = h.engine.getSnapshot().state;
  h.hear('when is the Anambra', { isFinal: false });
  assert.strictEqual(h.engine.getSnapshot().state, state);
});

test('"stop" while speaking stops at once', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening();
  h.hear('read updates');
  await h.settle();
  assert.strictEqual(h.engine.getSnapshot().state, 'speaking');
  h.hear('stop', { isFinal: false });
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
});

test('low-confidence transcript is confirmed before it is sent', async () => {
  const h = makeHarness({ confidence: 0.4 });
  await h.engine.init();
  h.engine.startListening();
  h.hear('when is the inamba election');
  await h.settle();
  assert.deepStrictEqual(h.asked, [], 'not sent before confirmation');
  assert.strictEqual(h.engine.getSnapshot().state, 'confirming');
  await h.finishSpeaking();
  h.runTimers();
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  h.hear('yes');
  await h.settle();
  assert.deepStrictEqual(h.asked, ['when is the inamba election']);
});

test('offline: questions are declined, saved updates are read with their age', async () => {
  const h = makeHarness({ online: false });
  await h.engine.init();
  h.engine.startListening();
  h.hear('when is the election in Kano');
  await h.settle();
  assert.deepStrictEqual(h.asked, []);
  assert.match(h.spoken[0], /offline/);
  await h.finishSpeaking();
  h.hear('read updates');
  await h.settle();
  await h.settle();
  const said = () => h.engine.getSnapshot().turns.map((t) => t.text).join(' ');
  assert.match(said(), /last synced 18 minutes ago/i);
  assert.match(said(), /Update 1 of 2/);
  await h.finishSpeaking();
  h.hear('next');
  await h.settle();
  assert.match(said(), /Update 2 of 2/);
});

test('regression: a question stays local until read-back finishes', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening();
  h.hear('Where can I check PVC collection?');
  await h.settle();
  assert.deepEqual(h.asked, []);
  assert.match(h.spoken.join(' '), /Where can I check PVC collection/);
  assert.doesNotMatch(h.spoken.join(' '), /Checking/i);
  await h.finishSpeaking();
  assert.deepEqual(h.asked, ['Where can I check PVC collection?']);
});

test('regression: a backend source line is spoken verbatim', () => {
  const line = 'Source: Fixture publisher, retrieved 12 May 2026.';
  assert.deepEqual(answerToSentences({ display: [{ role: 'source', text: { text: line, lang: 'en' } }] }), [line]);
});

test('regression: empty display never speaks a fallback headline', () => {
  assert.deepEqual(answerToSentences({ display: [], headline: 'Fallback fixture', statements: [] }),
    ["I couldn't get a checked answer for that. Please try again."]);
});

test('rejects a recogniser missing the native local processing property', async () => {
  const h = makeHarness({ local: false });
  await h.engine.init();
  h.engine.startListening();
  assert.equal(h.engine.getSnapshot().state, 'unsupported');
  assert.equal(h.rec().started, 0);
});

test('a malformed block rejects the entire display including earlier valid blocks', () => {
  const failure = ["I couldn't get a checked answer for that. Please try again."];
  for (const display of [undefined, {}, 'bad', [null], [{ role: 'source', text: '   ' }],
    [{ role: 'headline', text: 'Valid' }, { role: 'debug', text: 'Internal' }],
    [{ role: 'statement', text: { text: 42 } }]]) {
    assert.deepEqual(answerToSentences({ display, headline: 'Do not speak' }), failure);
  }
});

test('edits, spoken objections and failed speech cannot implicitly send a draft', async () => {
  for (const action of ['edit', 'no', 'stop', 'error', 'speechstart', 'correction']) {
    const h = makeHarness();
    await h.engine.init();
    h.engine.startListening();
    h.hear('Which polling unit?');
    const oldEnd = h.end();
    if (action === 'edit') h.engine.editQuestion('Where can I check PVC collection?');
    if (action === 'no' || action === 'stop') h.hear(action);
    if (action === 'error') h.failSpeech();
    if (action === 'speechstart') h.rec().onspeechstart();
    if (action === 'correction') h.hear('Which polling unit in Lagos?', { isFinal: false });
    oldEnd();
    await h.finishSpeaking();
    h.runTimers();
    assert.deepEqual(h.asked, [], action);
    if (action === 'edit') {
      h.engine.confirmQuestion();
      h.engine.confirmQuestion();
      assert.deepEqual(h.asked, ['Where can I check PVC collection?']);
    }
    if (action === 'correction') {
      h.hear('Which polling unit in Lagos?');
      await h.finishSpeaking();
      assert.deepEqual(h.asked, ['Which polling unit in Lagos?']);
    }
  }
});

test('stopping wake listening also cancels a queued recognition restart', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  const original = h.rec();
  original.onend();
  h.engine.stop();
  h.runTimers();
  assert.equal(h.rec(), original);
  assert.equal(original.started, 1);
  assert.equal(original.running, false);
  assert.equal(h.engine.getSnapshot().wakeEnabled, false);
  assert.equal(h.engine.getSnapshot().state, 'idle');
});

test('online cache fallback announces the feed timestamp for each navigation and replay', async () => {
  const h = makeHarness({ online: true, cached: true });
  await h.engine.init();
  h.engine.startListening();
  for (const command of ['read updates', 'next', 'previous', 'repeat']) {
    h.hear(command);
    await h.settle();
    assert.match(h.spoken.at(-1), /InfoTrust couldn't be reached.*Last synced 18 minutes ago/);
    await h.finishSpeaking();
  }
});

test('turn off voice closes the wake mic without a wake phrase', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  h.hear('turn off voice', { isFinal: false });
  assert.equal(h.engine.getSnapshot().state, 'idle');
  assert.equal(h.rec().running, false);
});

test('repeat during confirmation reads the draft again and waits for consent', async () => {
  const h = makeHarness({ confidence: 0.4 });
  await h.engine.init();
  h.engine.startListening();
  h.hear('Which polling unit?');
  await h.finishSpeaking();
  h.hear('repeat');
  assert.match(h.spoken.at(-1), /Which polling unit/);
  await h.finishSpeaking();
  h.runTimers();
  assert.deepEqual(h.asked, []);
  h.hear('send');
  assert.deepEqual(h.asked, ['Which polling unit?']);
});

test('hero claim uses Check claim exactly once after read-back, including a corrected draft', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening('claim');
  h.hear('PVC collection in Lagos');
  const obsolete = h.end();
  assert.deepEqual(h.claims, []);
  h.engine.editQuestion('PVC collection details');
  obsolete();
  assert.deepEqual(h.claims, []);
  h.hear('yes');
  h.engine.confirmQuestion();
  assert.deepEqual(h.claims, ['PVC collection details']);
  assert.deepEqual(h.asked, []);
});

test('ambiguous speech asks for its destination while explicit question and claim cues route directly', async () => {
  for (const [phrase, choice, expected] of [
    ['PVC collection', 'claim', 'PVC collection'],
    ['Check this claim: PVC collection', null, 'PVC collection'],
    ['Where can I check PVC collection?', null, 'Where can I check PVC collection?'],
  ]) {
    const h = makeHarness({ confidence: .4 });
    await h.engine.init();
    h.engine.startListening();
    h.hear(phrase);
    if (choice) {
      assert.equal(h.engine.getSnapshot().state, 'choosing');
      await h.finishSpeaking();
      h.hear(choice);
    }
    assert.equal(h.engine.getSnapshot().state, 'confirming');
    assert.deepEqual([...h.asked, ...h.claims], []);
    await h.finishSpeaking();
    h.hear('send');
    assert.deepEqual(phrase.startsWith('Where') ? h.asked : h.claims, [expected]);
  }
});

test('spoken stop ends the turn and preserves wake opt-in; turn off voice aborts capture', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  h.hear('Hey InfoTrust, check this claim: PVC collection');
  const late = h.end();
  h.hear('stop');
  late();
  assert.equal(h.engine.getSnapshot().state, 'sleeping');
  assert.equal(h.rec().running, true);
  assert.deepEqual(h.claims, []);
  h.hear('turn off voice');
  assert.equal(h.rec().running, false);
  assert.equal(h.engine.getSnapshot().wakeEnabled, false);
});

test('all six speed presets, spoken steps, and invalid settings', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening();
  h.hear('slower');
  for (let i = 0; i < 5; i++) h.hear('faster');
  h.engine.setRate(5);
  assert.deepEqual(h.rates, [.85, 1, 1.25, 1.5, 1.75, 2]);
  h.hear('Where can I check PVC collection?');
  assert.equal(h.starts.at(-1).rate, 2);
});

test('highlight tracks actual utterance start and rejects late callbacks after stop', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening('question');
  h.hear('Where can I check PVC collection?');
  h.end()();
  await h.settle();
  assert.equal(h.engine.getSnapshot().activeBlock, null);
  h.starts.at(-1).onStart();
  assert.equal(h.engine.getSnapshot().activeBlock, 0);
  h.end()();
  const source = h.starts.at(-1);
  source.onStart();
  assert.equal(h.engine.getSnapshot().activeBlock, 1);
  h.engine.stop(false);
  source.onStart();
  assert.equal(h.engine.getSnapshot().activeBlock, null);
  assert.equal(h.engine.getSnapshot().blocks[1].text, 'Source: fixture.');
});

test('mute, stop and pending read-back never send a claim implicitly', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening('claim');
  h.hear('PVC collection');
  const end = h.end();
  h.engine.setMuted(true);
  end();
  assert.deepEqual(h.claims, []);
  h.runTimers();
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  h.engine.confirmQuestion();
  assert.deepEqual(h.claims, ['PVC collection']);
});

test('cached public updates read exact display blocks and never narrate raw report fields', async () => {
  const h = makeHarness({ online: false });
  await h.engine.init();
  h.engine.startListening();
  h.hear('read updates');
  await h.finishSpeaking();
  await h.settle();
  await h.finishSpeaking();
  assert.ok(h.spoken.includes('Fixture source.'));
  assert.ok(h.cues.includes('saved'));
  assert.ok(!h.spoken.some(line => /Verdict|INEC moved/.test(line)));
});

test('replay of saved blocks keeps their source and age without another lookup', async () => {
  const h = makeHarness({ cached: true });
  await h.engine.init();
  h.engine.startListening();
  h.hear('read updates');
  await h.settle();
  await h.finishSpeaking();
  for (const sourcesOnly of [true, false]) {
    const start = h.spoken.length;
    h.engine.replay(sourcesOnly);
    await h.finishSpeaking();
    const replay = h.spoken.slice(start);
    assert.match(replay[0], /Last synced 18 minutes ago/);
    assert.ok(replay.includes('Fixture source.'));
    assert.equal(replay.includes('Public fixture.'), !sourcesOnly);
    assert.equal(h.feedReads(), 1);
  }
});

test('no-speech and no-match provide distinct bounded prompts and leave the mic available', async () => {
  for (const silence of [true, false]) {
    const h = makeHarness();
    await h.engine.init();
    h.engine.startListening();
    const miss = () => silence ? h.rec().onerror({ error: 'no-speech' }) : h.rec().onnomatch();
    miss();
    assert.match(h.spoken.at(-1), silence ? /didn’t hear/ : /make out/);
    await h.finishSpeaking();
    miss();
    assert.match(h.spoken.at(-1), /Type instead/);
    await h.finishSpeaking();
    miss();
    assert.equal(h.spoken.length, 2);
    assert.equal(h.engine.getSnapshot().state, 'listening');
  }
});

test('late QA completion cannot replace a stopped turn or a new draft', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening('claim');
  h.hear('PVC collection');
  h.engine.confirmQuestion();
  h.engine.stop(false);
  h.engine.startListening('question');
  h.hear('Where can I check PVC collection?');
  await h.settle();
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  assert.deepEqual(h.engine.getSnapshot().blocks, []);
  assert.deepEqual(h.claims, ['PVC collection']);
  assert.deepEqual(h.asked, []);
});

// --- search-field voice (owner redesign, 4 Dec 2026) -----------------------

test('visible status uses only the approved plain wording', () => {
  const allowed = new Set(Object.values(PLAIN_STATUS));
  const states = ['checking', 'unsupported', 'needs_download', 'downloading', 'idle', 'sleeping', 'listening', 'choosing', 'confirming', 'thinking', 'speaking'];
  for (const state of states) for (const micBlocked of [false, true]) for (const requested of [false, true])
    for (const declined of [false, true]) for (const justReady of [false, true]) {
      const text = visibleStatus({ state, micBlocked }, { requested, declined, justReady });
      assert.ok(text === null || allowed.has(text), `${state}: ${text}`);
      if (text) assert.doesNotMatch(text, /pack|MB|on-device|capabilit|mic (on|off)|wake/i);
    }
  assert.equal(visibleStatus({ state: 'listening', micBlocked: false }), 'Listening… say your claim');
  assert.equal(visibleStatus({ state: 'thinking', micBlocked: false }), 'Checking…');
  assert.equal(visibleStatus({ state: 'downloading', micBlocked: false }), 'Getting voice ready — you can type for now');
  assert.equal(visibleStatus({ state: 'idle', micBlocked: false }, { justReady: true }), 'Voice is ready');
  assert.equal(visibleStatus({ state: 'unsupported', micBlocked: false }, { requested: true }), "Voice isn't available on this phone — please type");
  assert.equal(visibleStatus({ state: 'idle', micBlocked: false }), null, 'nothing extra shows while voice is unused');
});

test('speech pack is requested once, never on metered links', () => {
  assert.equal(packPolicy({ declined: false, metered: false, onlineVoice: false }), 'install');
  assert.equal(packPolicy({ declined: false, metered: true, onlineVoice: true }), 'online');
  assert.equal(packPolicy({ declined: false, metered: true, onlineVoice: false }), 'type', 'no download on save-data or mobile data');
  assert.equal(packPolicy({ declined: true, metered: false, onlineVoice: false }), 'type');
  assert.equal(packPolicy({ declined: true, metered: false, onlineVoice: true }), 'online');
  assert.ok(isMetered({ saveData: true }));
  assert.ok(isMetered({ type: 'cellular' }));
  assert.ok(!isMetered({ type: 'wifi', saveData: false }));
  assert.ok(!isMetered(undefined));
});

test('a completed background install plays the rising cue; a declined one reports false', async () => {
  const ok = makeHarness({ available: 'downloadable' });
  await ok.engine.init();
  assert.equal(await ok.engine.installLanguagePack(), true);
  assert.deepEqual(ok.cues, ['listen']);
  assert.equal(ok.engine.getSnapshot().state, 'idle');
  const no = makeHarness({ available: 'downloadable', installs: false });
  await no.engine.init();
  assert.equal(await no.engine.installLanguagePack(), false);
  assert.equal(no.engine.getSnapshot().state, 'needs_download');
  assert.equal(await no.engine.installLanguagePack(), false);
});

test('the search field checks a claim by default and asks only for question-shaped speech', async () => {
  const h = makeHarness({ confidence: .4 });
  await h.engine.init();
  h.engine.startListening('claim', { field: true });
  h.hear('INEC postponed the Anambra election');
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  assert.equal(h.engine.getSnapshot().intent, 'claim');

  const q = makeHarness({ confidence: .4 });
  await q.engine.init();
  q.engine.startListening('claim', { field: true });
  q.hear('Did INEC postpone the Anambra election');
  assert.equal(q.engine.getSnapshot().state, 'choosing');
});

test('“check it” confirms the spoken claim, and the field turn rests after one answer', async () => {
  const h = makeHarness({ confidence: .4 });
  await h.engine.init();
  h.engine.startListening('claim', { field: true });
  h.hear('PVC collection was extended in Lagos');
  await h.finishSpeaking();
  assert.deepEqual(h.claims, []);
  h.hear('check it');
  assert.deepEqual(h.claims, ['PVC collection was extended in Lagos']);
  await h.settle();
  await h.finishSpeaking();
  assert.equal(h.engine.getSnapshot().state, 'idle', 'mic closes after the answer');
  assert.equal(h.cues.at(-1), 'done');
});

test('field read-back says “You said … Should I check it?” and never sends without a yes', async () => {
  const h = makeHarness({ confidence: .99 });
  await h.engine.init();
  h.engine.startListening('claim', { field: true });
  h.hear('PVC collection was extended in Lagos');
  assert.equal(h.spoken.at(-1), 'You said: PVC collection was extended in Lagos. Should I check it?');
  await h.finishSpeaking();
  h.runTimers();
  assert.deepEqual(h.claims, [], 'high confidence still waits for an explicit yes');
  h.hear('no');
  await h.finishSpeaking();
  assert.equal(h.engine.getSnapshot().state, 'listening');
  h.hear('PVC collection was extended in Kano');
  await h.finishSpeaking();
  h.engine.confirmQuestion();
  assert.deepEqual(h.claims, ['PVC collection was extended in Kano']);
});

test('CHECK CLAIM while listening reads the words back first; from the choice prompt it sends a claim', async () => {
  const h = makeHarness({ confidence: .4 });
  await h.engine.init();
  h.engine.startListening('claim', { field: true });
  h.hear('INEC moved the', { isFinal: false });
  h.engine.finishListening();
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  assert.deepEqual(h.claims, []);

  const c = makeHarness({ confidence: .4 });
  await c.engine.init();
  c.engine.startListening('claim', { field: true });
  c.hear('Did INEC move the election');
  assert.equal(c.engine.getSnapshot().state, 'choosing');
  c.engine.confirmQuestion();
  assert.deepEqual(c.claims, ['Did INEC move the election']);
});

test('the calm wave follows real speech, and only read updates marks the panel', async () => {
  const h = makeHarness({ confidence: .4 });
  await h.engine.init();
  h.engine.startListening('claim', { field: true });
  h.hear('PVC collection was extended');
  assert.equal(h.engine.getSnapshot().talking, true);
  await h.finishSpeaking();
  assert.equal(h.engine.getSnapshot().talking, false);
  assert.equal(h.engine.getSnapshot().updates, false);
  h.engine.stop(false);
  h.engine.startListening();
  h.hear('read updates');
  assert.equal(h.engine.getSnapshot().updates, true);
});

test('model scores wake a field turn once and keep a same-breath claim', async () => {
  let listener;
  const h = makeHarness({ listenForWake: (signal, score, fail) => { listener = { signal, score, fail }; } });
  await h.engine.init();
  assert.equal(listener, undefined);
  h.engine.setWakeEnabled(true);
  listener.score(0.9);
  h.hear('info trust', { isFinal: false });
  assert.equal(h.engine.getSnapshot().state, 'sleeping');
  for (const score of [0.9, 0.4, 0.99, 0.99]) listener.score(score);
  assert.equal(h.engine.getSnapshot().state, 'sleeping');
  listener.score(0.99);
  assert.ok(listener.signal.aborted);
  h.hear('info trust PVC collection extended');
  assert.equal(h.engine.getSnapshot().pendingQuestion, 'PVC collection extended');
  assert.deepEqual(h.claims, []);
  const previous = listener;
  h.engine.stop(false);
  previous.score(1);
  previous.fail();
  for (let i = 0; i < 4; i++) listener.score(1);
  assert.equal(h.engine.getSnapshot().state, 'sleeping');
  h.engine.startListening('claim', { field: true });
  assert.equal(h.engine.getSnapshot().state, 'listening');
  assert.ok(listener.signal.aborted);
});

test('failure restores transcript waking and disposal ignores late scores', async () => {
  let listener;
  const h = makeHarness({ listenForWake: (signal, score, fail) => { listener = { signal, score, fail }; } });
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  listener.score(0.01);
  listener.fail();
  assert.ok(listener.signal.aborted);
  h.hear('InfoTrust');
  assert.equal(h.engine.getSnapshot().state, 'listening');
  h.engine.stop(false);
  h.engine.dispose();
  assert.ok(listener.signal.aborted);
  listener.score(1);
  assert.equal(h.rec().running, false);
});

test('wake hands off once, Stop returns to wake, and quota fallback starts local Talk', async () => {
  let detector, host;
  let starts = 0;
  const h = makeHarness({
    listenForWake: (signal, score) => { detector = { signal, score }; },
    conversation: (signal, events) => { starts++; host = { signal, ...events }; },
  });
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  const wake = detector;
  for (let i = 0; i < 4; i++) wake.score(.95);
  assert.equal(starts, 1);
  assert.equal(wake.signal.aborted, true);
  assert.equal(h.rec().running, false);
  host.speaking(true);
  assert.equal(h.engine.getSnapshot().talking, true);
  h.engine.stop(false);
  assert.equal(host.signal.aborted, true);
  assert.equal(h.engine.getSnapshot().state, 'sleeping');
  host.speaking(true);
  assert.equal(h.engine.getSnapshot().talking, false);
  h.engine.startListening('claim', { field: true });
  host.fallback();
  assert.equal(starts, 2);
  assert.equal(h.engine.getSnapshot().state, 'listening');
  assert.equal(h.rec().running, true);
  h.engine.dispose();
});


test('foreground online voice works without a local pack and checks only after confirmation', async () => {
  const h = makeHarness({ local: false, browserVoice: true });
  await h.engine.init();
  assert.equal(h.engine.getSnapshot().state, 'unsupported');
  assert.equal(h.rec().running, false);
  assert.equal(h.engine.startOnlineField(), true);
  assert.equal(h.rec().running, true);
  h.hear('Polling opens at eight');
  await h.finishSpeaking();
  assert.equal(h.engine.getSnapshot().state, 'confirming');
  assert.deepEqual(h.claims, []);
  h.hear('yes');
  await h.settle();
  assert.deepEqual(h.claims, ['Polling opens at eight']);
  await h.finishSpeaking();
  assert.equal(h.rec().running, false);
  assert.equal(h.engine.getSnapshot().state, 'unsupported');
  assert.equal(h.engine.canStartOnlineField, true);
});

test('online mic stops before returning to local wake listening', async () => {
  const h = makeHarness({ browserVoice: true });
  await h.engine.init();
  h.engine.setWakeEnabled(true);
  const wake = h.rec();
  assert.equal(wake.processLocally, true);
  h.engine.startOnlineField();
  const foreground = h.rec();
  assert.equal(wake.running, false);
  assert.equal(foreground.processLocally, false);
  h.engine.stopOnlineField();
  assert.equal(foreground.running, false);
  assert.equal(h.rec().processLocally, true);
  assert.equal(h.engine.getSnapshot().state, 'sleeping');
  const offline = makeHarness({ browserVoice: true, online: false });
  await offline.engine.init();
  assert.equal(offline.engine.startOnlineField(), false);
});
