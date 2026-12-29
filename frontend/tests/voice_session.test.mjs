import { readFileSync } from 'node:fs';
import test from 'node:test';
import assert from 'node:assert';
import {
  VoiceSession, shownAnswer, stripWakePhrase, VOICE_UNAVAILABLE, TEXT_ONLY, NOBODY_SPOKE, NO_SPEECH, NOT_CAUGHT, MIC_FAILED, voiceFailureMessage,
  voiceFailureIsRetryable, NOTHING_TO_REPEAT, STOPPED, WELCOME, GREETING, WHICH_LANGUAGE, LANGUAGES_OFFERED, MAX_KEPT_AUDIO, SAY_AGAIN,
  OFFER_TYPING, YES_OR_NO,
} from '../src/services/voiceSession.ts';
import { onlyHumming, conversationCommand, isOwnVoice, onlyNodding, withoutInterjection, withoutOwnWords, yesOrNo } from '../src/services/voiceCommands.ts';
import { SpeechDetector } from '../src/services/speechDetector.ts';
import { asksWhichLanguages, languageRequest, languagesNamed, turnLanguage, unclearRequest } from '../src/services/voiceLanguage.ts';
import { defaultApiClient } from '../src/services/api.ts';
import { cough, FRAME, mmhmm, random, speech, voicedCough, word } from './support/soundLab.mjs';
import { fakePhone, settle } from './support/fakePhone.mjs';

const ANSWER_MS = 700;

/** A session on a fake phone. The person's words are real (synthetic) sound; what the
    service hears in them is `transcript`. */
function harness(overrides = {}) {
  const rnd = random(overrides.seed ?? 1);
  const phone = fakePhone({ random: rnd, ...overrides.phone });
  const calls = { transcribe: [], ask: [], synthesize: 0, play: 0 };
  const deps = {
    checkStatus: async () => ({ available: true, provider: 'elevenlabs', wake_phrase: 'hey infotrust' }),
    createMic: phone.createMic,
    transcribe: async (recording) => {
      calls.transcribe.push(recording);
      return { transcript: overrides.transcript ?? 'Hey InfoTrust, when do polls open in Lagos?', language: 'en' };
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
      return phone.play(speech(rnd, overrides.answerMs ?? ANSWER_MS, -20));
    },
    isOnline: () => true,
    cue: () => {},
    setTimer: phone.setTimer,
    clearTimer: phone.clearTimer,
    noSpeechMs: 4000,
    ...overrides.deps,
  };
  const session = new VoiceSession(deps);
  /** Open the conversation if need be, and say something that lasts `ms`. */
  const talk = async (ms = 800) => {
    if (!phone.micOpen) {
      await session.start();
      await phone.advance(100);
    }
    await phone.until(() => session.getSnapshot().phase === 'listening', 5000);
    phone.sound(speech(rnd, ms, -22, { name: 'slt_high', rate: 1 }, 'abeg_wait'));
    await phone.advance(ms);
    await phone.until(() => session.getSnapshot().phase !== 'listening', 3000);
    await settle();
  };
  /** The same, and wait until InfoTrust has finished with it. */
  const turn = async (ms) => {
    await talk(ms);
    await phone.until(() => !['thinking', 'speaking'].includes(session.getSnapshot().phase), 10000);
  };
  return { session, phone, calls, rnd, talk, turn };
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

test('a full hands-free turn: listen, strip the wake phrase, ask RAG, speak, listen again', async () => {
  const { session, phone, calls, talk } = harness();
  await session.init();
  assert.equal(session.getSnapshot().phase, 'idle');
  assert.equal(session.getSnapshot().wakePhrase, 'hey infotrust');
  await talk();
  await phone.until(() => session.getSnapshot().phase === 'speaking');

  assert.equal(calls.transcribe.length, 1);
  assert.equal(calls.transcribe[0].mimeType, 'audio/wav');
  assert.equal(calls.ask.length, 1);
  assert.equal(calls.ask[0].text, 'when do polls open in Lagos?');
  assert.equal(calls.synthesize, 1);
  assert.equal(calls.play, 1);
  const snap = session.getSnapshot();
  assert.equal(snap.turns, 1);
  assert.equal(snap.answer, 'Polls open at 8:30 am.');
  assert.deepEqual(snap.sources, [{ publisher: 'INEC', url: 'https://inec.gov.ng/faq' }]);

  // The conversation resumes listening after the answer.
  await phone.advance(ANSWER_MS + 100);
  assert.equal(session.getSnapshot().phase, 'listening');
  assert.equal(phone.opened, 1);
  session.dispose();
  assert.equal(phone.micOpen, false);
});

test('silence closes the microphone instead of holding it open', async () => {
  const { session, phone, calls } = harness();
  await session.init();
  await session.start();
  await phone.advance(4500);
  const snap = session.getSnapshot();
  assert.equal(snap.phase, 'error');
  assert.equal(snap.message, NO_SPEECH);
  assert.deepEqual([phone.micOpen, calls.transcribe.length], [false, 0]);
  session.dispose();
});

test('after 20 seconds of silence the microphone closes, and one tap goes on with the same conversation', async () => {
  const h = multilingual({ noSpeechMs: undefined });
  const mic = () => [h.phone.micOpen, h.session.getSnapshot().micOpen];
  await h.session.init();
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha');
  assert.equal(h.session.getSnapshot().phase, 'listening');
  await h.phone.advance(19_000);
  assert.deepEqual(mic(), [true, true]);
  await h.phone.advance(2_000);
  assert.deepEqual([...mic(), h.sent.transcribe], [false, false, 1]);
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message], ['idle', NOBODY_SPOKE]);
  const said = h.sent.spoken.length;
  h.session.tap();
  await h.phone.advance(200);
  assert.deepEqual([...mic(), h.session.getSnapshot().phase], [true, true, 'listening']);
  assert.equal(h.sent.spoken.length, said, 'no second greeting');
  await h.speak('A Kano fa?', 'ha');
  assert.deepEqual([h.sent.ask, h.sent.earlier.at(-1)], [['ha', 'ha'], ['Yaushe ake buɗe rumfunan zaɓe?']]);
  h.session.dispose();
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
  const { session, phone } = harness();
  phone.refuse = Object.assign(new Error('denied'), { name: 'NotAllowedError' });
  await session.init();
  await session.start();
  assert.equal(session.getSnapshot().phase, 'error');
  assert.match(session.getSnapshot().message, /blocked/i);
});

test('muting stops the session and does not listen again', async () => {
  const { session, phone } = harness();
  await session.init();
  await session.start();
  session.toggleMute();
  assert.equal(session.getSnapshot().muted, true);
  assert.equal(session.getSnapshot().phase, 'idle');
  await phone.advance(5000);
  assert.deepEqual([session.getSnapshot().phase, phone.micOpen], ['idle', false]);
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
  const { session, phone, calls, talk } = harness({ transcript: 'Hey InfoTrust' });
  await session.init();
  await talk();
  await phone.advance(200);
  assert.deepEqual([calls.transcribe.length, calls.ask.length], [1, 0]);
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
    const { session, phone, calls, talk } = harness({ deps: { transcribe: failing } });
    await session.init();
    await talk();
    assert.equal(phone.micOpen, false);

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
    switched: { text: `switched ${code}`, language: code, speech_token: `v1.4.${code}` },
    which_language: { text: `which ${code}`, language: code, speech_token: `v1.5.${code}` },
    languages: { text: `list ${code}`, language: code, speech_token: `v1.6.${code}` },
    say_again: { text: `again ${code}`, language: code, speech_token: `v1.7.${code}` },
    offer_typing: { text: `type ${code}`, language: code, speech_token: `v1.8.${code}` },
  }])),
  switched: { text: 'switched en', language: 'en', speech_token: 'v1.4.en' },
  which_language: { text: WHICH_LANGUAGE, language: 'en', speech_token: 'v1.5.en' },
  languages: { text: LANGUAGES_OFFERED, language: 'en', speech_token: 'v1.6.en' },
  say_again: { text: SAY_AGAIN, language: 'en', speech_token: 'v1.7.en' },
  offer_typing: { text: OFFER_TYPING, language: 'en', speech_token: 'v1.8.en' },
};

/** A person says each line in turn; the service hears it in the given language. */
function multilingual(deps = {}, options = {}) {
  const lines = [];
  const sent = { transcribe: 0, expected: [], ask: [], texts: [], earlier: [], spoken: [] };
  const h = harness({ ...options, deps: {
    checkStatus: async () => ({ available: true, replies: REPLIES }),
    transcribe: async (_recording, signal, expected) => {
      sent.transcribe += 1;
      assert.ok(signal instanceof AbortSignal);
      sent.expected.push(expected);
      const [transcript, heard, clear, understood] = lines.shift();
      return { transcript, language: heard, language_clear: clear, understood };
    },
    ask: async (text, language, earlier) => {
      sent.ask.push(language);
      sent.texts.push(text);
      sent.earlier.push(earlier.map((item) => item.question));
      return {
        outcome: 'answered', original_language: language ?? 'yo',
        display: [{ role: 'statement', text: { text: 'Polls open at 8:30 am.' } }],
        speech: { text: `answer in ${language ?? 'yo'}`, language: language ?? 'yo', speech_token: 'v1.3.x' },
      };
    },
    synthesize: async (binding) => { sent.spoken.push(binding.text); return new Blob(['wav']); },
    ...deps,
  } });
  /** `clear` and `understood` as the API reports them; left out, as an older API would. */
  const speak = async (transcript, heard, clear, understood) => {
    lines.push([transcript, heard, clear, understood]);
    await h.turn();
  };
  return { ...h, lines, sent, speak };
}

