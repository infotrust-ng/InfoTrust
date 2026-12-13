import test from 'node:test';
import assert from 'node:assert';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
// Node 22.18+ runs this TypeScript file directly (type stripping).
import {
  MIC_BLOCKED_MESSAGE,
  MIC_FAILED_MESSAGE,
  VOICE_LANGUAGES,
  VOICE_UNAVAILABLE_MESSAGE,
  VoiceAssistant,
  answerText,
  isVoiceServiceFailure,
} from '../src/services/voiceAssistant.ts';

const tick = () => new Promise((r) => setTimeout(r, 0));
const flush = async () => {
  for (let i = 0; i < 6; i++) await tick();
};

class ApiErr extends Error {
  constructor(code, statusCode) {
    super(code);
    this.code = code;
    this.statusCode = statusCode;
  }
}

const BINDING = { text: 'Polls open at 8:30 am. Source: INEC.', language: 'en', speech_token: 'v1.9999999999.sig' };
const ANSWER = {
  outcome: 'answered',
  display: [{ role: 'headline', text: { text: 'Polls open at 8:30 am.' } }],
  speech: BINDING,
};

function harness({
  available = true,
  online = true,
  transcript = 'When do polls open in Lagos?',
  transcribeError = null,
  askResult = ANSWER,
  speakError = null,
  micBlocked = false,
} = {}) {
  const calls = { transcribe: [], ask: [], synthesize: [], play: [], status: 0, cues: [] };
  const state = { online };
  let endPlayback;
  const deps = {
    checkStatus: async () => {
      calls.status++;
      return { available };
    },
    createRecorder: () => ({
      start: async () => {
        if (micBlocked) throw Object.assign(new Error('Permission denied'), { name: 'NotAllowedError' });
      },
      stop: async () => ({ audio: { size: 1234 }, mimeType: 'audio/webm;codecs=opus', durationMs: 2100 }),
      cancel: () => {},
    }),
    transcribe: async (rec, language) => {
      calls.transcribe.push({ rec, language });
      if (transcribeError) throw transcribeError;
      return { transcript };
    },
    ask: async (text, language) => {
      calls.ask.push({ text, language });
      return askResult;
    },
    synthesize: async (binding) => {
      calls.synthesize.push(binding);
      if (speakError) throw speakError;
      return { size: 10 };
    },
    play: (audio) => {
      calls.play.push(audio);
      return { done: new Promise((r) => (endPlayback = r)), stop: () => endPlayback?.() };
    },
    isOnline: () => state.online,
    cue: (c) => calls.cues.push(c),
    setTimer: () => 1,
    clearTimer: () => {},
  };
  const engine = new VoiceAssistant(deps);
  return { engine, calls, state, finishPlayback: () => endPlayback?.() };
}

test('unavailable service: clear online-only message, no recording possible', async () => {
  const { engine, calls } = harness({ available: false });
  await engine.init();
  const snap = engine.getSnapshot();
  assert.strictEqual(snap.state, 'unavailable');
  assert.strictEqual(snap.message, VOICE_UNAVAILABLE_MESSAGE);
  assert.strictEqual(VOICE_UNAVAILABLE_MESSAGE, 'Voice is unavailable — online service required.');
  await engine.startRecording();
  assert.strictEqual(engine.getSnapshot().state, 'unavailable');
  assert.strictEqual(calls.transcribe.length, 0);
});

test('offline device: voice unavailable without contacting the service', async () => {
  const { engine, calls } = harness({ online: false });
  await engine.init();
  assert.strictEqual(engine.getSnapshot().state, 'unavailable');
  assert.strictEqual(calls.status, 0);
});

test('status check failure (network) is unavailable, and retry recovers', async () => {
  const h = harness();
  h.engine.deps.checkStatus = async () => {
    throw new ApiErr('NETWORK_ERROR', 0);
  };
  await h.engine.init();
  assert.strictEqual(h.engine.getSnapshot().state, 'unavailable');
  h.engine.deps.checkStatus = async () => ({ available: true });
  await h.engine.retry();
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
});

test('record -> online transcript -> user confirms -> grounded QA -> speaks exact bound answer', async () => {
  const { engine, calls, finishPlayback } = harness();
  await engine.init();
  engine.setLanguage('yo');
  await engine.startRecording();
  assert.strictEqual(engine.getSnapshot().state, 'recording');
  await engine.stopRecording();
  assert.strictEqual(calls.transcribe.length, 1);
  assert.strictEqual(calls.transcribe[0].language, 'yo');
  assert.strictEqual(calls.transcribe[0].rec.mimeType, 'audio/webm;codecs=opus');
  // The transcript is never sent on its own: it waits for confirmation.
  assert.strictEqual(engine.getSnapshot().state, 'confirming');
  assert.strictEqual(engine.getSnapshot().draft, 'When do polls open in Lagos?');
  assert.strictEqual(calls.ask.length, 0);

  const done = engine.confirm('When do polls open in Lagos State?');
  await flush();
  assert.deepStrictEqual(calls.ask, [{ text: 'When do polls open in Lagos State?', language: 'yo' }]);
  assert.deepStrictEqual(calls.synthesize, [BINDING]);
  assert.strictEqual(engine.getSnapshot().state, 'speaking');
  finishPlayback();
  await done;
  const snap = engine.getSnapshot();
  assert.strictEqual(snap.state, 'idle');
  assert.deepStrictEqual(
    snap.turns.map((t) => [t.role, t.text]),
    [
      ['user', 'When do polls open in Lagos State?'],
      ['assistant', BINDING.text],
    ]
  );
});

