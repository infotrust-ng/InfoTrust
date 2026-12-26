import test from 'node:test';
import assert from 'node:assert';
import { VoiceSession, readLevel, stripWakePhrase, VOICE_UNAVAILABLE, NO_SPEECH, voiceFailureMessage, voiceFailureIsRetryable, conversationCommand, NOTHING_TO_REPEAT, STOPPED, WELCOME, GREETING, MAX_KEPT_AUDIO } from '../src/services/voiceSession.ts';
import { languageRequest, turnLanguage } from '../src/services/voiceLanguage.ts';
import { defaultApiClient } from '../src/services/api.ts';

const flush = async () => {
  for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0));
};

function fakeClock() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  return {
    now: () => now,
    setTimer: (fn, ms) => {
      const id = nextId++;
      timers.set(id, { at: now + ms, fn });
      return id;
    },
    clearTimer: (id) => timers.delete(id),
    async advance(ms) {
      const end = now + ms;
      for (let guard = 0; guard < 2000; guard++) {
        let pick = null;
        for (const entry of timers) {
          if (entry[1].at <= end && (!pick || entry[1].at < pick[1].at)) pick = entry;
        }
        if (!pick) break;
        timers.delete(pick[0]);
        now = pick[1].at;
        pick[1].fn();
        await flush();
      }
      now = end;
      await flush();
    },
  };
}

function analyser() {
  const state = { amplitude: 0 };
  return {
    state,
    level: {
      frequencyBinCount: 32,
      fftSize: 1024,
      getByteFrequencyData() {},
      getFloatTimeDomainData(array) {
        array.fill(state.amplitude);
      },
    },
  };
}

function harness(overrides = {}) {
  const clock = fakeClock();
  const mic = analyser();
  const calls = { transcribe: [], ask: [], synthesize: 0, play: 0 };
  let stopped = 0;
  const recorder = {
    level: mic.level,
    async start() {},
    async stop() {
      return { audio: new Blob(['x']), mimeType: 'audio/webm', durationMs: 900 };
    },
    cancel() {
      stopped += 1;
    },
  };
  const deps = {
    checkStatus: async () => ({ available: true, provider: 'elevenlabs', wake_phrase: 'hey infotrust' }),
    createRecorder: () => recorder,
    transcribe: async (recording, language) => {
      calls.transcribe.push({ language });
      return { transcript: overrides.transcript ?? 'Hey InfoTrust, when do polls open in Lagos?' };
    },
    ask: async (text, language) => {
      calls.ask.push({ text, language });
      return {
        outcome: 'answered',
        display: [{ role: 'headline', text: { text: 'Polls open at 8:30 am.' } }],
        speech: { text: 'Polls open at 8:30 am.', language: 'en', speech_token: 'v1.9999999999.sig' },
        sources: [{ publisher: 'INEC', url: 'https://inec.gov.ng/faq' }],
      };
    },
    synthesize: async () => {
      calls.synthesize += 1;
      return new Blob(['wav']);
    },
    play: () => {
      calls.play += 1;
      return { done: Promise.resolve(), stop() {}, level: null };
    },
    isOnline: () => true,
    cue: () => {},
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    now: clock.now,
    silenceMs: 600,
    noSpeechMs: 4000,
    maxTurnMs: 20000,
    vadIntervalMs: 100,
    calibrateFrames: 4,
    minRms: 0.02,
    resumeDelayMs: 200,
    ...overrides.deps,
  };
  const session = new VoiceSession(deps);
  return { session, clock, mic, calls, recorder, stoppedCount: () => stopped };
}

test('stripWakePhrase removes only a leading phrase', () => {
  assert.deepEqual(stripWakePhrase('Hey InfoTrust, when do polls open?', 'hey infotrust'), {
    text: 'when do polls open?',
    present: true,
  });
  assert.deepEqual(stripWakePhrase('when do polls open?', 'hey infotrust'), {
    text: 'when do polls open?',
    present: false,
  });
  // Mid-sentence use is part of the question, not a wake phrase.
  const mid = stripWakePhrase('did InfoTrust say the date?', 'hey infotrust');
  assert.equal(mid.present, false);
  assert.equal(stripWakePhrase('Hey InfoTrust', 'hey infotrust').text, '');
});

