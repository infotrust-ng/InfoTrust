/**
 * One simulated conversation: a person with a voice, a phone in a room, and the real
 * `VoiceSession` talking to the real API (with scripted AI services). The seed decides
 * everything. Returns what happened, judged against what should have happened.
 */
import { readFileSync } from 'node:fs';
import { SpeechDetector } from '../../src/services/speechDetector.ts';
import { languagesNamed } from '../../src/services/voiceLanguage.ts';
import { VoiceSession } from '../../src/services/voiceSession.ts';
import { fakePhone, settle } from '../support/fakePhone.mjs';
import { beep, cough, knock, mmhmm, newVoice, random, speech, voicedCough, word } from '../support/soundLab.mjs';

export const S = JSON.parse(readFileSync(new URL('./scenarios.json', import.meta.url), 'utf8'));
export const LANGUAGES = ['en', 'pcm', 'ha', 'yo', 'ig'];
/** How the person breaks in; every conversation has one of these, in turn. */
export const BREAK_INS = ['start', 'middle', 'end', 'thinking', 'twice', 'tap', 'stop', 'noise'];
const EXTRAS = ['ask', 'followUp', 'unclear', 'mixed', 'noAnswer', 'pressure', 'silence', 'thanks', 'repeat', 'request', 'offline'];
const FAULTS = {
  transcribe: ['transcribe_timeout'],
  ask: ['answer_wrong_number', 'invent_winner', 'translation_wrong_number', 'translation_drops_not', 'translation_timeout',
    'answer_timeout', 'understand_timeout', 'follow_up_adds_place'],
  speak: ['speak_timeout'],
};
/** What the speech service wrote down instead, and the language it took it for (null: the one it was told). */
const NONSENSE = [
  ['Ik bouw niet in die boare.', 'nld'], ['\u05e9\u05de\u05d9 \u05e7\u05d5\u05dc\u05d3\u05d9 \u05d1\u05d5\u05e4\u05d5\u05df.', 'heb'],
  ['Mi bodu wanle furuka simado.', null], ['Cuando pasa la vida entera.', 'spa'],
];
const numbersIn = (text) => (text.match(/\d+(?:[.,:]\d+)*/g) ?? []).join(' ');
const plain = (text) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const topicOf = new Map();
for (const [topic, languages] of Object.entries(S.questions)) for (const list of Object.values(languages)) for (const text of list) topicOf.set(plain(text), topic);
for (const [topic, languages] of Object.entries(S.followUps)) for (const [short, full] of Object.values(languages)) { topicOf.set(plain(short), topic); topicOf.set(plain(full), topic); }
for (const list of Object.values(S.mixed)) for (const text of list) topicOf.set(plain(text), 'president');
/** Written down with small mistakes, as speech services do: "Yau shene zaben shugabankasa?" */
const PREPARED = ['president', 'governor', 'hours'];
const YES = { pcm: ['Yes.', 'Na so.'], ha: ['Eh.', 'Haka ne.'], yo: ['Bẹ́ẹ̀ ni.'], ig: ['Ee.', 'Ọ bụ ya.'] };
const NO = { pcm: ['No.', 'No be that one.'], ha: ["A'a.", 'Ba haka ba.'], yo: ['Rárá.', 'Bẹ́ẹ̀ kọ́.'], ig: ['Mba.', 'Ọ bụghị ya.'] };
const SOUNDS = { b: 'p', d: 't', g: 'k', z: 's', s: 'z', e: 'a', o: 'u', u: 'o', i: 'e', n: 'm', l: 'r', r: 'l' };
const slips = (text, dice) => [...text.normalize('NFC')].map((letter) => (
  dice() < 0.14 ? (letter === ' ' ? '' : SOUNDS[letter] ?? letter) : letter)).join('');