test('each question is answered in the language it was spoken in', async () => {
  const h = multilingual();
  await h.speak('Wetin time polling unit dey open?', 'pcm');
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha');
  await h.speak('Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?', 'yo');
  await h.speak('Kedu mgbe a na-emepe ebe ịtụ vootu?', 'ig');
  await h.speak('When do the polling units open?', 'en');
  assert.equal(h.sent.transcribe, 5);
  assert.deepEqual(h.sent.ask, ['pcm', 'ha', 'yo', 'ig', 'en']);
  assert.deepEqual(h.sent.spoken, ['pcm', 'ha', 'yo', 'ig', 'en'].map((code) => `answer in ${code}`));
  h.session.dispose();
});

test('the language of the conversation is expected next time, and another one still switches', async () => {
  const h = multilingual();
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha', true);
  await h.speak('Lagos', 'en', false);
  await h.speak('When do the polling units open?', 'en', true);
  await h.speak('Speak Yoruba, please.', 'en', true);
  await h.speak('Kedu mgbe a na-emepe ebe ịtụ vootu?', 'ig', true);
  await h.speak('Biko, INEC?', 'ig', false);
  // Nothing at first; then what was clearly spoken or asked for, never a single place name.
  assert.deepEqual(h.sent.expected, [null, 'ha', 'ha', 'en', 'yo', 'ig']);
  assert.deepEqual(h.sent.ask, ['ha', 'ha', 'en', 'ig', 'ig']);
  h.session.dispose();
});

const NONSENSE = 'Ik bouw niet in die boare.'; // what a speech service wrote down for a Yoruba question

test('speech that was not understood is asked for again in their language, and never becomes a question', async () => {
  const h = multilingual();
  await h.speak('Speak Hausa, please.', 'en', true);
  await h.speak(NONSENSE, null, false, false);
  assert.deepEqual([h.sent.ask, h.sent.spoken], [[], ['switched ha', 'again ha']]);
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().language], ['listening', 'ha']);
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha', true, true);
  assert.deepEqual([h.sent.ask, h.sent.earlier], [['ha'], [[]]], 'the nonsense is not remembered either');
  h.session.dispose();
});

test('before any language is known, speech that was not understood is asked for again in English', async () => {
  const h = multilingual();
  await h.speak(NONSENSE, null, false, false);
  assert.deepEqual([h.sent.ask, h.sent.spoken], [[], [SAY_AGAIN]]);
  h.session.dispose();
});

test('a command or a language is followed even where the service was not sure what it heard', async () => {
  const h = multilingual();
  await h.speak('Hausa', null, false, false);
  await h.speak('Na gode', null, false, false);
  await h.speak('Speak Igo', null, false, false);
  assert.deepEqual([h.sent.spoken, h.sent.ask], [['switched ha', 'thanks ha', 'which ha'], []]);
  h.session.dispose();
});

test('asking to repeat is not a command or a request, whichever part of it InfoTrust hears of itself', () => {
  const words = SAY_AGAIN.split(' ');
  for (let from = 0; from < words.length; from += 1) {
    for (let to = from + 1; to <= words.length; to += 1) {
      const part = words.slice(from, to).join(' ');
      assert.deepEqual([conversationCommand(part), languageRequest(part)], [null, null], part);
    }
  }
});

test('an answer that only asks to repeat is not an earlier question', async () => {
  const h = multilingual();
  const { ask } = h.session.deps;
  h.session.deps.ask = async (...args) => ({ ...await ask(...args), outcome: 'needs_clarification', clarifications: [{ kind: 'say_again' }] });
  await h.speak('Ìgbà wo ni ìdìbò ààrẹ?', 'yo', true);
  await h.speak('Ìgbà wo ni ìdìbò gómìnà?', 'yo', true);
  assert.deepEqual(h.sent.earlier, [[], []]);
  h.session.dispose();
});

// --- "Did you mean…?" ---------------------------------------------------------------------------

const MEANT = { question: 'Yaushe ne zaɓen shugaban ƙasa?', language: 'ha' };
const CHECK = `Shin kana nufin: “${MEANT.question}”`;

/** The API asks back about `near`, and answers everything else. `voiced`: the check is recorded. */
function unsure({ voiced = true, near = 'Yau shi ne zan shuga ban kasa.', ...options } = {}) {
  const h = multilingual({}, options);
  const { ask } = h.session.deps;
  h.session.deps.ask = async (text, ...rest) => {
    const answer = await ask(text, ...rest);
    return text !== near ? answer : {
      outcome: 'needs_clarification', original_language: 'ha', display: [], clarifications: [{ kind: 'did_you_mean' }],
      did_you_mean: MEANT, local: { answer: CHECK, caveats: [] },
      speech: voiced ? { text: CHECK, language: 'ha', speech_token: 'v1.9.ha' } : null,
    };
  };
  return { ...h, near };
}

for (const voiced of [true, false]) {
  test(`only a yes gets the question answered that InfoTrust ${voiced ? 'asked' : 'wrote'} back about`, async () => {
    const h = unsure({ voiced });
    await h.speak(h.near, 'ha', true);
    assert.deepEqual([h.session.getSnapshot().answer, h.session.getSnapshot().phase], [CHECK, 'listening']);
    assert.equal(h.session.getSnapshot().message, voiced ? null : YES_OR_NO);
    assert.deepEqual(h.sent.spoken, voiced ? [CHECK] : []);
    await h.speak('Eh.', 'ha', false);
    assert.deepEqual([h.sent.texts, h.sent.ask.at(-1)], [[h.near, MEANT.question], 'ha']);
    assert.equal(h.sent.spoken.at(-1), 'answer in ha');
    assert.deepEqual(h.sent.earlier.at(-1), [], 'what was misheard is not an earlier question');
    await h.speak('Eh.', 'ha', false);
    assert.equal(h.sent.texts.at(-1), 'Eh.', 'a yes counts once');
    h.session.dispose();
  });
}

test('a no is answered by asking to repeat, and after that by offering to type', async () => {
  const h = unsure();
  await h.speak(h.near, 'ha', true);
  await h.speak("A'a.", 'ha', false);
  assert.deepEqual(h.sent.spoken, [CHECK, 'again ha']);
  await h.speak(h.near, 'ha', true);
  await h.speak('Ba haka ba.', 'ha', true);
  assert.equal(h.sent.spoken.at(-1), 'type ha');
  assert.deepEqual(h.sent.texts, [h.near, h.near], 'nothing was answered');
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha', true);
  const captions = new Set();
  h.session.subscribe(() => captions.add(h.session.getSnapshot().message));
  await h.speak(NONSENSE, null, false, false);
  assert.deepEqual([captions.has('again ha'), captions.has('type ha')], [true, false], 'after an answer it starts again');
  h.session.dispose();
});

test('anything else than yes or no is a new question, and a yes after that counts for nothing', async () => {
  const h = unsure();
  for (const other of ['Yaushe ne zaɓen gwamna?', "A'a, yaushe ne zaɓen gwamna?", 'Eh, amma na gwamna fa?']) {
    await h.speak(h.near, 'ha', true);
    await h.speak(other, 'ha', true);
    assert.equal(h.sent.texts.at(-1), other);
  }
  assert.ok(!h.sent.texts.includes(MEANT.question));
  await h.speak('Eh.', 'ha', false);
  assert.ok(!h.sent.texts.includes(MEANT.question));
  h.session.dispose();
});

test('a hum, "okay", "say it again" and nonsense leave the question open', async () => {
  const h = unsure();
  await h.speak(h.near, 'ha', true);
  for (const [words, caption] of [['Mm.', YES_OR_NO], ['Okay.', YES_OR_NO], ['Ka maimaita.', null], [NONSENSE, null]]) {
    await h.speak(words, 'ha', false, words !== NONSENSE);
    assert.equal(h.session.getSnapshot().message, caption, words);
  }
  assert.deepEqual([h.sent.spoken, h.sent.texts], [[CHECK, 'again ha'], [h.near]]);
  await h.speak('Haka ne.', 'ha', true);
  assert.equal(h.sent.texts.at(-1), MEANT.question);
  h.session.dispose();
});

test('a yes while InfoTrust is still asking is a yes, unless this phone hears itself', async () => {
  for (const echoes of [false, true]) {
    const h = unsure({ answerMs: 3000 });
    h.lines.push([h.near, 'ha', true], ['Eh.', 'ha', false]);
    await h.talk();
    await h.phone.until(() => h.session.getSnapshot().phase === 'speaking');
    await h.phone.advance(900);
    if (echoes) Object.defineProperty(h.session.detector, 'echoes', { get: () => true });
    h.phone.sound(speech(h.rnd, 700, -20, { name: 'slt_high', rate: 1 }, 'abeg_wait'));
    await h.phone.until(() => h.sent.transcribe === 2, 5000);
    await h.phone.until(() => h.session.getSnapshot().phase === 'listening', 10_000);
    assert.equal(h.sent.texts.includes(MEANT.question), !echoes);
    h.session.dispose();
  }
});

test('stopping forgets what InfoTrust asked back about', async () => {
  const h = unsure();
  await h.speak(h.near, 'ha', true);
  h.session.stop();
  await h.speak('Eh.', 'ha', false);
  assert.ok(!h.sent.texts.includes(MEANT.question));
  h.session.dispose();
});