test('readLevel reads time-domain amplitude and clamps to 0..1', () => {
  const mic = analyser();
  mic.state.amplitude = 0;
  assert.equal(readLevel(mic.level), 0);
  mic.state.amplitude = 0.1;
  assert.ok(readLevel(mic.level) > 0.3 && readLevel(mic.level) <= 1);
  mic.state.amplitude = 5;
  assert.equal(readLevel(mic.level), 1);
  assert.equal(readLevel(null), 0);
});

test('a full hands-free turn: listen, strip the wake phrase, ask RAG, speak, listen again', async () => {
  const { session, clock, mic, calls } = harness();
  await session.init();
  assert.equal(session.getSnapshot().phase, 'idle');
  assert.equal(session.getSnapshot().wakePhrase, 'hey infotrust');

  void session.start();
  await flush();
  assert.equal(session.getSnapshot().phase, 'listening');

  // Ambient calibration, then speech for 400 ms, then silence.
  await clock.advance(500);
  mic.state.amplitude = 0.3;
  await clock.advance(400);
  mic.state.amplitude = 0;
  await clock.advance(900);

  assert.equal(calls.transcribe.length, 1);
  assert.equal(calls.ask.length, 1);
  assert.equal(calls.ask[0].text, 'when do polls open in Lagos?');
  assert.equal(calls.synthesize, 1);
  assert.equal(calls.play, 1);
  const snap = session.getSnapshot();
  assert.equal(snap.turns, 1);
  assert.equal(snap.answer, 'Polls open at 8:30 am.');
  assert.deepEqual(snap.sources, [{ publisher: 'INEC', url: 'https://inec.gov.ng/faq' }]);

  // The conversation resumes listening after the answer.
  await clock.advance(400);
  assert.equal(session.getSnapshot().phase, 'listening');
  session.dispose();
});

test('silence closes the microphone instead of holding it open', async () => {
  const { session, clock } = harness();
  await session.init();
  void session.start();
  await flush();
  await clock.advance(4500);
  const snap = session.getSnapshot();
  assert.equal(snap.phase, 'error');
  assert.equal(snap.message, NO_SPEECH);
  session.dispose();
});

test('unavailable status fails closed with the service message', async () => {
  const { session } = harness({
    deps: { checkStatus: async () => ({ available: false, message: 'Not configured here.' }) },
  });
  await session.init();
  assert.equal(session.getSnapshot().phase, 'unavailable');
  assert.equal(session.getSnapshot().message, 'Not configured here.');
});

test('microphone denial is a retryable error, not an unavailable service', async () => {
  const { session } = harness({
    deps: {
      createRecorder: () => ({
        async start() {
          const error = new Error('denied');
          error.name = 'NotAllowedError';
          throw error;
        },
        async stop() {
          throw new Error('no');
        },
        cancel() {},
        level: null,
      }),
    },
  });
  await session.init();
  void session.start();
  await flush();
  assert.equal(session.getSnapshot().phase, 'error');
  assert.match(session.getSnapshot().message, /blocked/i);
});

test('muting stops the session and does not listen again', async () => {
  const { session, clock } = harness();
  await session.init();
  void session.start();
  await flush();
  session.toggleMute();
  assert.equal(session.getSnapshot().muted, true);
  assert.equal(session.getSnapshot().phase, 'idle');
  await clock.advance(5000);
  assert.equal(session.getSnapshot().phase, 'idle');
});

test('a 404 voice status is reported as "not deployed", not as a network failure', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ error: { code: 'HTTP_ERROR', message: 'Not Found' }, request_id: 'x' }), {
      status: 404,
      headers: { 'content-type': 'application/json' },
    });
  try {
    const status = (await defaultApiClient.getVoiceStatus()).data;
    assert.equal(status.available, false);
    assert.equal(status.code, 'VOICE_NOT_DEPLOYED');
    assert.match(status.message, /does not include the voice service/);
  } finally {
    globalThis.fetch = original;
  }
});

test('a bare wake phrase re-opens listening without asking the RAG', async () => {
  const { session, clock, mic, calls } = harness({ transcript: 'Hey InfoTrust' });
  await session.init();
  void session.start();
  await flush();
  await clock.advance(500);
  mic.state.amplitude = 0.3;
  await clock.advance(300);
  mic.state.amplitude = 0;
  await clock.advance(900);
  assert.equal(calls.ask.length, 0);
  assert.equal(session.getSnapshot().phase, 'listening');
  session.dispose();
});

