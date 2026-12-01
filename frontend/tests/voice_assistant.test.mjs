import test from 'node:test';
import assert from 'node:assert';
// Node 22.18+ runs this TypeScript file directly (type stripping).
import {
  VoiceAssistant,
  answerToSentences,
  isLikelyEcho,
  matchWakePhrase,
  parseCommand,
} from '../src/services/voiceAssistant.ts';

// --- wake word -------------------------------------------------------------

test('wake word accepts accented spellings of "InfoTrust" and "Info"', () => {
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
    'Oya info trust',
    'ok info',
    'info',
    'Infor',
    'abeg info trust',
  ];
  for (const h of heard) assert.ok(matchWakePhrase(h).matched, `should wake on "${h}"`);
});

test('wake word keeps a question said in the same breath', () => {
  assert.strictEqual(
    matchWakePhrase('Info Trust when is the Anambra election').remainder,
    'when is the anambra election'.replace('anambra', 'Anambra')
  );
  assert.strictEqual(matchWakePhrase('hey info, read updates').remainder, 'read updates');
  assert.strictEqual(matchWakePhrase('InfoTrust, is BVAS used in Kano?').remainder, 'is BVAS used in Kano?');
});

test('wake word ignores ordinary speech', () => {
  const heard = [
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
      { role: 'headline', text: 'The election is on 6 November 2027' },
      { role: 'statement', text: { text: 'INEC published the timetable. Collection of PVCs ends earlier.' } },
      { role: 'source', text: 'INEC, published 3 November 2026' },
    ],
  });
  assert.deepStrictEqual(sentences, [
    'The election is on 6 November 2027.',
    'INEC published the timetable.',
    'Collection of PVCs ends earlier.',
    'Source: INEC, published 3 November 2026.',
  ]);
});

// --- engine with a fake microphone and speaker ------------------------------

function makeHarness({ online = true, available = 'available', confidence = 0.95 } = {}) {
  const spoken = [];
  const cues = [];
  const asked = [];
  let pendingSpeech = null;
  const timers = [];
  let rec = null;

  class FakeRecognition {
    constructor() {
      rec = this;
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
    recognitionStatic: {
      available: async ({ langs }) => (langs[0] === 'en-NG' ? 'unavailable' : available),
      install: async () => true,
    },
    speak: (text, _lang, onEnd) => {
      spoken.push(text);
      pendingSpeech = onEnd;
    },
    cancelSpeech: () => {
      pendingSpeech = null;
    },
    ask: async (text) => {
      asked.push(text);
      return {
        outcome: 'answered',
        headline: '',
        statements: [],
        display: [
          { role: 'headline', text: 'The Anambra governorship election is on 6 November 2027' },
          { role: 'source', text: 'INEC timetable' },
        ],
      };
    },
    loadUpdates: async () => [
      {
        claim: 'INEC moved the election',
        label: 'false',
        summary: 'No change was announced.',
        published_at: '2026-11-20T10:00:00Z',
        last_checked_at: '2026-11-29T09:00:00Z',
      },
      {
        claim: 'PVC collection extended',
        label: 'true',
        summary: 'INEC extended collection.',
        published_at: '2026-11-21T10:00:00Z',
        last_checked_at: '2026-11-29T09:00:00Z',
      },
    ],
    isOnline: () => online,
    lastSyncedAt: () => new Date(Date.now() - 18 * 60000).toISOString(),
    cue: (c) => cues.push(c),
    setTimer: (fn) => {
      timers.push(fn);
      return timers.length;
    },
    clearTimer: () => {},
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
  return { engine, spoken, cues, asked, hear, finishSpeaking, settle, rec: () => rec };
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
  assert.deepStrictEqual(h.cues, ['wake']);

  h.hear('when is the Anambra election');
  await h.settle();
  assert.deepStrictEqual(h.asked, ['when is the Anambra election']);
  assert.strictEqual(h.spoken[0], 'Checking: when is the Anambra election');

  await h.finishSpeaking();
  assert.ok(h.spoken.includes('The Anambra governorship election is on 6 November 2027.'));
  assert.ok(h.spoken.includes('Source: INEC timetable.'));
  assert.strictEqual(h.engine.getSnapshot().state, 'listening', 'follow-up without the wake word');
});

test('user can interrupt (barge-in) and the assistant follows the new topic', async () => {
  const h = makeHarness();
  await h.engine.init();
  h.engine.startListening();
  h.hear('when is the Anambra election');
  await h.settle();
  await h.finishSpeaking(); // finish read-back only partially: answer starts
  h.engine.startListening();
  h.hear('what about Lagos');
  await h.settle();
  // Speaking the read-back for the new question:
  assert.strictEqual(h.engine.getSnapshot().state, 'thinking');

  // Now interrupt mid-answer with a different question.
  await h.finishSpeaking();
  const before = h.spoken.length;
  h.hear('actually how do I get my PVC', { isFinal: false });
  assert.strictEqual(h.engine.getSnapshot().state, 'listening');
  h.hear('actually how do I get my PVC');
  await h.settle();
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
  h.hear('checking when is the Anambra', { isFinal: false });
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
  assert.match(said(), /last synced 18 minutes ago/);
  assert.match(said(), /Update 1 of 2/);
  await h.finishSpeaking();
  h.hear('next');
  await h.settle();
  assert.match(said(), /Update 2 of 2/);
});
