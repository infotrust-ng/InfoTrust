import test from 'node:test';
import assert from 'node:assert';
import { VoiceSession, readLevel, stripWakePhrase, VOICE_UNAVAILABLE, NO_SPEECH, voiceFailureMessage, voiceFailureIsRetryable, VOICE_LANGUAGE } from '../src/services/voiceSession.ts';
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

test('turns are English and the session never exposes the speech provider', async () => {
  // The status response still names the provider (an operator field); the
  // citizen-facing session state must not carry it or any language choice.
  const { session, clock, mic, calls } = harness();
  await session.init();
  const ready = session.getSnapshot();
  assert.equal('provider' in ready, false);
  assert.equal('language' in ready, false);
  assert.equal(typeof session.setLanguage, 'undefined');

  void session.start();
  await flush();
  mic.state.amplitude = 0.01;
  await clock.advance(500);
  mic.state.amplitude = 0.3;
  await clock.advance(400);
  mic.state.amplitude = 0;
  await clock.advance(900);

  assert.equal(VOICE_LANGUAGE, 'en');
  assert.deepEqual(calls.transcribe.map((c) => c.language), ['en']);
  assert.deepEqual(calls.ask.map((c) => c.language), ['en']);
  session.dispose();
});