test('transcription provider failure -> unavailable, nothing is asked', async () => {
  const { engine, calls } = harness({ transcribeError: new ApiErr('VOICE_PROVIDER_ERROR', 503) });
  await engine.init();
  await engine.startRecording();
  await engine.stopRecording();
  assert.strictEqual(engine.getSnapshot().state, 'unavailable');
  assert.strictEqual(engine.getSnapshot().message, VOICE_UNAVAILABLE_MESSAGE);
  assert.strictEqual(calls.ask.length, 0);
});

test('rejected recording (4xx) is a retryable message, not an outage', async () => {
  const { engine } = harness({ transcribeError: new ApiErr('AUDIO_TOO_LONG', 413) });
  await engine.init();
  await engine.startRecording();
  await engine.stopRecording();
  assert.strictEqual(engine.getSnapshot().state, 'idle');
  assert.notStrictEqual(engine.getSnapshot().message, VOICE_UNAVAILABLE_MESSAGE);
});

test('speech failure -> unavailable, but the validated answer text stays visible', async () => {
  const { engine, calls } = harness({ speakError: new ApiErr('VOICE_PROVIDER_TIMEOUT', 503) });
  await engine.init();
  await engine.startRecording();
  await engine.stopRecording();
  await engine.confirm();
  assert.strictEqual(engine.getSnapshot().state, 'unavailable');
  assert.strictEqual(calls.play.length, 0);
  assert.strictEqual(engine.getSnapshot().turns.at(-1).text, BINDING.text);
});

test('answer without a speech binding is shown as text only; nothing is synthesized', async () => {
  const { engine, calls } = harness({
    askResult: { outcome: 'insufficient_evidence', display: [{ role: 'headline', text: 'No official record found.' }], speech: null },
  });
  await engine.init();
  await engine.startRecording();
  await engine.stopRecording();
  await engine.confirm();
  assert.strictEqual(calls.synthesize.length, 0);
  assert.strictEqual(engine.getSnapshot().state, 'idle');
  assert.strictEqual(engine.getSnapshot().turns.at(-1).text, 'No official record found.');
});

test('going offline before speaking makes voice unavailable', async () => {
  const h = harness();
  await h.engine.init();
  await h.engine.startRecording();
  await h.engine.stopRecording();
  h.state.online = false;
  await h.engine.confirm();
  assert.strictEqual(h.engine.getSnapshot().state, 'unavailable');
  assert.strictEqual(h.calls.synthesize.length, 0);
});

test('discard drops the transcript; stop ends playback', async () => {
  const h = harness();
  await h.engine.init();
  await h.engine.startRecording();
  await h.engine.stopRecording();
  h.engine.discard();
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
  assert.strictEqual(h.calls.ask.length, 0);

  await h.engine.startRecording();
  await h.engine.stopRecording();
  const done = h.engine.confirm();
  await flush();
  assert.strictEqual(h.engine.getSnapshot().state, 'speaking');
  h.engine.stop();
  await done;
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
});

test('blocked microphone gives a clear message', async () => {
  const { engine } = harness({ micBlocked: true });
  await engine.init();
  await engine.startRecording();
  assert.strictEqual(engine.getSnapshot().state, 'idle');
  assert.match(engine.getSnapshot().message, /Microphone access is blocked/);
});

test('permission prompt is its own state, can be cancelled, and ignores a second press', async () => {
  let grant;
  let starts = 0;
  let cancelled = 0;
  const h = harness();
  h.engine.deps.createRecorder = () => ({
    start: () => {
      starts++;
      return new Promise((r) => (grant = r));
    },
    stop: async () => ({ audio: { size: 1 }, mimeType: 'audio/webm', durationMs: 900 }),
    cancel: () => cancelled++,
  });
  await h.engine.init();
  const pending = h.engine.startRecording();
  assert.strictEqual(h.engine.getSnapshot().state, 'requesting');
  await h.engine.startRecording(); // second press while the prompt is open
  assert.strictEqual(starts, 1);
  h.engine.stop();
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
  grant();
  await pending;
  // Permission arrived after Stop: the stream is released, not recorded.
  assert.strictEqual(cancelled, 1);
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
});

test('blocked microphone uses the shared message the waveform shows as an error', async () => {
  const { engine } = harness({ micBlocked: true });
  await engine.init();
  await engine.startRecording();
  assert.strictEqual(engine.getSnapshot().message, MIC_BLOCKED_MESSAGE);
});