test('yes and no are whole phrases in the language of the question, or in English', () => {
  const yes = { en: ['Yes.', "Yes, that's right."], pcm: ['Na so.', 'Yes o!', 'Ehen, na him.'], ha: ['Eh', 'Eh, haka ne.', "Na'am.", 'Yes.'],
    yo: ['Bẹ́ẹ̀ ni.', 'Beeni', 'Bẹ́ẹ̀ ni, bẹ́ẹ̀ ni.'], ig: ['Ee.', 'Ọ bụ ya.', 'Eziokwu'] };
  const no = { en: ['No.', 'No, not that one.'], pcm: ['No be that one.', 'No o'], ha: ["A'a.", 'Aʼa', 'Ba haka ba.', 'Ba haka ne ba.', 'Ba shi ba.'],
    yo: ['Rárá.', 'Bẹ́ẹ̀ kọ́.', 'Rárá o'], ig: ['Mba.', 'Ọ bụghị ya.', 'Mba, ọ bụghị nke a.'] };
  for (const language of Object.keys(yes)) {
    for (const text of yes[language]) assert.equal(yesOrNo(text, language), 'yes', text);
    for (const text of no[language]) assert.equal(yesOrNo(text, language), 'no', text);
    for (const text of ['', 'Mm.', 'Okay.', 'E.', 'I.', 'Yes no.', 'Yes, but when is the governorship election?', 'Not yes']) {
      assert.equal(yesOrNo(text, language), null, text);
    }
  }
  for (const [text, language] of [['Bẹ́ẹ̀', 'yo'], ['Ọ bụ', 'ig'], ['Ba haka', 'ha'], ['Mba', 'ha'], ['Ee', 'yo'], ['Eh', 'ig']]) {
    assert.equal(yesOrNo(text, language), null, text);
  }
});

test('where a language cannot be spoken, InfoTrust writes in it and does not talk English instead', async () => {
  const words = (key) => ({ ha: { [key]: `${key} in writing` } });
  const written = { ha: { ...words('say_again').ha, ...words('offer_typing').ha, ...words('switched').ha } };
  const { by_language: _, ...english } = REPLIES;
  const h = multilingual({ checkStatus: async () => ({ available: true, replies: { ...english, written } }) });
  await h.speak('Speak Hausa, please.', 'en', true);
  assert.equal(h.session.getSnapshot().message, 'switched in writing');
  await h.speak(NONSENSE, null, false, false);
  assert.equal(h.session.getSnapshot().message, 'say_again in writing');
  await h.speak(NONSENSE, null, false, false);
  assert.equal(h.session.getSnapshot().message, 'offer_typing in writing');
  assert.deepEqual([h.sent.spoken, h.sent.ask], [[], []]);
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

test('asking for a language is confirmed in it, and a later clear sentence switches again', async () => {
  const h = multilingual();
  await h.speak('Speak Hausa, please.', 'en', true);
  assert.deepEqual([h.sent.spoken, h.sent.ask], [['switched ha'], []]);
  await h.speak('Lagos', 'en', false); // too little to leave Hausa for
  assert.deepEqual(h.sent.ask, ['ha']);
  await h.speak('Na gode', 'ha', true);
  assert.equal(h.sent.spoken.at(-1), 'thanks ha');
  await h.speak('When do the polling units open?', 'en', true);
  assert.equal(h.sent.ask.at(-1), 'en');
  await h.speak('English', 'en', false);
  assert.equal(h.sent.spoken.at(-1), 'switched en');
  h.session.dispose();
});

test('a language asked for in the middle of an answer repeats that answer in it', async () => {
  const h = multilingual({}, { answerMs: 6000 });
  await h.session.init();
  h.lines.push(['When is the election?', 'en', true], ['Make we talk Pidgin', 'pcm', true]);
  await h.talk();
  await h.phone.until(() => h.phone.playing);
  await h.phone.advance(1500);
  h.phone.sound(speech(h.rnd, 900, -22, { name: 'slt_high', rate: 1 }, 'abeg_wait'));
  await h.phone.until(() => h.sent.ask.length === 2, 12000);
  assert.deepEqual(h.sent.texts, ['When is the election?', 'When is the election?']);
  assert.deepEqual(h.sent.ask, ['en', 'pcm']);
  assert.deepEqual(h.sent.earlier, [[], []]); // not a follow-up to itself
  await h.phone.until(() => h.phone.playing);
  assert.deepEqual(h.sent.spoken, ['answer in en', 'switched pcm', 'answer in pcm']);
  h.session.dispose();
});

test('a request and a question said together are both followed', async () => {
  const h = multilingual();
  await h.speak('Speak Yoruba. When is the presidential election?', 'en', true);
  assert.deepEqual([h.sent.texts, h.sent.ask], [['When is the presidential election?'], ['yo']]);
  h.session.dispose();
});

test('language requests are recognised in every language, questions about them are not', () => {
  for (const [text, code] of [
    ['Yorùbá.', 'yo'], ['I want Igbo', 'ig'], ['Pidgin abeg', 'pcm'], ['Use English language please', 'en'],
    ['Make we talk Pidgin', 'pcm'], ['Make we dey yarn pidgin', null], ['Speak pigeon English', 'pcm'], ['Hausa', 'ha'],
    ['Can you speak to me in Hausa?', 'ha'], ['Mu yi magana da Hausa', 'ha'], ['Ẹ sọ Yorùbá', 'yo'],
    ['Biko, kwuo n’Igbo', 'ig'], ['Asụsụ Igbo', 'ig'], ['Wait, speak Igbo', 'ig'],
    ['Do Igbo people vote in Kano?', null], ["Don't speak Hausa", null], ['Who speaks Hausa in the Senate?', null],
    ['Hausa or Yoruba?', null], ['constructor', null], ['', null],
  ]) assert.equal(languageRequest(text)?.language ?? null, code, text);
  for (const [text, language, rest] of [
    ['Speak Hausa when is the election', 'ha', 'when is the election'],
    ['When is the election? Answer in Igbo.', 'ig', 'When is the election?'],
  ]) assert.deepEqual(languageRequest(text), { language, rest });
  assert.equal(languageRequest('Hausa people vote when?'), null);
});

test('only a clear sentence moves the conversation to another language', () => {
  assert.equal(turnLanguage('Lagos', 'en', false, 'ig'), 'ig');
  assert.equal(turnLanguage('When is the election?', 'en', true, 'ig'), 'en');
  assert.equal(turnLanguage('Wetin be PVC', 'pcm', true, 'en'), 'pcm');
  assert.equal(turnLanguage('Lagos', 'yo', false, null), null); // nobody can tell yet: it is asked for
  assert.equal(turnLanguage('Something else entirely here', null, false, 'ha'), 'ha');
  assert.equal(turnLanguage('Something else entirely here', null, false, null), null);
  // An older API does not say whether it is clear: more than three words are.
  assert.equal(turnLanguage('Lagos', 'en', undefined, 'ig'), 'ig');
  assert.equal(turnLanguage('Wetin be PVC', 'pcm', undefined, 'en'), 'pcm');
  assert.equal(turnLanguage('Yaushe ake bude rumfunan zabe', 'ha', undefined, 'en'), 'ha');
});

test('the first tap introduces InfoTrust with the microphone already open, once', async () => {
  const h = multilingual({ introduce: true });
  const started = h.session.start();
  await settle();
  assert.deepEqual([h.sent.spoken, h.phone.micOpen, h.phone.playing], [[GREETING], true, true]);
  await h.phone.advance(ANSWER_MS + 100);
  await started;
  assert.deepEqual([h.session.getSnapshot().phase, h.phone.opened], ['listening', 1]);
  h.session.stop();
  await h.session.start();
  assert.equal(h.sent.spoken.length, 1);
  h.session.dispose();
});

/** Greeted, and the greeting is over. */
async function greeted(deps = {}) {
  const h = multilingual({ introduce: true, noSpeechMs: 30_000, ...deps });
  void h.session.start();
  await h.phone.until(() => h.session.getSnapshot().phase === 'listening', 5000);
  assert.deepEqual([h.session.getSnapshot().phase, h.sent.spoken], ['listening', [GREETING]]);
  return h;
}

test('nonsense in reply to "which language?" is not kept as the question to answer', async () => {
  const h = await greeted();
  await h.speak(NONSENSE, null, false, false);
  assert.deepEqual([h.sent.spoken.at(-1), h.sent.ask], [WHICH_LANGUAGE, []]);
  await h.speak('Yoruba', 'en', false, true);
  assert.deepEqual([h.sent.spoken.at(-1), h.sent.ask], ['switched yo', []]);
  assert.deepEqual(h.sent.expected, [null, null]);
  h.session.dispose();
});

test('someone who stays silent after the greeting hears the languages with the microphone closed, once', async () => {
  const h = await greeted();
  assert.ok(await h.phone.until(() => h.phone.playing, 10_000));
  assert.deepEqual([h.sent.spoken.at(-1), h.phone.micOpen, h.session.getSnapshot().micOpen], [LANGUAGES_OFFERED, false, false]);
  const before = h.sent.transcribe;
  await h.phone.until(() => h.session.getSnapshot().phase === 'listening', 5000);
  assert.deepEqual([h.phone.micOpen, h.session.getSnapshot().micOpen, h.phone.opened, h.sent.transcribe], [true, true, 2, before]);
  await h.phone.advance(20_000); // not again and again
  assert.equal(h.sent.spoken.length, 2);
  await h.speak('Yoruba', 'en', false);
  assert.deepEqual([h.session.getSnapshot().language, h.sent.spoken.at(-1)], ['yo', 'switched yo']);
  h.session.dispose();
});

test('asking what is available reads out the languages, in the language of the question', async () => {
  for (const [text, heard, clear, list] of [
    ['What languages do you speak?', 'en', true, LANGUAGES_OFFERED], ["What's available?", 'en', false, LANGUAGES_OFFERED],
    ['Waɗanne harsuna kuke ji?', 'ha', true, 'list ha'], ['Wetin be the languages wey you sabi?', 'pcm', true, null],
  ]) {
    const h = await greeted();
    await h.speak(text, heard, clear);
    if (list) assert.deepEqual([h.sent.spoken.at(-1), h.sent.ask, h.session.getSnapshot().language], [list, [], null], text);
    h.session.dispose();
  }
  // In the middle of a conversation too, which stays in its language.
  const h = await greeted();
  await h.speak('Hausa', 'en', false);
  await h.speak('What languages do you speak?', 'en', true);
  assert.equal(h.session.getSnapshot().language, 'ha');
  h.session.dispose();
  for (const text of ['Which languages are there?', 'Èdè wo ni ẹ lè sọ?', 'Kedu asụsụ ị na-asụ?', 'Wetin una get?']) assert.equal(asksWhichLanguages(text, true), true, text);
  for (const text of ['Which language is on the ballot paper?', 'What can you do?', 'What are the options for voting?', 'Speak Hausa', GREETING]) {
    assert.equal(asksWhichLanguages(text, true), false, text);
  }
  assert.equal(asksWhichLanguages('What are the options?', false), false);
});

test('a tap skips the list of languages, and InfoTrust listens', async () => {
  const h = await greeted({ play: () => h.phone.play(speech(h.rnd, h.sent.spoken.length > 1 ? 6000 : 700, -20)) });
  await h.phone.until(() => h.phone.playing, 10_000);
  await h.phone.advance(500);
  h.session.tap();
  await settle();
  await h.phone.advance(100);
  assert.deepEqual([h.phone.playing, h.phone.micOpen, h.session.getSnapshot().phase], [false, true, 'listening']);
  await h.speak('Igbo', 'en', false);
  assert.equal(h.session.getSnapshot().language, 'ig');
  h.session.dispose();
});

test('voice closed while the languages are read out does not open the microphone again', async () => {
  const h = await greeted();
  await h.phone.until(() => h.phone.playing, 10_000);
  h.session.endConversation();
  await h.phone.advance(3000);
  assert.deepEqual([h.phone.micOpen, h.phone.playing, h.session.getSnapshot().phase], [false, false, 'idle']);
  h.session.dispose();
});

test('a microphone that cannot be opened again after the list is reported', async () => {
  const h = await greeted();
  await h.phone.until(() => h.phone.playing, 10_000);
  h.phone.refuse = Object.assign(new Error('no'), { name: 'NotAllowedError' });
  await h.phone.advance(2000);
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().micOpen], ['error', false]);
  h.session.dispose();
});