test('provider failure codes become citizen-facing messages, not the generic fallback', () => {
  assert.match(voiceFailureMessage('VOICE_FORBIDDEN'), /type your question/);
  assert.match(voiceFailureMessage('VOICE_RATE_LIMITED'), /busy/);
  assert.match(voiceFailureMessage('VOICE_PROVIDER_TIMEOUT'), /too long/);
  assert.equal(voiceFailureMessage(undefined), VOICE_UNAVAILABLE);
  // Citizens cannot change provider keys or plans: no vendor or account advice.
  for (const code of ['VOICE_FORBIDDEN', 'VOICE_NOT_CONFIGURED', 'VOICE_RATE_LIMITED', 'VOICE_PROVIDER_TIMEOUT']) {
    assert.doesNotMatch(voiceFailureMessage(code), /ElevenLabs|API key|\bkey\b|plan/i);
  }
});

test('only transient provider failures are offered as retryable', () => {
  assert.equal(voiceFailureIsRetryable('VOICE_RATE_LIMITED'), true);
  assert.equal(voiceFailureIsRetryable('VOICE_PROVIDER_TIMEOUT'), true);
  assert.equal(voiceFailureIsRetryable('VOICE_FORBIDDEN'), false);
  assert.equal(voiceFailureIsRetryable('VOICE_NOT_CONFIGURED'), false);
});

for (const [code, phase] of [['VOICE_FORBIDDEN', 'unavailable'], ['VOICE_RATE_LIMITED', 'error']]) {
  test(`a ${code} transcription failure ends the turn as ${phase}`, async () => {
    const failing = async () => {
      throw Object.assign(new Error('provider'), { code });
    };
    const { session, clock, mic, calls } = harness({ deps: { transcribe: failing } });
    await session.init();
    void session.start();
    await flush();
    mic.state.amplitude = 0.01;
    await clock.advance(500);
    mic.state.amplitude = 0.3;
    await clock.advance(400);
    mic.state.amplitude = 0;
    await clock.advance(900);

    const snap = session.getSnapshot();
    assert.equal(snap.phase, phase);
    assert.equal(snap.message, voiceFailureMessage(code));
    assert.equal(calls.ask.length, 0);
    session.dispose();
  });
}

test('the session never exposes the speech provider', async () => {
  const { session } = harness();
  await session.init();
  assert.equal('provider' in session.getSnapshot(), false);
  session.dispose();
});

// --- languages ------------------------------------------------------------------

const REPLIES = {
  greeting: { text: GREETING, language: 'en', speech_token: 'v1.1.en' },
  by_language: Object.fromEntries(['pcm', 'ha', 'yo', 'ig'].map((code) => [code, {
    greeting: { text: `greeting ${code}`, language: code, speech_token: `v1.1.${code}` },
    thanks: { text: `thanks ${code}`, language: code, speech_token: `v1.2.${code}` },
  }])),
};

/** A person says each line in turn; the service hears it in the given language. */
function multilingual(deps = {}) {
  const lines = [];
  const sent = { transcribe: [], ask: [], spoken: [] };
  const h = harness({ deps: {
    checkStatus: async () => ({ available: true, replies: REPLIES }),
    transcribe: async (_recording, language) => {
      sent.transcribe.push(language);
      const [transcript, heard] = lines.shift();
      return { transcript, language: heard };
    },
    ask: async (text, language) => {
      sent.ask.push(language);
      return {
        outcome: 'answered', original_language: language ?? 'yo',
        display: [{ role: 'statement', text: { text: 'Polls open at 8:30 am.' } }],
        speech: { text: `answer in ${language ?? 'yo'}`, language: language ?? 'yo', speech_token: 'v1.3.x' },
      };
    },
    synthesize: async (binding) => { sent.spoken.push(binding.text); return new Blob(['wav']); },
    ...deps,
  } });
  const speak = async (transcript, heard) => {
    lines.push([transcript, heard]);
    if (h.session.getSnapshot().phase !== 'listening') await h.session.start();
    h.mic.state.amplitude = 0.01;
    await h.clock.advance(500);
    h.mic.state.amplitude = 0.3;
    await h.clock.advance(400);
    h.mic.state.amplitude = 0;
    await h.clock.advance(1500);
  };
  return { ...h, sent, speak };
}