test('a recorder that fails after permission is released and not reported as blocked', async () => {
  let cancelled = 0;
  const h = harness();
  h.engine.deps.createRecorder = () => ({
    start: async () => {
      throw Object.assign(new Error('unsupported'), { name: 'NotSupportedError' });
    },
    stop: async () => ({ audio: { size: 1 }, mimeType: 'audio/webm', durationMs: 900 }),
    cancel: () => cancelled++,
  });
  await h.engine.init();
  await h.engine.startRecording();
  assert.strictEqual(cancelled, 1);
  assert.strictEqual(h.engine.getSnapshot().state, 'idle');
  assert.strictEqual(h.engine.getSnapshot().message, MIC_FAILED_MESSAGE);
  assert.notStrictEqual(h.engine.getSnapshot().message, MIC_BLOCKED_MESSAGE);
});

test('a refused permission still says the microphone is blocked and releases the recorder', async () => {
  let cancelled = 0;
  const h = harness();
  h.engine.deps.createRecorder = () => ({
    start: async () => {
      throw Object.assign(new Error('denied'), { name: 'NotAllowedError' });
    },
    stop: async () => ({ audio: { size: 1 }, mimeType: 'audio/webm', durationMs: 900 }),
    cancel: () => cancelled++,
  });
  await h.engine.init();
  await h.engine.startRecording();
  assert.strictEqual(cancelled, 1);
  assert.strictEqual(h.engine.getSnapshot().message, MIC_BLOCKED_MESSAGE);
});

test('level source: microphone while recording, answer audio while speaking, none otherwise', async () => {
  const micLevel = { frequencyBinCount: 512, getByteFrequencyData() {} };
  const answerLevel = { frequencyBinCount: 512, getByteFrequencyData() {} };
  let endPlayback;
  const h = harness();
  h.engine.deps.createRecorder = () => ({
    start: async () => {},
    stop: async () => ({ audio: { size: 1 }, mimeType: 'audio/webm', durationMs: 900 }),
    cancel: () => {},
    level: micLevel,
  });
  h.engine.deps.play = () => ({ done: new Promise((r) => (endPlayback = r)), stop: () => endPlayback(), level: answerLevel });
  await h.engine.init();
  assert.strictEqual(h.engine.levelSource(), null);
  await h.engine.startRecording();
  assert.strictEqual(h.engine.levelSource(), micLevel);
  await h.engine.stopRecording();
  assert.strictEqual(h.engine.levelSource(), null); // recording stopped: the waveform stops responding
  const done = h.engine.confirm();
  await flush();
  assert.strictEqual(h.engine.getSnapshot().state, 'speaking');
  assert.strictEqual(h.engine.levelSource(), answerLevel);
  endPlayback();
  await done;
  assert.strictEqual(h.engine.levelSource(), null);
});

test('helpers: service-failure classification and answer text', () => {
  assert.ok(isVoiceServiceFailure({ code: 'VOICE_NOT_CONFIGURED', statusCode: 503 }));
  assert.ok(isVoiceServiceFailure({ code: 'NETWORK_ERROR', statusCode: 0 }));
  assert.ok(isVoiceServiceFailure({ code: 'API_ERROR', statusCode: 502 }));
  assert.ok(!isVoiceServiceFailure({ code: 'UNSUPPORTED_AUDIO_TYPE', statusCode: 415 }));
  assert.strictEqual(answerText(ANSWER), BINDING.text);
  assert.strictEqual(answerText({ outcome: 'x', display: [{ role: 'headline', text: 'A.' }, { role: 'source', text: { text: 'B.' } }] }), 'A. B.');
});

// --- no offline / browser speech anywhere in the shipped app ----------------------

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

test('no browser speech synthesis/recognition or offline speech packs in src/ or public/', () => {
  const banned = /speechSynthesis|SpeechSynthesisUtterance|SpeechRecognition|webkitSpeechRecognition|processLocally|speech ?pack|installLanguagePack|vosk|whisper|sherpa|piper|wake ?word/i;
  const root = fileURLToPath(new URL('..', import.meta.url));
  const offenders = [...files(join(root, 'src')), ...files(join(root, 'public'))]
    .filter((f) => /\.(tsx?|jsx?|mjs|json|html)$/.test(f))
    .filter((f) => banned.test(readFileSync(f, 'utf8')));
  assert.deepStrictEqual(offenders, []);
});


test('owner language policy: Hausa and Igbo voice unsupported, Pidgin and Yoruba experimental', async () => {
  const tier = Object.fromEntries(VOICE_LANGUAGES.map((l) => [l.code, l.support]));
  assert.deepStrictEqual(tier, { en: 'supported', pcm: 'experimental', yo: 'experimental', ha: 'unsupported', ig: 'unsupported' });
  const { engine } = harness();
  await engine.init();
  for (const code of ['ha', 'ig']) {
    engine.setLanguage(code);
    assert.notStrictEqual(engine.getSnapshot().language, code);
  }
});