test('an unclear language is asked for again and then the list is read, never guessed', async () => {
  const h = await greeted();
  await h.speak('Igo', 'en', false);
  assert.deepEqual([h.sent.spoken.at(-1), h.session.getSnapshot().language, h.sent.ask], [WHICH_LANGUAGE, null, []]);
  await h.speak('Lagos', 'yo', false);
  assert.deepEqual([h.sent.spoken.at(-1), h.session.getSnapshot().language, h.sent.ask], [LANGUAGES_OFFERED, null, []]);
  await h.speak('Hausa', 'yo', false);
  assert.deepEqual([h.sent.spoken.at(-1), h.sent.ask], ['switched ha', []]); // neither of the two was a question
  await h.speak('Speak Igo', 'en', true);
  assert.deepEqual([h.sent.spoken.at(-1), h.session.getSnapshot().language, h.sent.ask], ['which ha', 'ha', []]);
  h.session.dispose();
});

test('a question in no clear language is kept, and answered in the language they then name', async () => {
  const h = await greeted();
  await h.speak('INEC chairman Lagos governorship result', 'fr', false);
  assert.deepEqual([h.sent.spoken.at(-1), h.sent.ask], [WHICH_LANGUAGE, []]);
  await h.speak('Pidgin', 'en', false);
  assert.deepEqual([h.sent.texts, h.sent.ask], [['INEC chairman Lagos governorship result'], ['pcm']]);
  h.session.dispose();
});

test('a clear question right after the greeting is answered in its own language', async () => {
  const h = await greeted();
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha', true);
  assert.deepEqual([h.sent.ask, h.session.getSnapshot().language], [['ha'], 'ha']);
  h.session.dispose();
});

test('unclear requests for a language are told from other sentences', () => {
  for (const text of ['Speak Igo', 'Hausa or Yoruba, speak', 'Make we talk Pigin']) assert.equal(unclearRequest(text, false), true, text);
  for (const text of ['Say that again', 'Tell me more', 'Speak Hausa people', 'Who is talking?', 'Hausa']) assert.equal(unclearRequest(text, false), false, text);
  assert.equal(unclearRequest('I want to hear Hausa', true), true);
  assert.equal(unclearRequest('When do Hausa people vote?', true), false);
});

test('closing voice forgets the language, so the introduction asks again', async () => {
  const h = multilingual();
  await h.speak('Speak Hausa', 'en', true);
  h.session.endConversation();
  assert.equal(h.session.getSnapshot().language, null);
  h.session.dispose();
});

// --- conversation memory ------------------------------------------------------

async function say(h, transcript) {
  h.says.next = transcript;
  await h.turn();
}

function conversation(answers = {}, deps = {}) {
  const says = { next: '' };
  const asked = [];
  const spoken = []; // words sent to the speech service
  const played = []; // words heard, fetched or kept
  const h = harness({
    deps: {
      transcribe: async () => ({ transcript: says.next, language: 'en', language_clear: true }),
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
        return h.phone.play(new Float32Array(4000).fill(0.0001));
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

test('the screen shows the answer first, its warnings below, and each source once with its date', () => {
  const inec = { publisher: 'INEC', url: 'https://inec.gov.ng' };
  const block = (role, text) => ({ role, text: { text } });
  const show = (display, more = {}) => shownAnswer({ outcome: 'answered', display, sources: [inec], speech: { text: 'spoken', language: 'en' }, ...more });
  // The answer from the owner's screenshot.
  assert.deepEqual(show([
    block('headline', 'Here is what our sources say.'),
    block('caveat', 'The source does not specify when this guidance took effect.'),
    block('statement', 'The presidential and national assembly election is on 16 January 2027.'),
    block('source', 'Source: INEC, retrieved 18 December 2026.'),
  ]), {
    answer: 'The presidential and national assembly election is on 16 January 2027.',
    notes: ['The source does not specify when this guidance took effect.'],
    sources: [{ ...inec, when: 'retrieved 18 December 2026' }],
  });
  // Openings that say something, and warnings about a source, are never dropped.
  const warned = show([
    block('headline', "No, that's not right."), block('statement', 'Polls close at 2:30 pm.'),
    block('source', 'Source: INEC, published 3 March 2026. This source has been replaced by a newer one.'),
  ]);
  assert.deepEqual([warned.answer, warned.notes, warned.sources[0].when], [
    "No, that's not right. Polls close at 2:30 pm.", ['This source has been replaced by a newer one.'], 'published 3 March 2026',
  ]);
  const part = show([block('headline', 'Our sources answer part of your question.'), block('statement', 'Yes.')]);
  assert.equal(part.answer, 'Our sources answer part of your question. Yes.');
  // A source line that matches no button is shown as it is.
  assert.deepEqual(show([block('statement', 'Yes.'), block('source', 'Source: Someone else, on a wall.')]).notes, ['Source: Someone else, on a wall.']);
  // Its voice is switched off: the answer is written in their language, with the notices it does not hold.
  const written = show([block('headline', 'Here is what our sources say.'), block('statement', 'Polls close at 2:30 pm.'), block('caveat', 'Translated.')],
    { speech: null, local: { answer: 'A cewar INEC: 2:30.', caveats: ["Na'ura ce ta fassara.", '2:30.'] } });
  assert.deepEqual([written.answer, written.notes], ['A cewar INEC: 2:30.\n\nEnglish: Polls close at 2:30 pm.', ["Na'ura ce ta fassara."]]);
  // Part of it exists in English only: all of it is shown in English, never a mixture.
  assert.equal(show([block('statement', 'Yes.')], { speech: null, local: { answer: null, caveats: ['x'] } }).answer, 'Yes.');
  // Nothing but an opening: that is the answer.
  assert.equal(show([block('headline', 'We can only answer questions about the election.')], { sources: [] }).answer, 'We can only answer questions about the election.');
});

test('a language whose voice is off is answered in writing, and InfoTrust goes on listening', async () => {
  const off = { ...REPLIES, by_language: { ...REPLIES.by_language, ha: Object.fromEntries(Object.keys(REPLIES.by_language.ha).map((key) => [key, null])) } };
  const h = multilingual({
    checkStatus: async () => ({ available: true, replies: off }),
    ask: async () => ({
      outcome: 'answered', original_language: 'ha', display: [{ role: 'statement', text: { text: 'Polls open at 8:30 am.' } }],
      speech: null, local: { answer: 'Ana buɗewa da 8:30.', caveats: [] },
    }),
  });
  await h.session.init();
  await h.speak('Yaushe ake buɗe rumfunan zaɓe?', 'ha', true, true);
  const { answer, phase, message, language, outcome } = h.session.getSnapshot();
  assert.deepEqual([answer, phase, message, language, outcome], [
    'Ana buɗewa da 8:30.\n\nEnglish: Polls open at 8:30 am.', 'listening', TEXT_ONLY, 'ha', 'answered',
  ]);
  assert.deepEqual(h.sent.spoken, []);
  // There is an answer, only no sound of it.
  await h.speak('Repeat that.', 'en', true, true);
  assert.equal(h.session.getSnapshot().message, TEXT_ONLY);
  h.session.dispose();
});

test('the screen keeps the source and date that the voice leaves out', async () => {
  const h = conversation();
  await h.session.init();
  await say(h, 'When do polls open?');
  const { answer, notes } = h.session.getSnapshot();
  assert.deepEqual([answer, notes], ['Answer to When do polls open?', ['Source: INEC, retrieved 18 December 2026.']]);
  assert.deepEqual(h.spoken, ['According to INEC, When do polls open?']);
  h.session.dispose();
});

test('repeat, thanks and stop are handled without asking again', async () => {
  const h = conversation();
  await h.session.init();
  await say(h, 'Repeat that.');
  assert.equal(h.session.getSnapshot().message, NOTHING_TO_REPEAT);
  await say(h, 'When do polls open?');
  await say(h, 'Can you repeat that, please?');
  // Heard twice, but fetched once: the audio is kept for the repeat.
  assert.deepEqual(h.played, ['According to INEC, When do polls open?', 'According to INEC, When do polls open?']);
  assert.equal(h.spoken.length, 1);
  await say(h, 'Thank you!');
  assert.deepEqual([h.session.getSnapshot().message, h.session.getSnapshot().phase], [WELCOME, 'listening']);
  await say(h, 'Stop.');
  assert.equal(h.session.getSnapshot().message, STOPPED);
  await h.phone.advance(20000);
  assert.deepEqual([h.session.getSnapshot().phase, h.phone.micOpen], ['idle', false]);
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
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message], ['listening', WELCOME]);
  h.session.dispose();
});

test('closing voice while the reply to thank you is being fetched says nothing', async () => {
  let release;
  let calls = 0;
  const h = conversation({}, {
    checkStatus: () => (calls++ ? new Promise((resolve) => { release = resolve; }) : Promise.resolve({ available: true })),
  });
  await h.session.init();
  h.says.next = 'Thank you';
  await h.talk();
  h.session.endConversation();
  release({ available: true, replies: { thanks: THANKS } });
  await h.phone.advance(3000);
  assert.deepEqual([h.spoken.length, h.session.getSnapshot().phase], [0, 'idle']);
  h.session.dispose();
});

const HELLO = { text: GREETING, language: 'en', speech_token: 'v1.9999999999.hello' };

test('waking InfoTrust says hello with the microphone open, and does not take it for a question', async () => {
  const h = conversation({}, {
    checkStatus: async () => ({ available: true, replies: { greeting: HELLO, thanks: THANKS } }),
    play: () => h.phone.play(speech(h.rnd, 3000, -20)),
  });
  const greeted = h.session.greet();
  await settle();
  assert.deepEqual([h.spoken, h.phone.opened, h.phone.playing], [[GREETING], 1, true]);
  await h.phone.advance(3200);
  await greeted;
  assert.deepEqual([h.session.getSnapshot().phase, h.phone.opened], ['listening', 1]);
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
    assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message], ['listening', GREETING]);
    h.session.dispose();
  }
});