test('each question is answered in the language it was spoken in', async () => {
  const h = multilingual();
  await h.speak('Wetin time polling unit dey open?', 'pcm');
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha');
  await h.speak('Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?', 'yo');
  await h.speak('Kedu mgbe a na-emepe ebe ịtụ vootu?', 'ig');
  await h.speak('When do the polling units open?', 'en');
  assert.deepEqual(h.sent.transcribe, [null, null, null, null, null]);
  assert.deepEqual(h.sent.ask, ['pcm', 'ha', 'yo', 'ig', 'en']);
  assert.deepEqual(h.sent.spoken, ['pcm', 'ha', 'yo', 'ig', 'en'].map((code) => `answer in ${code}`));
  h.session.dispose();
});

test('a translated answer is shown with the English it came from', async () => {
  const h = multilingual();
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha');
  assert.equal(h.session.getSnapshot().answer, 'answer in ha\n\nEnglish: Polls open at 8:30 am.');
  h.session.dispose();
});

test('a language nobody could name is left to the API, and its answer sets the language', async () => {
  const h = multilingual();
  await h.speak('Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?', 'fr');
  assert.deepEqual([h.sent.ask, h.session.getSnapshot().language], [[null], 'yo']);
  h.session.dispose();
});

test('saying a language name greets in it and keeps to it', async () => {
  const h = multilingual();
  await h.speak('Speak Hausa, please.', 'en');
  assert.deepEqual([h.sent.spoken, h.sent.ask], [['greeting ha'], []]);
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'yo'); // misheard, but Hausa was chosen
  assert.deepEqual([h.sent.transcribe, h.sent.ask], [[null, 'ha'], ['ha']]);
  await h.speak('Na gode', 'ha');
  assert.equal(h.sent.spoken.at(-1), 'thanks ha');
  h.session.setLanguage(null);
  await h.speak('When do the polling units open?', 'en');
  assert.equal(h.sent.ask.at(-1), 'en');
  h.session.dispose();
});

test('language names are recognised, questions about them are not', () => {
  for (const [text, code] of [
    ['Yorùbá.', 'yo'], ['I want Igbo', 'ig'], ['Pidgin abeg', 'pcm'], ['Use English language please', 'en'],
    ['Do Igbo people vote in Kano?', null], ['constructor', null], ['', null],
  ]) assert.equal(languageRequest(text), code, text);
});

test('a one-word reply stays in the language of the conversation', () => {
  assert.equal(turnLanguage('Lagos', null, 'en', 'ig'), 'ig');
  assert.equal(turnLanguage('Wetin be PVC', null, 'pcm', 'en'), 'pcm');
  assert.equal(turnLanguage('Lagos', null, 'en', null), 'en');
});

test('the first tap introduces InfoTrust with the microphone closed, once', async () => {
  let open = false;
  const openWhilePlaying = [];
  const h = multilingual({
    introduce: true,
    play: () => { openWhilePlaying.push(open); return { done: Promise.resolve(), stop() {}, level: null }; },
  });
  h.recorder.start = async () => { open = true; };
  const cancel = h.recorder.cancel;
  h.recorder.cancel = () => { open = false; cancel(); };
  await h.session.start();
  assert.deepEqual([h.sent.spoken, openWhilePlaying], [[GREETING], [false]]);
  await h.clock.advance(500);
  assert.deepEqual([h.session.getSnapshot().phase, open], ['listening', true]);
  h.session.stop();
  await h.session.start();
  assert.equal(h.sent.spoken.length, 1);
  h.session.dispose();
});

// --- conversation memory ------------------------------------------------------

async function say(h, transcript) {
  h.says.next = transcript;
  if (h.session.getSnapshot().phase !== 'listening') {
    void h.session.start();
    await flush();
  }
  await h.clock.advance(500);
  h.mic.state.amplitude = 0.3;
  await h.clock.advance(400);
  h.mic.state.amplitude = 0;
  await h.clock.advance(700);
}

function conversation(answers = {}, deps = {}) {
  const says = { next: '' };
  const asked = [];
  const spoken = []; // words sent to the speech service
  const played = []; // words heard, fetched or kept
  const h = harness({
    deps: {
      transcribe: async () => ({ transcript: says.next }),
      ask: async (text, language, earlier) => {
        asked.push({ text, earlier });
        return {
          outcome: 'answered',
          display: [
            { role: 'statement', text: { text: `Answer to ${text}` } },
            { role: 'source', text: { text: 'Source: INEC, retrieved 18 December 2026.' } },
          ],
          speech: { text: `According to INEC, ${text}`, language: 'en', speech_token: 'v1.9999999999.sig' },
          sources: [],
          ...answers[text],
        };
      },
      synthesize: async (binding) => {
        spoken.push(binding.text);
        return Object.assign(new Blob(['wav']), { said: binding.text });
      },
      play: (audio) => {
        played.push(audio.said);
        return { done: Promise.resolve(), stop() {}, level: null };
      },
      ...deps,
    },
  });
  return { ...h, says, asked, spoken, played };
}