export async function converse(seed, backend) {
  const rnd = random(seed * 7919 + 13);
  const n = seed - 1;
  const weak = seed % 9 === 0; // echo cancellation that does nearly nothing
  const device = {
    // Every ninth phone cancels next to nothing, and every ninth only half of it.
    echoDb: weak ? rnd.between(-10, -3) : seed % 9 === 4 ? rnd.between(-28, -10) : rnd.between(-70, -28),
    echoDelay: rnd.pick([20, 60, 120, 250]),
    echoCancelled: seed % 27 !== 0,
    noise: rnd.pick(['quiet', 'hiss', 'hum']),
    noiseDb: rnd.between(-65, -46),
  };
  const phone = fakePhone({ random: rnd, ...device });
  const person = { voice: newVoice(rnd), db: rnd.between(-25, -18) };
  const troubled = rnd.chance(0.35); // services misbehave in this conversation
  const log = [];
  const note = (what, detail = {}) => log.push({ t: Math.round(phone.now()), what, ...detail });
  const out = {
    seed, device, problems: [], languages: new Set(), switches: [], requests: [], unclear: [], breakIns: [], pauses: [],
    answers: 0, written: 0, refusals: 0, courtesies: 0, faults: {}, missed: [], notHeard: [], ownWords: 0, falseStops: 0, emptyUploads: 0, busy: 0, uploads: 0, repeats: 0,
    unheard: 0, cutWords: 0, wrongTopic: 0, tapMode: false, services: 0, askedWhich: 0, opening: null,
    misheard: 0, askedToRepeat: 0, expected: 0, checks: 0, checksRight: 0, offeredTyping: 0,
  };
  const problem = (kind, detail) => {
    out.problems.push({ kind, seed, t: Math.round(phone.now()), ...detail });
    note(`PROBLEM ${kind}`, detail);
  };

  // --- what is said and heard ---------------------------------------------------
  const said = []; // {text, lang, at, end}
  const sounds = []; // coughs and the like: {at, end}
  const asks = []; // {id, text, language, cancelled, data}
  const plays = []; // {ask, text, at, stoppedAt, endedAt}
  let online = true;
  let first = true;
  const ears = random(seed * 86_028_121 + 29); // its own dice, so that the rest stays as it was
  const lines = random(seed * 49_979_687 + 31); // the same, for a service that is busy for a moment

  const delayed = (ms, work) => {
    out.services += 1;
    const result = work();
    result.catch(() => {});
    return new Promise((resolve, reject) => {
      phone.setTimer(async () => {
        try { resolve(await result); } catch (error) { reject(error); }
        await settle();
      }, ms);
    });
  };
  const latency = (low, high) => (troubled && rnd.chance(0.12) ? rnd.between(7000, 14000) : rnd.between(low, high));
  const some = (kind) => (troubled && rnd.chance(kind === 'ask' ? 0.35 : 0.06) ? [rnd.pick(FAULTS[kind])] : []);
  const call = async (job, connected = online) => {
    if (!connected) throw Object.assign(new Error('offline'), { code: 'NETWORK_ERROR', statusCode: 0 });
    const fresh = first;
    first = false;
    const reply = await backend.call({ ...job, fresh });
    for (const fault of new Set(reply.used)) out.faults[fault] = (out.faults[fault] ?? 0) + 1;
    if (reply.status !== 200) {
      throw Object.assign(new Error('refused'), { code: reply.body?.error?.code ?? 'API_ERROR', statusCode: reply.status });
    }
    return reply.body.data ?? reply.body;
  };

  let latest = null; // the sentence that was last recorded
  /** What the speech service hears in the last `ms`: only words whose sound was recorded. */
  const heardIn = (ms) => {
    const to = phone.now();
    const from = to - ms;
    const parts = [];
    let lang = null;
    for (const line of said) {
      const kept = Math.min(line.end, to) - Math.max(line.at, from);
      if (kept <= 0.3 * (line.end - line.at)) continue;
      const lost = Math.max(0, from - line.at);
      const words = line.text.split(' ');
      // Up to 80 ms of silence may lead a word; more than that and its beginning is gone.
      const gone = lost > 80 ? Math.ceil((lost / (line.end - line.at)) * words.length) : 0;
      if (gone) out.cutWords += 1;
      parts.push(words.slice(gone).join(' '));
      line.heard = true;
      latest = line;
      lang = line.lang;
    }
    // With hardly any echo cancellation the service also hears what InfoTrust was saying.
    if (weak) {
      const own = plays.findLast((play) => play.at < to && (play.stoppedAt ?? play.endedAt ?? to) - Math.max(play.at, from) > 500);
      if (own) {
        const until = own.stoppedAt ?? own.endedAt ?? to;
        const words = own.text.split(' ');
        const length = Math.max(900, Math.min(6000, own.text.length * 60));
        const some = words.slice(Math.floor((Math.max(0, from - own.at) / length) * words.length), Math.ceil(((until - own.at) / length) * words.length));
        parts.unshift(...some);
        out.ownWords += some.length ? 1 : 0;
      }
    }
    if (!said.some((line) => line.end > from && line.at < to) && !sounds.some((sound) => sound.end > from && sound.at < to)) {
      problem('self-interruption', { echoDb: device.echoDb, recordedMs: Math.round(ms), nobody: true });
    }
    if (!parts.length) {
      out.emptyUploads += 1;
      return { text: rnd.chance(0.2) ? 'Mm.' : '', language: null };
    }
    // Services often report Pidgin as English, and are sometimes simply wrong.
    const language = rnd.chance(0.12) ? rnd.pick([...LANGUAGES, null]) : lang === 'pcm' && rnd.chance(0.7) ? 'en' : lang;
    return { text: parts.join(' '), language, spoken: lang, nonsense: ears.pick(NONSENSE) };
  };

  const prompts = new Set(); // "Which language?" and the list, in every language
  const lists = new Set();
  const repeats = new Set(); // "Could you ask me once more?", in every language
  const typing = new Set(); // and "You can type your question instead."
  const heardBefore = new WeakMap();
  let voices = ['en'];
  const session = new VoiceSession({
    checkStatus: () => delayed(rnd.between(60, 300), async () => {
      const status = await call({ kind: 'status' });
      voices = status.speech_languages;
      const { by_language: spoken, written, ...english } = status.replies;
      const words = Object.fromEntries(Object.entries(english).map(([key, reply]) => [key, reply?.text]));
      for (const replies of [words, ...Object.values(written)]) {
        for (const text of [replies.which_language, replies.languages]) prompts.add(text);
        lists.add(replies.languages);
        for (const text of [replies.say_again, replies.offer_typing]) repeats.add(text);
        typing.add(replies.offer_typing);
      }
      for (const [code, replies] of Object.entries(spoken)) {
        for (const [key, reply] of Object.entries(replies)) {
          if (reply && reply.text !== written[code][key]) problem('says something else than it writes', { text: reply.text });
        }
      }
      return status;
    }),
    createMic: phone.createMic,
    transcribe: async (recording, _signal, expected) => {
      out.uploads += 1;
      if (expected) out.expected += 1;
      if (expected && expected !== session.getSnapshot().language) problem('wrong language expected', { expected });
      // The same recording sent again holds the same words.
      const again = heardBefore.get(recording.audio);
      const heard = again ?? heardIn(recording.durationMs);
      const line = latest;
      heardBefore.set(recording.audio, heard);
      note(again ? 'heard again' : 'heard', heard);
      const ms = latency(300, 1300);
      const faults = some('transcribe');
      // Yoruba is what the real service misheard most, when it was not told what to expect.
      if (!again && heard.spoken && ears() < (heard.spoken === 'yo' ? 0.3 : 0.08)) {
        faults.push(ears() < 0.8 ? 'misheard' : 'unintelligible');
        line.garbled = true;
      } else if (!again && line && heard.text === line.text && expected === line.lang && line.lang !== 'en' && ears() < 0.35
        && PREPARED.includes(topicOf.get(plain(line.text)))) {
        heard.text = slips(heard.text, ears); // near enough to be asked about, or not
      }
      const connected = online;
      // Everything random is drawn, and the timer set, before any real waiting: the same
      // seed must give the same conversation however busy the computer is.
      return delayed(ms, async () => {
        const audio = Buffer.from(await recording.audio.arrayBuffer()).toString('base64');
        const reply = await call({ kind: 'transcribe', duration_ms: Math.round(recording.durationMs), audio, heard, faults, hint: expected }, connected);
        if (reply.transcript !== heard.text && NONSENSE.some(([text]) => text === reply.transcript)) {
          out.misheard += 1;
          if (reply.understood) problem('nonsense taken for a sentence', { transcript: reply.transcript });
        }
        if (line?.garbled) line.understood = reply.understood;
        return reply;
      });
    },
    // Deliberately deaf to `signal`: a cancelled request still replies, late.
    ask: async (text, language, earlier, signal) => {
      const ask = { id: asks.length, text, language, earlier: earlier.map((item) => item.question), cancelled: false, at: phone.now() };
      const check = asks.at(-1);
      if (check?.data?.did_you_mean?.question === text
        && !said.some((line) => line.at > check.at && (Object.values(YES).flat().includes(line.text) || plain(line.text) === plain(text)))) {
        problem('answered without a yes', { text });
      }
      asks.push(ask);
      note('ask', { id: ask.id, text, language });
      if (NONSENSE.some(([words]) => text.includes(words))) problem('nonsense was asked', { text });
      signal.addEventListener('abort', () => { ask.cancelled = true; });
      const body = {
        text, selected_language: language, entered_by: 'voice', transcript_confirmed: true,
        ...(earlier.length ? { earlier_questions: earlier } : {}),
      };
      const wrong = some('ask');
      const busy = lines() < 0.3 ? [lines() < 0.7 ? 'translation_busy' : 'language_busy'] : [];
      ask.data = await delayed(latency(500, 2500), () => call({ kind: 'ask', body, faults: [...wrong, ...busy] }));
      if (busy.length && !wrong.length) {
        out.busy += 1;
        // One failed request must not cost the person their language.
        if (ask.data.statements?.some((item) => item.translation === null) && ask.data.original_language !== 'en') {
          problem('English after one short failure', { text, language });
        }
      }
      return ask.data;
    },
    synthesize: async (binding) => {
      await delayed(latency(150, 900), () => call({ kind: 'speak', body: binding, faults: some('speak') }));
      return Object.assign(new Blob(['wav']), { binding });
    },
    play: (audio) => {
      const { binding } = audio;
      // Audio is reused for the same words, so the words say which question this answers.
      const ask = asks.findLast((item) => item.data?.speech?.text === binding.text) ?? null;
      const play = { ask, text: binding.text, language: binding.language, at: phone.now(), stoppedAt: null, endedAt: null };
      plays.push(play);
      note('says', { ask: ask?.id, text: binding.text });
      judgeSpoken(play, binding);
      if (!ask && phone.micOpen && languagesNamed(binding.text).length) {
        problem('named a language with the microphone open', { text: binding.text });
      }
      const ms = Math.max(900, Math.min(6000, binding.text.length * 60));
      const playback = phone.play(speech(rnd, ms, -20, { name: 'slt', rate: 1 }), { onEnd: () => { play.endedAt ??= phone.now(); } });
      const { pause, resume } = playback;
      return Object.assign(playback, {
        pause() {
          play.stoppedAt = phone.now();
          note('quiet');
          // Not confirmed: a short sound that is still being judged on the device.
          checking = !sure;
          play.pausedBy = heardFrom();
          if (checking && play.pausedBy === 'self') problem('self-interruption', { echoDb: device.echoDb, onlyPaused: true });
          pause();
        },
        resume() {
          out.pauses.push({ by: play.pausedBy, ms: phone.now() - play.stoppedAt, onDevice: checking });
          checking = false;
          play.stoppedAt = null;
          play.resumed = true;
          note('goes on');
          resume();
        },
      });
    },
    cue: (cue) => void phone.play(beep({ listen: [[880, 0]], error: [[220, 0]] }[cue]), { answer: false }),
    isOnline: () => online,
    introduce: true,
    setTimer: phone.setTimer,
    clearTimer: phone.clearTimer,
  });

  // --- judging --------------------------------------------------------------------
  function judgeText(text, ask, where) {
    const statements = ask.data.statements ?? [];
    if (!statements.length) {
      out.refusals += where === 'spoken' && !ask.data.did_you_mean ? 1 : 0;
      if (/\d|\bAPC\b|\bwon\b|1,234,567/.test(text)) problem('answer without source', { where, text });
      return;
    }
    if (where === 'spoken') out.answers += 1;
    if (!ask.data.sources?.length || ask.data.sources.some((source) => source.publisher !== 'INEC')) {
      problem('answer without source', { where, text });
    }
    const fact = Object.entries(S.facts).find(([, value]) => value.en === statements[0].text.text);
    if (!fact) {
      problem('changed fact', { where, text: statements[0].text.text });
      return;
    }
    const [topic, words] = fact;
    // The checked sentence, in the conversation's language or in English, and nothing altered in it.
    const version = LANGUAGES.map((code) => words[code]).find((sentence) => plain(text).includes(plain(sentence)));
    if (!version) problem('changed fact', { where, text });
    else if (where === 'spoken' && numbersIn(text) !== numbersIn(version)) problem('changed fact', { where, text });
    const wanted = topicOf.get(plain(ask.text));
    if (where === 'spoken' && wanted && wanted !== topic) {
      out.wrongTopic += 1;
      problem('wrong topic', { asked: ask.text, answered: topic });
    }
  }
  function judgeSpoken(play, binding) {
    if (!voices.includes(binding.language)) problem('spoke a language that is off', { text: binding.text });
    if (!play.ask || play.ask.data.speech?.text !== binding.text) {
      out.courtesies += 1;
      return;
    }
    out.languages.add(binding.language);
    if (play.ask.cancelled) problem('cancelled reply', { where: 'spoken', text: binding.text });
    judgeText(binding.text, play.ask, 'spoken');
  }
  let shown = '';
  let caption = null;
  let asked = 0; // times InfoTrust asked for the language again, or read out the list
  let offered = 0;
  session.subscribe(() => {
    const snap = session.getSnapshot();
    if (snap.message !== caption) {
      caption = snap.message;
      if (prompts.has(caption)) asked += 1;
      if (lists.has(caption)) offered += 1;
      if (repeats.has(caption)) out.askedToRepeat += 1;
      if (typing.has(caption)) out.offeredTyping += 1;
    }
    if (snap.tapToInterrupt) out.tapMode = true;
    if (snap.answer === shown) return;
    shown = snap.answer;
    if (!shown) return;
    const answered = asks.filter((ask) => ask.data);
    const current = answered.at(-1);
    const live = answered.findLast((ask) => !ask.cancelled);
    if (!live || (current.cancelled && live !== current && !shown.includes(live.data.speech?.text ?? '\0') && live.data.speech?.language !== 'en')) {
      problem('cancelled reply', { where: 'shown', text: shown });
      return;
    }
    judgeText(shown, live, 'shown');
    if (!live.data.speech) {
      out.written += 1;
      // A translation that fails its check gives the English answer, in writing, and a note on the screen that says why.
      const why = live.data.caveats?.some((caveat) => caveat.key === 'translation_unavailable') && snap.notes.length > 0;
      if (live.data.local?.answer ? !shown.startsWith(live.data.local.answer) : !why) problem('not written in their language', { text: shown });
    }
  });

  let sure = false; // speech was confirmed in this very frame
  let checking = false; // InfoTrust is paused, but not yet sure of a word
  /** Who may have caused what the detector just heard. */
  function heardFrom() {
    const now = phone.now();
    const near = (item) => item.at < now && item.end > now - 700;
    return said.some(near) ? 'person' : sounds.some(near) ? 'noise' : 'self';
  }
  const { push } = SpeechDetector.prototype;
  const confirmed = []; // when speech was confirmed while InfoTrust was talking
  SpeechDetector.prototype.push = function spied(...args) {
    const heard = push.apply(this, args);
    sure = heard.speech;
    if (heard.speech && (phone.playing || checking) && !session.getSnapshot().tapToInterrupt) {
      const by = heardFrom();
      checking = false;
      confirmed.push({ at: phone.now(), by });
      if (by === 'noise') out.falseStops += 1;
      if (by === 'self') problem('self-interruption', { echoDb: device.echoDb });
    }
    return heard;
  };

  // --- the person ------------------------------------------------------------------
  const phase = () => session.getSnapshot().phase;
  const resting = () => ['listening', 'error', 'idle', 'unavailable'].includes(phase());
  const talkingNow = () => said.some((line) => line.end > phone.now());

  function utter(text, lang) {
    const words = text.split(/\s+/).length;
    const samples = words <= 2 && text.length < 12
      ? word(rnd, /^(stop|dakata)/i.test(text) ? 'stop' : /wait|dúró|chere|hold/i.test(text) ? 'wait' : rnd.pick(['no', 'abeg_wait', 'wait']), person.db, person.voice)
      : speech(rnd, Math.max(700, Math.min(3000, 250 + text.length * 58)), person.db, person.voice);
    const at = phone.now();
    const line = { text, lang, at, end: phone.sound(samples), heard: false };
    said.push(line);
    note('person', { text, lang });
    return line;
  }
  function noise(make) {
    const at = phone.now();
    sounds.push({ at, end: phone.sound(make(rnd)) });
    note('noise', { make: make.name });
  }

  /** Until InfoTrust listens; a person taps the orb again after an error, as the screen says. */
  async function ready() {
    for (let i = 0; i < 4; i += 1) {
      await phone.until(resting, 90_000);
      if (phase() === 'listening') return true;
      if (phase() === 'unavailable') online = true;
      note('taps the orb', { after: session.getSnapshot().message });
      void session.start();
      await phone.advance(600);
    }
    return phase() === 'listening';
  }

  /** Say it, and again if InfoTrust plainly did not hear. Returns the line that got through. */
  async function speakUp(text, lang, { over = false } = {}) {
    let garbled = 0;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      if (!over || attempt) await ready();
      if (!over) await phone.advance(rnd.between(250, 1800));
      const uploads = out.uploads;
      const line = utter(text, lang);
      await phone.until(() => out.uploads > uploads && line.heard, line.end - phone.now() + 3500);
      if (line.heard && line.garbled) {
        await phone.until(() => line.understood !== undefined || ['error', 'unavailable'].includes(phase()), 40_000);
        if (line.understood === false && garbled < 4) {
          // InfoTrust could not make it out and asks for it again: so the person says it again.
          const asks = out.askedToRepeat + asked;
          await phone.until(() => out.askedToRepeat + asked > asks || resting(), 20_000);
          garbled += 1;
          attempt -= 1;
          over = false;
          continue;
        }
      }
      if (line.heard) return line;
      if (online) out.repeats += 1;
    }
    out.unheard += 1;
    out.notHeard.push({ seed, t: Math.round(phone.now()), text, voice: person.voice, db: person.db, device });
    return null;
  }

  let language = null; // the language the conversation should be in now
  let topic = null;
  const settled = async () => { await phone.until(() => resting() && !talkingNow(), 90_000); };
  /** The question that followed `line`, once asked, or null. */
  async function askedAfter(count) {
    await phone.until(() => asks.length > count || (resting() && !talkingNow()), 40_000);
    return asks.length > count ? asks.at(-1) : null;
  }

  /** "Did you mean…?" They say yes or no, and after a no they ask again. */
  async function settleCheck(ask, text, lang, about) {
    await phone.until(() => ask.data || ask.cancelled || resting(), 40_000);
    const meant = ask.data?.did_you_mean;
    if (!meant || ask.cancelled) return ask;
    out.checks += 1;
    const right = topicOf.get(plain(meant.question)) === about;
    if (right) out.checksRight += 1;
    await settled();
    const count = asks.length;
    const line = await speakUp(ears.pick((right ? YES : NO)[meant.language]), meant.language);
    if (right) {
      const answered = line && await askedAfter(count);
      if (answered && answered.text !== meant.question) problem('a yes was not taken', { got: answered.text });
      return answered ?? ask;
    }
    await settled();
    if (asks.length > count) problem('answered after a no', { got: asks.at(-1).text });
    return await question(text, lang, about, { clear: false }) ?? ask;
  }

  async function question(text, lang, about, { over = false, clear = true } = {}) {
    const from = language;
    const count = asks.length;
    const before = asked;
    const line = await speakUp(text, lang, { over });
    const ask = line && await askedAfter(count);
    if (!ask && asked > before) {
      // InfoTrust could not tell the language, and asked for it. It has kept the question.
      out.askedWhich += 1;
      if (clear) out.switches.push({ from, to: lang, got: null, right: false, text });
      await request(lang);
      if (about && asks.length > count) topic = about;
      return asks.length > count ? asks.at(-1) : null;
    }
    if (!ask) { note('no question reached the API', { text }); return null; }
    if (clear) {
      out.switches.push({ from, to: lang, got: ask.language, right: ask.language === lang, text });
      if (ask.language !== lang) note('LANGUAGE', { wanted: lang, got: ask.language });
      language = ask.language;
    } else if (from) {
      out.unclear.push({ from, got: ask.language, right: ask.language === from, text });
    }
    if (about) topic = about;
    return settleCheck(ask, text, lang, about);
  }

  async function request(lang, { over = false } = {}) {
    const text = rnd.pick(S.requests[lang]);
    const count = asks.length;
    const pending = over && asks.length ? asks.at(-1) : null;
    const greeting = language === null && over;
    const lines = said.length;
    const failed = () => ['error', 'unavailable'].includes(phase());
    const done = () => session.getSnapshot().language === lang && phase() !== 'thinking';
    for (let time = 0; time < 3 && !(time && done()); time += 1) {
      const before = asked;
      const line = await speakUp(text, language ?? 'en', { over: over && !time });
      if (!line) { out.requests.push({ lang, text, right: false, over, greeting, tries: said.length - lines, why: 'not heard' }); return; }
      await phone.until(() => done() || failed() || asked > before, 40_000);
      // The service failed and the screen says to try again, or InfoTrust asked again: so the person does.
      if (failed() || asked > before) out.repeats += 1;
      else break;
    }
    const right = session.getSnapshot().language === lang;
    out.requests.push({ lang, text, right, over, greeting, tries: said.length - lines });
    if (!right) problem('request not followed', { lang, text, got: session.getSnapshot().language });
    language = lang;
    if (pending && over) {
      // The interrupted question is answered again, now in the new language.
      const again = await askedAfter(count);
      if (again && again.language !== lang) problem('request not followed', { lang, text, got: again.language });
    }
  }

  const askSomething = (lang) => {
    const about = rnd.pick(Object.keys(S.questions));
    return question(rnd.pick(S.questions[about][lang]), lang, about);
  };

  /** Break in on what InfoTrust says or thinks, and see how it takes it. */
  async function breakIn(kind, lang) {
    const about = rnd.pick(['president', 'governor', 'hours', 'proxy']);
    const before = asks.length;
    await question(rnd.pick(S.questions[about][language ?? lang]), language ?? lang, about);
    if (asks.length === before) return;
    if (kind === 'thinking') {
      if (phase() !== 'thinking') return;
      await phone.advance(rnd.between(50, 350));
    } else {
      if (!await phone.until(() => phone.playing || resting(), 40_000) || !phone.playing) return;
      const play = plays.at(-1);
      const length = Math.max(900, Math.min(6000, play.text.length * 60));
      const wait = { start: rnd.between(60, 350), end: length - rnd.between(700, 1100) }[kind] ?? length * rnd.between(0.3, 0.6);
      await phone.advance(Math.max(0, wait));
      if (!phone.playing) return;
    }
    const wasPlaying = phone.playing;
    const play = plays.at(-1);
    const cut = asks.at(-1);
    if (kind === 'noise') {
      noise(rnd.pick([cough, voicedCough, mmhmm, knock]));
      await phone.advance(1800);
      if (play.stoppedAt !== null) await phone.until(() => play.stoppedAt === null, 20_000);
      // A cough may stop it for a moment, but then it has to go on by itself.
      out.breakIns.push({ kind, ignored: !play.resumed && play.stoppedAt === null, wentOn: play.resumed === true });
      if (play.stoppedAt !== null) problem('did not go on after a noise', {});
      return;
    }
    const tap = kind === 'tap' || session.getSnapshot().tapToInterrupt;
    const next = rnd.pick(['president', 'governor', 'hours'].filter((item) => item !== about));
    const text = kind === 'stop' ? rnd.pick(S.stops) : rnd.pick(S.questions[next][lang]);
    const onset = phone.now();
    if (tap) {
      session.interrupt();
      note('taps to interrupt');
      const stopped = !phone.playing;
      if (!stopped) problem('tap did not interrupt', {});
      out.breakIns.push({ kind, tap: true, stopped });
      await phone.advance(rnd.between(150, 500));
      if (kind === 'stop') return;
      await question(text, lang, next);
    } else {
      const heardBefore = confirmed.length;
      const count = asks.length;
      const line = utter(text, lang);
      if (wasPlaying) {
        // Only pausing is not enough: it has to know that this was a person.
        await phone.until(() => confirmed.length > heardBefore || play.endedAt !== null || phone.now() > line.end + 600, 8000);
        const confirm = confirmed[heardBefore];
        const ended = play.stoppedAt === null && play.endedAt !== null;
        out.breakIns.push({
          kind, ended, stopped: play.stoppedAt !== null && confirm !== undefined,
          fromConfirm: play.stoppedAt !== null && confirm ? Math.max(0, play.stoppedAt - confirm.at) : null,
          fromOnset: play.stoppedAt !== null ? play.stoppedAt - onset : null,
        });
        if (!ended && !(play.stoppedAt !== null && confirm)) {
          note('MISSED interruption', { text });
          out.missed.push({ seed, voice: person.voice, db: person.db, device });
        }
      } else out.breakIns.push({ kind });
      await phone.until(() => line.heard || (resting() && phone.now() > line.end + 3000), 12_000);
      if (kind === 'stop') {
        await settled();
        if (line.heard && asks.length > count) problem('stop was taken for a question', { text });
      } else if (line.heard) {
        const ask = await askedAfter(count);
        if (ask && ask !== cut) {
          out.switches.push({ from: language, to: lang, got: ask.language, right: ask.language === lang, text });
          language = ask.language;
          topic = next;
        }
      } else await question(text, lang, next);
      if (kind === 'twice') {
        // Again, as soon as InfoTrust has begun on the new question.
        await phone.until(() => phone.playing || resting(), 30_000);
        if (phone.playing) await phone.advance(rnd.between(100, 900));
        const other = rnd.pick(S.questions.governor[lang]);
        if (!resting() && !session.getSnapshot().tapToInterrupt) {
          const was = plays.at(-1);
          const again = phone.now();
          const secondCount = asks.length;
          const secondConfirm = confirmed.length;
          const second = utter(other, lang);
          await phone.until(() => confirmed.length > secondConfirm || was.endedAt !== null || phone.now() > second.end + 600, 8000);
          if (was.stoppedAt !== null && confirmed.length > secondConfirm) {
            out.breakIns.push({ kind, stopped: true, fromConfirm: Math.max(0, was.stoppedAt - confirmed[secondConfirm].at), fromOnset: was.stoppedAt - again });
          } else if (was.endedAt === null) out.breakIns.push({ kind, stopped: false, ended: false });
          await phone.until(() => second.heard, 6000);
          if (second.heard) { await askedAfter(secondCount); topic = 'governor'; }
        }
      }
    }
  }

  /** Before any language is known: silence, a question about the choice, or something unclear. */
  async function begin(kind, lang) {
    out.opening = kind;
    await phone.until(() => resting(), 20_000);
    if (kind === 'silent' || kind === 'skip') {
      if (!await phone.until(() => offered > 0, 12_000)) { problem('languages not offered', {}); return; }
      if (kind === 'skip' && await phone.until(() => phone.playing || resting(), 20_000) && phone.playing) {
        await phone.advance(rnd.between(100, 1500));
        session.tap();
        note('taps to skip the list');
        if (phone.playing) problem('tap did not interrupt', {});
      }
    } else {
      const count = asks.length;
      await speakUp(rnd.pick(kind === 'available' ? S.available[lang] : S.unclearLanguage), lang);
      await phone.until(() => (kind === 'available' ? offered : asked) > 0 || ['error', 'unavailable'].includes(phase()), 20_000);
      const wrong = asks.length > count || session.getSnapshot().language !== null;
      if (wrong) problem('guessed a language', { got: session.getSnapshot().language });
    }
    await ready();
    if (!phone.micOpen) problem('microphone not opened again', {});
    await request(lang);
  }

  async function extra(kind) {
    const lang = rnd.pick(LANGUAGES);
    if (kind === 'ask') return void await askSomething(lang);
    if (kind === 'followUp') {
      if (topic !== 'president' && topic !== 'governor') await question(rnd.pick(S.questions.president[language ?? 'en']), language ?? 'en', 'president');
      const about = topic === 'president' ? 'governor' : 'president';
      const ask = await question(S.followUps[about][lang][0], lang, about);
      if (ask) await phone.until(() => ask.data || resting(), 40_000);
      return;
    }
    if (kind === 'unclear') {
      if (!language) await askSomething(lang);
      return void await question(rnd.pick(S.unclear), language, null, { clear: false });
    }
    if (kind === 'mixed') return void await question(rnd.pick(S.mixed[lang]), lang, 'president');
    if (kind === 'noAnswer' || kind === 'pressure') return void await question(rnd.pick(S[kind][lang]), lang, null);
    if (kind === 'silence') {
      await ready();
      if (rnd.chance(0.5)) noise(rnd.pick([cough, voicedCough, knock]));
      return void await phone.advance(rnd.between(8000, 70_000));
    }
    if (kind === 'thanks') return void await speakUp(rnd.pick(['Thank you', 'Na gode', 'Ẹ ṣé', 'Daalụ', 'Abeg thank you']), language ?? 'en');
    if (kind === 'repeat') return void await speakUp(rnd.pick(['Repeat that', 'Say am again', 'Say that again please']), language ?? 'en');
    if (kind === 'request') return void await request(lang);
    // The network goes in the middle of a question, and comes back a little later.
    online = false;
    await speakUp(rnd.pick(S.questions.hours[language ?? 'en']), language ?? 'en');
    await phone.advance(1500);
    online = true;
  }

  try {
    void session.start();
    await phone.advance(200);
    const a = LANGUAGES[n % 5];
    const b = LANGUAGES[Math.floor(n / 5) % 5];
    // Speak over the introduction, or let it finish. Its own dice, so that the rest stays as it was.
    const opening = random(seed * 104_729 + 5)();
    const kind = opening < 0.15 ? 'silent' : opening < 0.25 ? 'skip' : opening < 0.4 ? 'available' : opening < 0.55 ? 'unclear' : null;
    if (kind) await begin(kind, a);
    else if (rnd.chance(0.35)) {
      await phone.until(() => phone.playing, 6000);
      await phone.advance(rnd.between(1000, 3200));
      if (rnd.chance(0.7)) await request(a, { over: phone.playing && !session.getSnapshot().tapToInterrupt });
    }
    await ready();
    await askSomething(a);
    // From one language to the other: by asking for it, just by speaking it, or by asking in mid-answer.
    if (seed % 3 === 0) await request(b);
    else if (seed % 3 === 1) await askSomething(b);
    else {
      await phone.until(() => phone.playing || resting(), 40_000);
      if (phone.playing && !session.getSnapshot().tapToInterrupt) {
        await phone.advance(rnd.between(200, 900));
        await request(b, { over: phone.playing });
      } else await request(b);
    }
    await settled();
    await ready();
    await breakIn(BREAK_INS[n % BREAK_INS.length], rnd.chance(0.5) ? b : rnd.pick(LANGUAGES));
    for (let i = rnd.int(1, 3); i > 0; i -= 1) {
      await settled();
      await ready();
      await extra(rnd.pick(EXTRAS));
    }
    await settled();
    await phone.advance(500);
    session.endConversation();
    if (phone.micOpen) problem('microphone left open', {});
    await phone.advance(15_000); // nothing may come after the end
    const after = session.getSnapshot();
    if (after.phase !== 'idle' || after.answer || phone.playing) problem('cancelled reply', { where: 'after closing' });
  } finally {
    SpeechDetector.prototype.push = push;
    session.dispose();
  }
  return { ...out, languages: [...out.languages], minutes: phone.now() / 60_000, asks: asks.length, log };
}