test('closing voice while the greeting is being fetched says nothing and leaves no microphone open', async () => {
  let release;
  const h = conversation({}, { checkStatus: () => new Promise((resolve) => { release = resolve; }) });
  const greeting = h.session.greet();
  await settle();
  h.session.endConversation();
  release({ available: true, replies: { greeting: HELLO } });
  await greeting;
  await h.phone.advance(3000);
  assert.deepEqual([h.spoken.length, h.phone.micOpen, h.session.getSnapshot().phase], [0, false, 'idle']);
  h.session.dispose();
});

test('no greeting is spoken when voice is unavailable', async () => {
  const h = conversation({}, { checkStatus: async () => ({ available: false, code: 'VOICE_NOT_CONFIGURED' }) });
  await h.session.greet();
  await h.phone.advance(3000);
  assert.deepEqual([h.spoken.length, h.session.getSnapshot().phase, h.phone.micOpen], [0, 'unavailable', false]);
  h.session.dispose();
});

test('the fixed replies shown on screen are the ones the API signs to be spoken', async () => {
  const { readFile } = await import('node:fs/promises');
  const source = await readFile(new URL('../../backend/app/services/voice.py', import.meta.url), 'utf8');
  for (const [name, text] of [['GREETING', GREETING], ['WHICH_LANGUAGE', WHICH_LANGUAGE], ['LANGUAGES', LANGUAGES_OFFERED]]) {
    assert.equal(source.match(new RegExp(`^${name}_REPLY = "(.*)"$`, 'm'))?.[1], text);
  }
  assert.deepEqual([languagesNamed(GREETING), languagesNamed(WHICH_LANGUAGE), languagesNamed(LANGUAGES_OFFERED).length], [[], [], 5]);
});

test('only a whole short phrase is a command, in every language', () => {
  for (const [text, command] of [
    ['Say that again', 'repeat'], ['Okay, thank you very much.', 'thanks'], ["That’s all, thanks.", 'end'],
    ['Stop', 'stop'], ['Stop talking', 'stop'], ['Stop listening', 'end'], ['Goodbye', 'end'],
    ['Wait', 'wait'], ['Abeg wait', 'wait'], ['Abeg, wait first', 'wait'], ['Hold on a minute', 'wait'], ['E don do', 'stop'],
    ['Dakata', 'wait'], ['Ɗan jira', 'wait'], ['Ya isa', 'stop'], ['Ẹ dúró', 'wait'], ['Ó tó', 'stop'],
    ['Chere', 'wait'], ['Kwụsị', 'stop'], ['Biko chere', 'wait'], ['Talk am again', 'repeat'], ['Na gode', 'thanks'],
    ['When does voting stop?', null], ['Stop and search at polling units', null], ['Can I repeat my vote?', null],
    ['Thanks, and when is the election?', null], ['Wait time at polling units?', null],
  ]) assert.equal(conversationCommand(text), command, text);
  assert.equal(withoutInterjection('Wait, what about Lagos?'), 'what about Lagos?');
  assert.equal(withoutInterjection('Abeg wait, governorship nko?'), 'governorship nko?');
  assert.equal(withoutInterjection('Wait time at polling units?'), 'Wait time at polling units?');
  assert.equal(withoutInterjection('No, I cannot vote without a PVC?'), 'No, I cannot vote without a PVC?');
});