test('a follow-up is sent with the whole earlier questions, and the last three only', async () => {
  const h = conversation({
    'What about governorship?': { understood_as: 'When is the governorship election?' },
  });
  await h.session.init();
  await say(h, 'When is the presidential election?');
  await say(h, 'What about governorship?');
  await say(h, 'And in Lagos?');
  await say(h, 'Who can vote there?');
  await say(h, 'And when?');
  assert.deepEqual(h.asked[0].earlier, []);
  assert.deepEqual(h.asked[1].earlier, [{ question: 'When is the presidential election?', asked_back: null }]);
  assert.equal(h.asked[2].earlier[1].question, 'When is the governorship election?');
  assert.deepEqual(h.asked[4].earlier.map((item) => item.question), [
    'When is the governorship election?', 'And in Lagos?', 'Who can vote there?',
  ]);
  h.session.dispose();
});

test('a question back is remembered, and unusable turns are not', async () => {
  const h = conversation({
    'Who won the governorship election?': { outcome: 'needs_clarification', clarifications: [{ kind: 'location' }] },
    'What is the weather?': { outcome: 'out_of_scope' },
    'Is it open?': { outcome: 'unavailable' },
  });
  await h.session.init();
  await say(h, 'What is the weather?');
  await say(h, 'Is it open?');
  await say(h, 'Who won the governorship election?');
  await say(h, 'Kano');
  assert.deepEqual(h.asked[3].earlier, [{ question: 'Who won the governorship election?', asked_back: 'location' }]);
  h.session.dispose();
});

test('the screen keeps the source and date that the voice leaves out', async () => {
  const h = conversation();
  await h.session.init();
  await say(h, 'When do polls open?');
  assert.match(h.session.getSnapshot().answer, /retrieved 18 December 2026/);
  assert.deepEqual(h.spoken, ['According to INEC, When do polls open?']);
  h.session.dispose();
});

test('repeat, thanks and stop are handled without asking again', async () => {
  const h = conversation();
  await h.session.init();
  await say(h, 'Repeat that.');
  assert.equal(h.session.getSnapshot().message, NOTHING_TO_REPEAT);
  await h.clock.advance(2000);
  await say(h, 'When do polls open?');
  await say(h, 'Can you repeat that, please?');
  // Heard twice, but fetched once: the audio is kept for the repeat.
  assert.deepEqual(h.played, ['According to INEC, When do polls open?', 'According to INEC, When do polls open?']);
  assert.equal(h.spoken.length, 1);
  await say(h, 'Thank you!');
  assert.equal(h.session.getSnapshot().message, WELCOME);
  await h.clock.advance(2000);
  assert.equal(h.session.getSnapshot().phase, 'listening');
  await say(h, 'Stop.');
  assert.equal(h.session.getSnapshot().message, STOPPED);
  await h.clock.advance(20000);
  assert.equal(h.session.getSnapshot().phase, 'idle');
  assert.equal(h.asked.length, 1);
  h.session.dispose();
});

const THANKS = { text: WELCOME, language: 'en', speech_token: 'v1.9999999999.thanks' };

test('thank you is answered aloud, then listening continues and the answer can still be repeated', async () => {
  const h = conversation({}, { checkStatus: async () => ({ available: true, replies: { thanks: THANKS } }) });
  await h.session.init();
  await say(h, 'When do polls open?');
  await say(h, 'Thank you!');
  assert.equal(h.spoken.at(-1), WELCOME);
  await h.clock.advance(1000);
  assert.equal(h.session.getSnapshot().phase, 'listening');
  await say(h, 'Repeat that');
  assert.deepEqual(h.played, ['According to INEC, When do polls open?', WELCOME, 'According to INEC, When do polls open?']);
  assert.deepEqual(h.spoken, ['According to INEC, When do polls open?', WELCOME]);
  assert.equal(h.asked.length, 1);
  h.session.dispose();
});