test('nodding along and InfoTrust’s own words are told from a turn', () => {
  for (const text of ['Mm-hmm.', 'Okay', 'Yes, yes', 'Uh-huh', 'Ehn']) assert.equal(onlyNodding(text), true, text);
  for (const text of ['No', 'Yes, what about Kano?', 'Lagos', '2027', 'Stop']) assert.equal(onlyNodding(text), false, text);
  const saying = 'According to INEC, the presidential election is on 16 January 2027.';
  for (const hearsItself of [true, false]) {
    assert.equal(isOwnVoice('the presidential election is on', saying, hearsItself), true);
    assert.equal(isOwnVoice('when is the governorship election', saying, hearsItself), false);
    assert.equal(isOwnVoice('INEC', saying, hearsItself), false);
  }
  for (const text of ['Mm.', 'Mm-hmm', 'Hmm', 'Uh-huh', 'Mhm']) assert.equal(onlyHumming(text), true, text);
  for (const text of ['No', 'Yes', 'Okay', 'Ha', 'Hausa', 'Em']) assert.equal(onlyHumming(text), false, text);
  // One word misheard is still an echo, but only on a phone that has one.
  assert.equal(isOwnVoice('the presidential elections is on', saying, true), true);
  assert.equal(isOwnVoice('the governorship election is on', saying, false), false);
  assert.equal(withoutOwnWords('presidential election is on, speak Hausa', saying), 'speak Hausa');
  assert.equal(withoutOwnWords('INEC, speak Hausa', saying), 'INEC, speak Hausa');
  // Numbers are words too: a date in the answer must not hide what follows it, or a different date.
  const dated = 'According to INEC, the 2027 presidential election will hold on 16 January 2027.';
  assert.equal(withoutOwnWords('the 2027 presidential election Wait', dated), 'Wait');
  assert.equal(withoutOwnWords('will hold on 16 January 2027. Stop', dated), 'Stop');
  assert.equal(isOwnVoice('will hold on 16 January 2027', dated, false), true);
  assert.equal(isOwnVoice('the presidential election will hold on 16 January 2031', dated, false), false);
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

test('tapping to start again and again opens one microphone, not two', async () => {
  const h = conversation();
  await h.session.init();
  void h.session.start();
  void h.session.start();
  await say(h, 'Thank you');
  void h.session.start();
  await h.phone.advance(3000);
  assert.equal(h.phone.opened, 1);
  h.session.dispose();
});

test('the reply to thank you is fetched once, although its signature changes each time', async () => {
  let n = 0;
  const h = conversation({}, {
    checkStatus: async () => ({ available: true, replies: { thanks: { ...THANKS, speech_token: `v1.9999999999.t${n++}` } } }),
  });
  await h.session.init();
  await say(h, 'Thank you');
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

// --- interruptions ---------------------------------------------------------------

/** A question is asked and its long answer is playing. */
async function midAnswer(options = {}) {
  const heard = ['When is the election?'];
  const log = { asked: [], earlier: [], signals: [] };
  const h = harness({
    answerMs: 8000,
    ...options,
    deps: {
      transcribe: async (_recording, signal) => {
        log.signals.push(signal);
        return { transcript: heard.shift() ?? '', language: 'en', language_clear: true };
      },
      ask: async (text, _language, earlier) => {
        log.asked.push(text);
        log.earlier.push(earlier.map((item) => item.question));
        return {
          outcome: 'answered', display: [{ role: 'statement', text: `Answer to ${text}` }], sources: [],
          speech: { text: `Answer to ${text}`, language: 'en', speech_token: 'v1.1.x' },
        };
      },
      ...options.deps,
    },
  });
  await h.session.init();
  await h.talk();
  if (!options.stayThinking) {
    await h.phone.until(() => h.phone.playing);
    await h.phone.advance(options.after ?? 2000);
  }
  const over = (sound) => h.phone.sound(sound ?? speech(h.rnd, 900, -22, { name: 'slt_high', rate: 1 }, 'abeg_wait'));
  return { ...h, heard, log, over };
}

test('the compressed recording is sent, and WAV where there is none', async () => {
  const small = new Blob(['small'], { type: 'audio/ogg' });
  for (const [compress, type] of [[async () => small, 'audio/ogg'], [async () => null, 'audio/wav'], [async () => { throw new Error('no'); }, 'audio/wav'], [undefined, 'audio/wav']]) {
    const sent = [];
    let given = 0;
    const h = harness({ deps: {
      compress: compress && ((frames) => { given = frames.length; return compress(); }),
      transcribe: async (recording) => { sent.push(recording); return { transcript: 'When is the election?', language: 'en', language_clear: true }; },
    } });
    await h.session.init();
    await h.talk();
    await h.phone.until(() => sent.length === 1, 6000);
    assert.deepEqual([sent[0].mimeType, sent[0].audio.type], [type, type]);
    // The length that is declared is that of the same sound.
    if (compress) assert.equal(sent[0].durationMs, given * 32);
    else assert.equal(sent[0].durationMs, (sent[0].audio.size - 44) / 32);
    h.session.dispose();
  }
});

test('somebody who never stops talking is cut off once, and what they said is sent once', async () => {
  const sent = [];
  const h = harness({ answerMs: 1000 });
  h.session.deps.transcribe = async (recording) => {
    sent.push(recording.durationMs);
    await new Promise((resolve) => h.phone.setTimer(resolve, 1000)); // as a real service, while they talk on
    return { transcript: 'When is the election?', language: 'en', language_clear: true };
  };
  await h.session.init();
  await h.session.start();
  await h.phone.advance(100);
  h.phone.sound(speech(h.rnd, 45_000, -22, { name: 'awb', rate: 1 }));
  await h.phone.until(() => h.calls.ask.length === 1, 40_000);
  assert.equal(h.calls.ask.length, 1, `not answered; sent ${sent.length} times`);
  assert.equal(sent.length, 1, `sent ${sent.length} times`);
  assert.ok(sent[0] <= 31_000, `${sent[0]} ms`);
  h.session.dispose();
});

test('"Send now" sends what there is, also when a voice goes on in the background', async () => {
  const sent = [];
  const h = harness({ answerMs: 1000 });
  h.session.deps.transcribe = async (recording) => {
    sent.push(recording.durationMs);
    await new Promise((resolve) => h.phone.setTimer(resolve, 1000));
    return { transcript: 'When is the election?', language: 'en', language_clear: true };
  };
  await h.session.init();
  await h.session.start();
  await h.phone.advance(100);
  h.phone.sound(speech(h.rnd, 12_000, -22, { name: 'awb', rate: 1 }));
  await h.phone.advance(3000);
  h.session.finish();
  await h.phone.until(() => h.calls.ask.length === 1, 2000);
  assert.deepEqual([h.calls.ask.length, sent.length], [1, 1]);
  h.session.dispose();
});

test('a recording that is given up while it is being compressed is never sent', async () => {
  let sent = 0;
  let finish;
  const h = harness({ deps: {
    compress: () => new Promise((resolve) => { finish = resolve; }),
    transcribe: async () => { sent += 1; return { transcript: 'When is the election?', language: 'en', language_clear: true }; },
  } });
  await h.session.init();
  await h.talk();
  await h.phone.until(() => finish, 6000);
  h.session.endConversation();
  finish(new Blob(['small'], { type: 'audio/ogg' }));
  await h.phone.advance(1000);
  assert.equal(sent, 0);
  h.session.dispose();
});

test('talking over an answer stops it at once, and its question can be followed up', async () => {
  const h = await midAnswer();
  h.heard.push('And in Lagos?');
  const from = h.phone.now();
  h.over();
  await h.phone.until(() => !h.phone.playing);
  assert.ok(h.phone.now() - from < 600, `${h.phone.now() - from} ms after the first sound`);
  // It may have paused at the first sign of a word. A moment later it is sure, and shows it.
  await h.phone.advance(200);
  assert.deepEqual([h.phone.playing, h.session.getSnapshot().phase], [false, 'listening']);
  await h.phone.until(() => h.phone.playing, 6000);
  assert.deepEqual(h.log.asked, ['When is the election?', 'And in Lagos?']);
  assert.deepEqual(h.log.earlier[1], ['When is the election?']);
  assert.equal(h.session.getSnapshot().answer, 'Answer to And in Lagos?');
  h.session.dispose();
});

test('a short sound pauses the answer; if it was no word, it goes on from the same place and nothing is sent', async () => {
  // 20 ms from the middle of a vowel: how a word begins, but then nothing follows.
  const scrap = () => {
    const whole = word(() => 0.5, 'wait', -20, { name: 'slt', rate: 1 });
    const from = Math.floor(whole.length / 2);
    return whole.slice(from, from + 320).map((v, i) => v * Math.min(1, i / 60, (320 - i) / 60));
  };
  const seen = { paused: 0, sent: 0 };
  for (let seed = 1; seed <= 150; seed += 1) {
    const h = await midAnswer({ seed: 400 + seed, phone: { echoDb: -35 } });
    const uploads = h.log.signals.length;
    let playback = null;
    let silent = 0; // frames of the present pause
    let longest = 0;
    let jumped = false;
    let was = null;
    h.phone.onFrame = () => {
      playback = h.phone.answer;
      silent = playback.paused ? silent + 1 : 0;
      longest = Math.max(longest, silent);
      if (was !== null && playback.at - was > FRAME) jumped = true; // skipped, or began again
      was = playback.at;
    };
    h.over([mmhmm, voicedCough, scrap, scrap, scrap][seed % 5](h.rnd));
    await h.phone.advance(3500);
    if (h.log.signals.length > uploads) seen.sent += 1; // the service would find no words in it
    else if (longest) {
      seen.paused += 1;
      assert.ok(longest * 32 <= 700, `silent for ${longest * 32} ms, seed ${seed}`);
      assert.deepEqual([h.phone.playing, h.session.getSnapshot().phase, jumped, h.log.asked.length], [true, 'speaking', false, 1], `seed ${seed}`);
    }
    h.session.dispose();
  }
  assert.ok(seen.paused >= 3, `only ${seen.paused} paused at all`);
  assert.ok(seen.sent <= 3, `${seen.sent} of 150 were sent`);
});

test('a command or a language is followed when a faint echo of the answer was written down with it', async () => {
  for (const [said, language, phase] of [['Wait', 'en', 'listening'], ['Stop.', 'en', 'listening'], ['Speak Hausa', 'ha', null]]) {
    const h = await midAnswer({ seed: 5, after: 3000, phone: { echoDb: -34 } });
    // Loud enough to be heard by the speech service, too faint for this phone to be known for it.
    assert.deepEqual([h.session.detector.echoes, h.session.detector.hearsItself], [true, false]);
    h.heard.push(`to When is the election ${said}`);
    h.over();
    await h.phone.until(() => h.log.signals.length === 2, 6000);
    await h.phone.advance(1000);
    assert.equal(h.session.getSnapshot().language, language, said);
    if (phase) assert.deepEqual([h.log.asked.length, h.phone.playing, h.session.getSnapshot().phase], [1, false, phase], said);
    h.session.dispose();
  }
});

test('a short word stops the answer and is sent once', async () => {
  for (const text of ['stop', 'wait', 'no']) {
    const h = await midAnswer({ seed: 77 });
    const uploads = h.log.signals.length;
    h.over(word(h.rnd, text, -21, { name: 'awb', rate: 1 }));
    await h.phone.advance(600);
    assert.deepEqual([h.phone.playing, h.log.signals.length, h.session.getSnapshot().phase], [false, uploads, 'listening'], text);
    await h.phone.until(() => h.log.signals.length > uploads, 3000);
    assert.equal(h.log.signals.length, uploads + 1, text);
    h.session.dispose();
  }
});

test('the recording of an interruption starts before its first word', async () => {
  const sizes = [];
  const h = await midAnswer({ deps: {
    transcribe: async (recording) => { sizes.push(recording.durationMs); return { transcript: 'When is the election?', language: 'en' }; },
  } });
  h.over(word(h.rnd, 'stop', -22, { name: 'slt_high', rate: 1 })); // 0.4 s
  await h.phone.until(() => sizes.length === 2, 5000);
  assert.ok(sizes[1] > 400 + 1200 + 150, `${sizes[1]} ms`); // the word, the pause and what came before
  h.session.dispose();
});

for (const words of ['Stop', 'Wait', 'Abeg wait']) {
  test(`"${words}" silences the answer and InfoTrust keeps listening`, async () => {
    const h = await midAnswer();
    h.heard.push(words);
    h.over();
    await h.phone.advance(4000);
    assert.deepEqual([h.phone.playing, h.session.getSnapshot().phase, h.phone.micOpen], [false, 'listening', true]);
    assert.equal(h.log.asked.length, 1);
    h.session.dispose();
  });
}

test('a cough or "mm-hmm" does not stop an answer, and an unclear sound lets it go on', async () => {
  const h = await midAnswer();
  h.over(cough(h.rnd));
  await h.phone.advance(1500);
  h.over(mmhmm(h.rnd));
  await h.phone.advance(1500);
  assert.deepEqual([h.phone.playing, h.log.signals.length], [true, 1]); // nothing was uploaded either
  h.heard.push('Okay.');
  h.over();
  await h.phone.until(() => !h.phone.playing);
  assert.equal(await h.phone.until(() => h.phone.playing, 4000), true); // resumed
  assert.equal(h.log.asked.length, 1);
  assert.equal(h.session.getSnapshot().phase, 'speaking');
  h.session.dispose();
});

test('a reply that arrives after its turn was interrupted is never shown or spoken', async () => {
  const waiting = [];
  const h = await midAnswer({ stayThinking: true, deps: {
    ask: (text, _language, _earlier, signal) => new Promise((resolve) => waiting.push({ text, signal, resolve })),
  } });
  assert.equal(h.session.getSnapshot().phase, 'thinking');
  h.heard.push('When is the governorship election?');
  h.over();
  await h.phone.until(() => waiting.length === 2, 5000);
  assert.deepEqual([waiting[0].signal.aborted, waiting[1].signal.aborted], [true, false]);
  const reply = (text) => ({ outcome: 'answered', display: [{ role: 'statement', text }], speech: { text, language: 'en', speech_token: 'x' } });
  waiting[0].resolve(reply('LATE'));
  await h.phone.advance(500);
  assert.deepEqual([h.session.getSnapshot().answer, h.phone.playing], ['', false]);
  waiting[1].resolve(reply('RIGHT'));
  await h.phone.advance(500);
  assert.deepEqual([h.session.getSnapshot().answer, h.phone.playing], ['RIGHT', true]);
  h.session.dispose();
});

test('a reply that arrives while someone may be interrupting waits until it is known', async () => {
  let resolve;
  const h = await midAnswer({ stayThinking: true, deps: { ask: () => new Promise((r) => { resolve = r; }) } });
  h.heard.push('Mm.');
  h.over();
  await h.phone.until(() => h.session.getSnapshot().phase === 'listening');
  resolve({ outcome: 'answered', display: [{ role: 'statement', text: 'Shown later' }], speech: { text: 'Said later', language: 'en', speech_token: 'x' } });
  await h.phone.advance(600);
  assert.deepEqual([h.session.getSnapshot().answer, h.phone.playing], ['', false]);
  assert.equal(await h.phone.until(() => h.phone.playing, 4000), true);
  assert.equal(h.session.getSnapshot().answer, 'Shown later');
  h.session.dispose();
});

test('going on after a pause joins one question instead of cutting it in two', async () => {
  const waiting = [];
  const h = harness({ deps: {
    transcribe: (recording, signal) => new Promise((resolve) => waiting.push({ recording, signal, resolve })),
  } });
  await h.session.init();
  await h.talk();
  assert.equal(waiting.length, 1);
  h.phone.sound(speech(h.rnd, 900, -22, { name: 'slt_high', rate: 1 }, 'abeg_wait'));
  await h.phone.until(() => waiting.length === 2, 5000);
  assert.equal(waiting[0].signal.aborted, true);
  assert.ok(waiting[1].recording.durationMs > waiting[0].recording.durationMs + 900);
  waiting[0].resolve({ transcript: 'When is the', language: 'en' });
  waiting[1].resolve({ transcript: 'When is the election in Lagos?', language: 'en' });
  await h.phone.advance(200);
  assert.deepEqual(h.calls.ask.map((item) => item.text), ['When is the election in Lagos?']);
  h.session.dispose();
});

test('tapping the orb interrupts, whether InfoTrust speaks or thinks', async () => {
  const h = await midAnswer();
  h.session.interrupt();
  assert.deepEqual([h.phone.playing, h.session.getSnapshot().phase, h.phone.micOpen], [false, 'listening', true]);
  h.session.dispose();
  const thinking = await midAnswer({ stayThinking: true, deps: { ask: () => new Promise(() => {}) } });
  thinking.session.interrupt();
  assert.equal(thinking.session.getSnapshot().phase, 'listening');
  thinking.session.dispose();
});

const REQUESTS = JSON.parse(readFileSync(new URL('./simulation/scenarios.json', import.meta.url))).requests;

test('over its greeting, a request is followed wherever it begins, and its own words never ask for a language', () => {
  const words = GREETING.split(' ');
  for (let from = 0; from < words.length; from += 1) {
    for (let to = from + 1; to <= words.length; to += 1) {
      const own = words.slice(from, to).join(' ');
      assert.equal(withoutOwnWords(own, GREETING, 1), '', own);
      // InfoTrust alone, heard rightly, or with any one word wrong or lost.
      const wrong = Array.from({ length: to - from }, (_, i) => ['in', 'lie', ''].map((word) => words.slice(from, to).with(i, word).join(' ').trim())).flat();
      for (const heard of [own, ...wrong]) for (const text of [heard, withoutOwnWords(heard, GREETING, 1)]) assert.equal(languageRequest(text), null, heard);
      for (const [language, texts] of Object.entries(REQUESTS)) {
        for (const text of texts) assert.equal(languageRequest(withoutOwnWords(`${own} ${text}`, GREETING, 1))?.language, language, `${own} + ${text}`);
      }
    }
  }
});

/** The greeting on a phone that hears itself. `over` breaks in; the service hears all of it. */
async function greetingWithEcho(seed, over, theirs, { wrong = false, taken = false } = {}) {
  const rnd = random(9000 + seed);
  const words = GREETING.split(' ');
  const lasts = 7000;
  let began = 0;
  const h = harness({
    seed: 9000 + seed,
    phone: { echoDb: rnd.between(-40, -16), echoDelay: rnd.pick([20, 60, 120, 250]) },
    deps: {
      checkStatus: async () => ({ available: true, replies: { greeting: HELLO } }),
      play: () => { began = h.phone.now(); return h.phone.play(speech(rnd, lasts, -20, { name: 'slt', rate: 1 })); },
      transcribe: async () => {
        h.uploads += 1;
        // As far as InfoTrust had come. The service may also get one of its words wrong.
        const said = Math.max(4, Math.ceil(((h.brokeInAt - began) / lasts) * words.length));
        const own = words.slice(rnd.int(0, 3), said);
        if (wrong) own[rnd.int(0, own.length - 1)] = rnd.pick(['in', 'lie', 'who']);
        return { transcript: [...own, ...theirs].join(' '), language: 'en', language_clear: true };
      },
    },
  });
  h.uploads = 0;
  await h.session.init();
  void h.session.greet();
  assert.ok(await h.phone.until(() => h.phone.playing, 5000));
  await h.phone.advance(rnd.between(1500, 5500));
  h.brokeInAt = h.phone.now();
  if (over) h.phone.sound(over(rnd));
  const { push } = SpeechDetector.prototype;
  if (taken) { // the detector is wrong: whatever it hears now, it takes for speech
    SpeechDetector.prototype.push = function wrong(...args) {
      const heard = push.apply(this, args);
      const now = h.phone.now() - h.brokeInAt;
      return heard.sound && now > 100 && now < 500 ? { ...heard, speech: true, since: 4 } : heard;
    };
  }
  try {
    await h.phone.advance(over ? 6500 : lasts);
  } finally {
    SpeechDetector.prototype.push = push;
  }
  const snap = h.session.getSnapshot();
  h.session.dispose();
  return { language: snap.language, uploads: h.uploads, tap: snap.tapToInterrupt, asked: h.calls.ask.length };
}

test('a language asked for over the greeting is followed on a phone that hears itself', async () => {
  let interrupted = 0;
  for (const [i, request] of [['Speak', 'Hausa'], ['Hausa'], ['Speak', 'Pidgin'], ['Yoruba'], ['Speak', 'Igbo'], ['Igbo']].entries()) {
    for (let seed = 1; seed <= 6; seed += 1) {
      const got = await greetingWithEcho(10 * i + seed, (rnd) => speech(rnd, 900, -21, undefined, 'abeg_wait'), request);
      if (!got.uploads) continue; // this phone turned to tapping before anyone spoke
      interrupted += 1;
      assert.equal(got.language, languageRequest(request.join(' ')).language, `${request.join(' ')}, seed ${seed}`);
    }
  }
  assert.ok(interrupted >= 30, `${interrupted} of 36 were heard`);
});

test('its own greeting never sets the language or asks a question, alone or with a cough or a hum over it', async () => {
  const recorded = { nobody: 0, voicedCough: 0, mmhmm: 0 };
  for (let seed = 1; seed <= 100; seed += 1) {
    const over = [null, voicedCough, voicedCough, mmhmm, mmhmm][seed % 5];
    const { language, uploads, asked } = await greetingWithEcho(100 + seed, over, [], { wrong: seed % 2 === 0, taken: over !== null });
    recorded[over?.name ?? 'nobody'] += uploads;
    assert.deepEqual([language, asked], [null, 0], `seed ${seed}, ${over?.name}`);
  }
  assert.equal(recorded.nobody, 0);
  // Not because the detector kept them out: here they did reach the service.
  assert.ok(recorded.voicedCough >= 30 && recorded.mmhmm >= 30, JSON.stringify(recorded));
});

test('InfoTrust does not interrupt itself, and asks for a tap where it hears itself too loudly', async () => {
  for (const [echoDb, tap] of [[-40, false], [-25, false], [-5, true]]) {
    const h = await midAnswer({ phone: { echoDb, echoDelay: 120 }, after: 7000 });
    assert.deepEqual([h.phone.playing, h.log.signals.length, h.session.getSnapshot().tapToInterrupt], [true, 1, tap], `${echoDb} dB`);
    h.session.dispose();
  }
});

test('without echo cancellation only a tap interrupts', async () => {
  const h = await midAnswer({ phone: { echoCancelled: false } });
  assert.equal(h.session.getSnapshot().tapToInterrupt, true);
  h.over();
  await h.phone.advance(2500);
  assert.equal(h.phone.playing, true);
  h.session.interrupt();
  assert.equal(h.phone.playing, false);
  h.session.dispose();
});

test('a tap that comes just after the answer ended does not close the microphone', async () => {
  const h = harness();
  await h.session.init();
  await h.turn();
  await h.phone.until(() => h.session.getSnapshot().phase === 'listening', 20_000);
  await h.phone.advance(200);
  h.session.tap();
  assert.deepEqual([h.session.getSnapshot().phase, h.phone.micOpen], ['listening', true]);
  await h.phone.advance(1000);
  h.session.tap();
  assert.deepEqual([h.session.getSnapshot().phase, h.phone.micOpen], ['idle', false]);
  h.session.dispose();
});

test('a hum while InfoTrust waits for a question is not a question', async () => {
  const h = harness({ transcript: 'Mm-hmm.' });
  await h.session.init();
  await h.turn();
  assert.deepEqual([h.calls.ask.length, h.session.getSnapshot().phase, h.session.getSnapshot().message], [0, 'listening', null]);
  h.session.dispose();
});

test('"Send now" in silence sends nothing', async () => {
  const h = harness();
  await h.session.init();
  await h.session.start();
  await h.phone.until(() => h.session.getSnapshot().phase === 'listening', 20_000);
  await h.phone.advance(2000);
  h.session.finish();
  await h.phone.advance(2000);
  assert.deepEqual([h.calls.transcribe.length, h.session.getSnapshot().message, h.phone.micOpen], [0, NO_SPEECH, false]);
  h.session.dispose();
});

test('sound that is not speech is never uploaded, and "Send now" is the person’s own choice', async () => {
  const h = harness({ phone: { noise: 'hum', noiseDb: -42 }, deps: { noSpeechMs: 60000 } });
  await h.session.init();
  await h.session.start();
  for (let i = 0; i < 5; i += 1) {
    h.phone.sound(cough(h.rnd));
    await h.phone.advance(1500);
  }
  assert.equal(h.calls.transcribe.length, 0);
  h.session.finish();
  await settle();
  assert.equal(h.calls.transcribe.length, 1);
  h.session.dispose();
});

test('words nobody could make out are asked for again with the microphone still open', async () => {
  const h = harness({ transcript: ' ' });
  await h.session.init();
  await h.turn();
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message, h.phone.micOpen], ['listening', NOT_CAUGHT, true]);
  h.session.dispose();
});

test('a speech service that fails once is tried again with the same recording', async () => {
  let failures = 1;
  const sent = [];
  const h = harness({ deps: { transcribe: async (recording) => {
    sent.push(recording.audio);
    if (failures-- > 0) throw Object.assign(new Error('provider'), { code: 'VOICE_PROVIDER_ERROR' });
    return { transcript: 'When do polls open?', language: 'en' };
  } } });
  await h.session.init();
  await h.turn();
  assert.deepEqual([sent.length, sent[0] === sent[1], h.calls.ask.length], [2, true, 1]);
  failures = 2; // still failing: say so, once
  await h.turn();
  assert.deepEqual([sent.length, h.session.getSnapshot().phase, h.phone.micOpen], [4, 'error', false]);
  h.session.dispose();
});

test('a service that never replies is given up on, and an unplugged microphone is reported', async () => {
  const h = harness({ deps: { transcribe: () => new Promise(() => {}), requestMs: 8000 } });
  await h.session.init();
  await h.talk();
  await h.phone.advance(8500);
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message], ['error', voiceFailureMessage('VOICE_PROVIDER_TIMEOUT')]);
  await h.session.start();
  h.phone.unplug();
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().message, h.phone.micOpen], ['error', MIC_FAILED, false]);
  h.session.dispose();
});

// --- Tapping a question, or yes and no --------------------------------------------------------

const PREPARED = {
  en: { questions: ['When is the presidential election?', 'What time does voting start and end?'], yes: 'Yes', no: 'No' },
  ha: { questions: ['Yaushe ne zaɓen shugaban ƙasa?', 'Da ƙarfe nawa ake fara zaɓe kuma a ƙare?'], yes: 'Eh', no: "A'a" },
};
const withQuestions = (deps = {}) => multilingual({ checkStatus: async () => ({ available: true, replies: REPLIES, prepared: PREPARED }), ...deps });
const done = (h) => h.phone.until(() => !['thinking', 'speaking'].includes(h.session.getSnapshot().phase), 10000);

test('a question can be tapped before anything is said, and no microphone is opened for it', async () => {
  const h = withQuestions();
  assert.deepEqual(h.session.getSnapshot().questions, []);
  await h.session.loadQuestions();
  assert.deepEqual([h.session.getSnapshot().questions, h.session.getSnapshot().phase], [PREPARED.en.questions, 'idle']);
  h.session.choose(PREPARED.en.questions[1]);
  await done(h);
  const snap = h.session.getSnapshot();
  assert.deepEqual([h.sent.texts, h.sent.ask, h.sent.transcribe], [[PREPARED.en.questions[1]], ['en'], 0]);
  assert.deepEqual([snap.phase, snap.transcript, snap.turns, snap.language], ['idle', PREPARED.en.questions[1], 1, 'en']);
  assert.deepEqual([h.phone.opened, h.phone.micOpen], [0, false], 'a tap on a question is no leave to listen');
  assert.deepEqual(snap.questions, [], 'the answer is on the screen');
  // The orb still starts a conversation, in the language that is known by now.
  await h.speak('And in Lagos?', 'en', true);
  assert.deepEqual([h.phone.opened, h.sent.texts.at(-1), h.sent.expected], [1, 'And in Lagos?', ['en']]);
  h.session.dispose();
});