test('if the reply to thank you cannot be spoken it is shown, not reported as an error', async () => {
  const h = conversation({}, {
    checkStatus: async () => ({ available: true, replies: { thanks: THANKS } }),
    synthesize: async () => { throw Object.assign(new Error('busy'), { code: 'VOICE_RATE_LIMITED' }); },
  });
  await h.session.init();
  await say(h, 'Thanks');
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message], ['idle', WELCOME]);
  await h.clock.advance(2000);
  assert.equal(h.session.getSnapshot().phase, 'listening');
  h.session.dispose();
});

test('closing voice while the reply to thank you is being fetched says nothing', async () => {
  let release;
  let calls = 0;
  const h = conversation({}, {
    checkStatus: () => (calls++ ? new Promise((resolve) => { release = resolve; }) : Promise.resolve({ available: true })),
  });
  await h.session.init();
  await say(h, 'Thank you');
  h.session.endConversation();
  release({ available: true, replies: { thanks: THANKS } });
  await h.clock.advance(3000);
  assert.deepEqual([h.spoken.length, h.session.getSnapshot().phase], [0, 'idle']);
  h.session.dispose();
});

const HELLO = { text: GREETING, language: 'en', speech_token: 'v1.9999999999.hello' };

test('waking InfoTrust says hello first, and the microphone opens only after it has played', async () => {
  let started = 0;
  const heardWhileRecording = [];
  const h = conversation({}, {
    checkStatus: async () => ({ available: true, replies: { greeting: HELLO, thanks: THANKS } }),
    play: () => {
      heardWhileRecording.push(started);
      return { done: Promise.resolve(), stop() {}, level: null };
    },
  });
  h.recorder.start = async () => { started += 1; };
  await h.session.greet();
  assert.deepEqual(h.spoken, [GREETING]);
  assert.deepEqual(heardWhileRecording, [0]);
  await h.clock.advance(1000);
  assert.deepEqual([h.session.getSnapshot().phase, started], ['listening', 1]);
  assert.equal(h.asked.length, 0);
  h.session.dispose();
});

test('if the greeting cannot be spoken its words are shown and InfoTrust still listens', async () => {
  for (const deps of [
    { checkStatus: async () => ({ available: true }) },
    {
      checkStatus: async () => ({ available: true, replies: { greeting: HELLO } }),
      synthesize: async () => { throw Object.assign(new Error('busy'), { code: 'VOICE_RATE_LIMITED' }); },
    },
  ]) {
    const h = conversation({}, deps);
    await h.session.greet();
    assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message], ['idle', GREETING]);
    await h.clock.advance(3000);
    assert.equal(h.session.getSnapshot().phase, 'listening');
    h.session.dispose();
  }
});

test('closing voice while the greeting is being fetched says nothing and opens no microphone', async () => {
  let release;
  let started = 0;
  const h = conversation({}, { checkStatus: () => new Promise((resolve) => { release = resolve; }) });
  h.recorder.start = async () => { started += 1; };
  const greeting = h.session.greet();
  h.session.endConversation();
  release({ available: true, replies: { greeting: HELLO } });
  await greeting;
  await h.clock.advance(3000);
  assert.deepEqual([h.spoken.length, started, h.session.getSnapshot().phase], [0, 0, 'idle']);
  h.session.dispose();
});

test('no greeting is spoken when voice is unavailable', async () => {
  const h = conversation({}, { checkStatus: async () => ({ available: false, code: 'VOICE_NOT_CONFIGURED' }) });
  await h.session.greet();
  await h.clock.advance(3000);
  assert.deepEqual([h.spoken.length, h.session.getSnapshot().phase], [0, 'unavailable']);
  h.session.dispose();
});

test('the greeting shown on screen is the one the API signs to be spoken', async () => {
  const { readFile } = await import('node:fs/promises');
  const source = await readFile(new URL('../../backend/app/services/voice.py', import.meta.url), 'utf8');
  assert.equal(source.match(/^GREETING_REPLY = "(.*)"$/m)?.[1], GREETING);
});

test('only a whole short phrase is a command', () => {
  for (const [text, command] of [
    ['Say that again', 'repeat'], ['Okay, thank you very much.', 'thanks'], ["That’s all, thanks.", 'stop'],
    ['When does voting stop?', null], ['Stop and search at polling units', null], ['Can I repeat my vote?', null],
    ['Thanks, and when is the election?', null],
  ]) assert.equal(conversationCommand(text), command, text);
});