test('tapping a question works when the microphone is blocked', async () => {
  const h = withQuestions({ createMic: () => ({ open: async () => { throw Object.assign(new Error('no'), { name: 'NotAllowedError' }); }, close() {} }) });
  await h.session.loadQuestions();
  await h.session.start();
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().questions], ['error', PREPARED.en.questions]);
  h.session.choose(PREPARED.en.questions[0]);
  await done(h);
  assert.deepEqual([h.session.getSnapshot().phase, h.session.getSnapshot().answer !== ''], ['idle', true]);
  h.session.dispose();
});

test('the questions come back, in the language of the conversation, when somebody was not heard', async () => {
  const h = withQuestions();
  await h.speak('Yaushe ne zaɓen gwamna?', 'ha', true, true);
  assert.deepEqual(h.session.getSnapshot().questions, [], 'they are no help beside a good answer');
  await h.speak('Ik bouw niet.', 'ha', false, false);
  assert.deepEqual([h.sent.spoken.at(-1), h.session.getSnapshot().questions], ['again ha', PREPARED.ha.questions]);
  h.session.choose(PREPARED.ha.questions[0]);
  await done(h);
  assert.deepEqual([h.sent.texts.at(-1), h.sent.ask.at(-1)], [PREPARED.ha.questions[0], 'ha']);
  assert.deepEqual([h.session.getSnapshot().questions, h.session.getSnapshot().phase, h.phone.micOpen], [[], 'listening', true]);
  h.session.dispose();
});

test('a tapped question stops what InfoTrust was saying or working out', async () => {
  const h = withQuestions();
  let late;
  const { ask } = h.session.deps;
  h.session.deps.ask = (text, ...rest) => (text === 'Who won?' ? new Promise((resolve) => { late = resolve; }) : ask(text, ...rest));
  await h.session.loadQuestions();
  h.session.snap = { ...h.session.snap, questions: ['Who won?', ...PREPARED.en.questions] };
  h.session.choose('Who won?');
  await settle();
  h.session.snap = { ...h.session.snap, questions: PREPARED.en.questions };
  h.session.choose(PREPARED.en.questions[0]);
  await done(h);
  late({ outcome: 'answered', display: [{ role: 'statement', text: 'Somebody won.' }], speech: null });
  await settle();
  assert.equal(h.session.getSnapshot().transcript, PREPARED.en.questions[0]);
  assert.ok(!h.session.getSnapshot().answer.includes('Somebody won'));
  assert.deepEqual(h.sent.spoken, ['answer in en']);
  h.session.dispose();
});

test('only the listed questions can be tapped, and an older server lists none', async () => {
  const h = withQuestions();
  await h.session.loadQuestions();
  h.session.choose('Who should I vote for?');
  h.session.confirm(true); // nothing was asked back
  await settle();
  assert.deepEqual([h.sent.texts, h.session.getSnapshot().phase], [[], 'idle']);
  h.session.dispose();
  const older = multilingual();
  await older.session.loadQuestions();
  assert.deepEqual([older.session.getSnapshot().questions, older.session.getSnapshot().yesNo], [[], null]);
  older.session.dispose();
  const off = withQuestions({ checkStatus: async () => ({ available: false, code: 'VOICE_NOT_CONFIGURED', prepared: PREPARED }) });
  await off.session.loadQuestions();
  assert.deepEqual([off.session.getSnapshot().questions, off.session.getSnapshot().phase], [[], 'idle']);
  off.session.dispose();
});

test('"Did you mean…?" is answered by tapping yes or no, in its own language', async () => {
  for (const yes of [true, false]) {
    const h = unsure();
    h.session.deps.checkStatus = async () => ({ available: true, replies: REPLIES, prepared: PREPARED });
    await h.speak(h.near, 'ha', true);
    assert.deepEqual([h.session.getSnapshot().yesNo, h.session.getSnapshot().questions], [PREPARED.ha, []]);
    h.session.confirm(yes);
    await done(h);
    assert.deepEqual(h.sent.texts, yes ? [h.near, MEANT.question] : [h.near]);
    assert.equal(h.sent.spoken.at(-1), yes ? 'answer in ha' : 'again ha');
    assert.equal(h.session.getSnapshot().yesNo, null);
    assert.deepEqual(h.session.getSnapshot().questions, yes ? [] : PREPARED.ha.questions, 'after a no, the five questions are the way out');
    h.session.confirm(true); // a second tap does nothing
    await settle();
    assert.equal(h.sent.texts.length, yes ? 2 : 1);
    h.session.dispose();
  }
});