test('closing voice forgets the conversation', async () => {
  const h = conversation();
  await h.session.init();
  await say(h, 'When do polls open?');
  h.session.endConversation();
  const snap = h.session.getSnapshot();
  assert.deepEqual([snap.answer, snap.transcript, snap.turns, snap.phase], ['', '', 0, 'idle']);
  await say(h, 'And when do they close?');
  assert.deepEqual(h.asked[1].earlier, []);
  h.session.dispose();
});

test('tapping the orb just before the microphone reopens starts one recording, not two', async () => {
  const h = conversation();
  let started = 0;
  h.recorder.start = async () => { started += 1; };
  await h.session.init();
  await say(h, 'Thank you');
  assert.equal(h.session.getSnapshot().phase, 'idle');
  void h.session.start();
  await h.clock.advance(3000);
  assert.equal(started, 2); // the first turn and the tap
  h.session.dispose();
});

test('the reply to thank you is fetched once, although its signature changes each time', async () => {
  let n = 0;
  const h = conversation({}, {
    checkStatus: async () => ({ available: true, replies: { thanks: { ...THANKS, speech_token: `v1.9999999999.t${n++}` } } }),
  });
  await h.session.init();
  await say(h, 'Thank you');
  await h.clock.advance(2000);
  await say(h, 'Thanks');
  assert.deepEqual([h.played, h.spoken], [[WELCOME, WELCOME], [WELCOME]]);
  h.session.dispose();
});

test('only the last few replies are kept, and closing voice forgets them', async () => {
  const h = conversation();
  await h.session.init();
  for (const question of ['One?', 'Two?', 'Three?', 'Four?', 'Five?']) await say(h, question);
  assert.equal(h.spoken.length, MAX_KEPT_AUDIO + 1);
  await say(h, 'Repeat that');
  assert.equal(h.spoken.length, MAX_KEPT_AUDIO + 1);
  h.session.endConversation();
  await say(h, 'Five?');
  assert.equal(h.spoken.length, MAX_KEPT_AUDIO + 2);
  h.session.dispose();
});

test('audio that could not be fetched is not kept', async () => {
  let fail = true;
  const h = conversation({}, {
    synthesize: async (binding) => {
      if (fail) throw Object.assign(new Error('busy'), { code: 'VOICE_RATE_LIMITED' });
      return Object.assign(new Blob(['wav']), { said: binding.text });
    },
  });
  await h.session.init();
  await say(h, 'When do polls open?');
  fail = false;
  await say(h, 'Repeat that');
  assert.deepEqual(h.played, ['According to INEC, When do polls open?']);
  h.session.dispose();
});

// Kept identical to WAKE_CASES in backend/tests/unit/test_elevenlabs_voice.py.
const WAKE_CASES = [
  ['Hey InfoTrust, when do polls open?', 'when do polls open?', true],
  ['Hey, InfoTrust. When do polls open?', 'When do polls open?', true],
  ['hey infotrust', '', true],
  ['Hey, InfoTrust.', '', true],
  ['InfoTrust', '', true],
  ['InfoTrust, who won?', 'who won?', true],
  ['Info Trust, who won?', 'who won?', true],
  ['Okay InfoTrust what is a PVC?', 'what is a PVC?', true],
  ['Hi, Info-Trust!', '', true],
  ['did InfoTrust say the date?', 'did InfoTrust say the date?', false],
  ['Hey, when do polls open?', 'Hey, when do polls open?', false],
  ['Information about voting', 'Information about voting', false],
  ['InfoTrustworthy sources', 'InfoTrustworthy sources', false],
];

test('the wake phrase is recognised however it is said or punctuated', () => {
  for (const [said, rest, present] of WAKE_CASES) {
    assert.deepEqual(stripWakePhrase(said, 'hey infotrust'), { text: rest, present }, said);
  }
});

test('a turn that is only the wake phrase listens again instead of asking', async () => {
  const h = conversation();
  await h.session.init();
  await say(h, 'Hey, InfoTrust.');
  assert.equal(h.asked.length, 0);
  assert.equal(h.session.getSnapshot().phase, 'listening');
  await say(h, 'InfoTrust, when do polls open?');
  assert.equal(h.asked[0].text, 'when do polls open?');
  h.session.dispose();
});
