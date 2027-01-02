/**
 * Voice-first session controller.
 *
 * One continuous conversation instead of press-record/press-stop:
 *   listening → (silence) → thinking (grounded RAG) → speaking → listening …
 * and at any point the person may simply talk over it.
 *
 * It is deliberately UI-free and receives every side effect as a dependency so
 * Node tests can drive it without a microphone, network or Web Audio.
 *
 * Privacy and safety:
 * - the microphone stays open from the first tap until voice closes, stops or fails, or
 *   nobody has spoken for a minute. Its sound is checked on this device
 *   (`speechDetector.ts`) and a recording is uploaded only once speech is confirmed, or
 *   when the person presses "Send now";
 * - speech is transcribed server-side by InfoTrust's online speech service,
 *   never on-device;
 * - each question is answered in the language it was spoken in; asking for a language, or
 *   speaking a clear sentence in another one, switches. An unclear one is asked for again,
 *   never guessed. The speech service is told which language to expect once that is known,
 *   but the words decide. What it cannot make out is never sent on as a question: the person
 *   is asked to repeat it, and after that offered to type. When a question only sounds like one of the
 *   prepared ones, InfoTrust asks "Did you mean…?" and answers after a yes. That yes or no can be
 *   tapped, and so can the five prepared questions, also without a microphone. InfoTrust names the
 *   languages only while the microphone is closed, so that it cannot take its own voice for a request;
 * - the answer comes from the existing grounded QA pipeline, and only its
 *   validated `speech` text (bound by the backend's `speech_token`) is spoken;
 * - once a turn has been interrupted, nothing of it is shown or spoken again;
 * - there is no browser speech recognition or synthesis fallback. If the
 *   service is missing, the session says so and points the user at typing.
 */
import type { AskedBack, EarlierQuestion, QALanguage } from '../types/api';
import type { ConversationMic } from './conversationMic';
import { FRAME_MS, LONGEST_RUN, loudness, MIN_RMS, SpeechDetector } from './speechDetector.ts';
import type { Playback, Recording, SpeechBinding, VoiceAnswer } from './voiceAssistant';
import {
  conversationCommand, isOwnVoice, onlyHumming, onlyNodding, withoutInterjection, withoutOwnWords, yesOrNo, type VoiceCommand,
} from './voiceCommands.ts';
import {
  asksToSpeak, asksWhichLanguages, asLanguage, languageRequest, languagesNamed, plainWords, turnLanguage, unclearRequest,
} from './voiceLanguage.ts';
import { encodeWav } from './wav.ts';

export type VoicePhase = 'idle' | 'checking' | 'requesting' | 'listening' | 'thinking' | 'speaking' | 'error' | 'unavailable';

export interface VoiceSessionSnapshot {
  phase: VoicePhase;
  /** What the citizen said (final transcript of the current/previous turn). */
  transcript: string;
  /** The validated answer. */
  answer: string;
  /** "answered", "needs_clarification", "insufficient_evidence"… Only the first is a verified answer. */
  outcome: string;
  /** Its warnings and limits, shown smaller below it. */
  notes: string[];
  /** `when`: "retrieved 18 December 2026". */
  sources: Array<{ publisher?: string; url?: string; when?: string }>;
  /** 0..1 amplitude for the orb, from the microphone or the answer audio. */
  level: number;
  message: string | null;
  muted: boolean;
  wakePhrase: string;
  turns: number;
  /** The language the conversation is in now, once known. */
  language: QALanguage | null;
  /** InfoTrust hears itself on this device, so while it speaks only a tap interrupts it. */
  tapToInterrupt: boolean;
  micOpen: boolean;
  /** The prepared questions to tap, in the language of the conversation. Empty while they are no help. */
  questions: string[];
  /** The two answers to tap under "Did you mean…?". */
  yesNo: { yes: string; no: string } | null;
}

type FixedReply = 'greeting' | 'thanks' | 'switched' | 'which_language' | 'languages' | 'say_again' | 'offer_typing';
type FixedReplies = Partial<Record<FixedReply, SpeechBinding | null>>;

export interface VoiceSessionStatus {
  available: boolean;
  code?: string | null;
  message?: string | null;
  wake_phrase?: string;
  agent?: { available: boolean } | null;
  prepared?: Partial<Record<QALanguage, { questions: string[]; yes: string; no: string }>>;
  replies?: FixedReplies & {
    by_language?: Partial<Record<QALanguage, FixedReplies>>;
    /** The same words, for a language in which they cannot be said. */
    written?: Partial<Record<QALanguage, Partial<Record<FixedReply, string>>>>;
  };
}

export interface Transcript {
  transcript: string;
  language?: string | null;
  /** Whether the words are clear enough to switch to that language. */
  language_clear?: boolean | null;
  /** False when it is none of the five languages, even listened to twice. Older APIs leave it out. */
  understood?: boolean | null;
}

export interface VoiceSessionDeps {
  checkStatus: () => Promise<VoiceSessionStatus>;
  createMic: () => ConversationMic | null;
  /** Makes the recording smaller for the upload; null where this browser cannot, and WAV is sent. */
  compress?: (frames: Float32Array[]) => Promise<Blob | null>;
  /**
   * `expected` is the language of the conversation so far. It only helps the service to hear
   * the words: a sentence in another language still comes back as that language.
   */
  transcribe: (rec: Recording, signal: AbortSignal, expected: QALanguage | null) => Promise<Transcript>;
  ask: (text: string, language: QALanguage | null, earlier: EarlierQuestion[], signal: AbortSignal) => Promise<VoiceAnswer>;
  synthesize: (binding: SpeechBinding, signal: AbortSignal) => Promise<Blob>;
  play: (audio: Blob) => Playback;
  isOnline: () => boolean;
  cue?: (cue: 'listen' | 'done' | 'error') => void;
  /** Say hello and ask for the language the first time the person taps to talk. */
  introduce?: boolean;
  /** Timers, injectable for tests. */
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
  /** The phrase that starts a turn ("Hey InfoTrust"). */
  wakePhrase?: string;
  /** A pause this long after the last word ends the turn. */
  silenceMs?: number;
  /** If nobody speaks for this long, close the microphone. One tap opens it again. */
  noSpeechMs?: number;
  /** Hard cap on one recording. */
  maxTurnMs?: number;
  /** Give up on a service that has not replied by then. */
  requestMs?: number;
}

export const VOICE_UNAVAILABLE = 'Voice is unavailable — online service required.';
export const MIC_BLOCKED = 'Microphone access is blocked. Allow the microphone for this site, then try again.';
export const MIC_FAILED = 'The microphone could not start recording in this browser.';
export const NO_SPEECH = "I didn't hear a question. Tap the orb and try again.";
/** The microphone is still open after these two. */
export const NOT_CAUGHT = "I didn't catch that. Please say it again.";
export const TOO_SHORT = 'That was too short to check. Try a full question.';
export const TEXT_ONLY = 'That answer is shown as text only.';

export const WELCOME = "You're welcome. Ask another question any time.";
/** Shown while the wake greeting plays, or instead of it when it cannot be spoken. */
export const GREETING = "Hi, I'm InfoTrust. Which language would you like to speak?";
export const WHICH_LANGUAGE = 'Sorry, which language would you like to speak?';
/** Not "say it again": InfoTrust may hear itself, and that is a command. */
export const SAY_AGAIN = "Sorry, I didn't hear you well. Could you ask me once more?";
export const OFFER_TYPING = "Sorry, I still can't hear you well. You can type your question instead.";
/** Under a "Did you mean…?" that is only shown. */
export const YES_OR_NO = 'Say yes or no.';
export const LANGUAGES_OFFERED = 'You can ask me in English, Pidgin, Hausa, Yoruba or Igbo. Which one would you like?';
export const NOTHING_TO_REPEAT = 'There is no answer to repeat yet. Ask a question first.';
/** After an answer, silence is not a mistake. */
export const NOBODY_SPOKE = 'Nobody spoke, so I stopped listening. Tap the orb to talk again.';
export const STOPPED = 'Okay, I have stopped listening. Tap the orb to start again.';

/** How many earlier questions are kept. The API accepts no more than this. */
export const MAX_EARLIER = 3;
/** Spoken replies kept in this conversation, so "repeat that" and "thank you" need no new audio. */
export const MAX_KEPT_AUDIO = 4;
const ASKED_BACK: readonly string[] = ['name', 'date', 'location', 'scope', 'reference'];
const DEFAULT_WAKE = 'hey infotrust';

/**
 * Turn a backend ``VOICE_*`` code into a message a citizen can act on.
 *
 * Citizens cannot fix provider keys or plans, so these messages say what
 * happened and what to do now (wait, retry or type). Operators diagnose the
 * cause from the API's ``voice.provider.rejected`` log event.
 */
export function voiceFailureMessage(code?: string | null): string {
  switch (code) {
    case 'VOICE_FORBIDDEN':
      return 'The voice service refused this request, so voice is off for now. You can type your question instead.';
    case 'VOICE_NOT_CONFIGURED':
      return 'Voice is not set up on this site yet. You can type your question instead.';
    case 'VOICE_RATE_LIMITED':
      return 'The voice service is busy right now. Wait a moment and try again.';
    case 'VOICE_PROVIDER_TIMEOUT':
      return 'The voice service took too long to respond. Try again.';
    case 'VOICE_AGENT_NOT_CONFIGURED':
      return 'The real-time voice agent is not enabled on this site.';
    default:
      return VOICE_UNAVAILABLE;
  }
}

/** Only transient provider failures keep the session open for a retry. */
export function voiceFailureIsRetryable(code?: string | null): boolean {
  return code === 'VOICE_RATE_LIMITED' || code === 'VOICE_PROVIDER_TIMEOUT' || code === 'VOICE_PROVIDER_ERROR';
}

const GREETINGS = new Set(['hey', 'hi', 'hello', 'ok', 'okay']);

/**
 * The wake phrase as people say it and transcription writes it: any greeting or none
 * ("Hey, InfoTrust", "Okay InfoTrust", "InfoTrust"), the name with or without a space
 * ("Info Trust"), and any punctuation around it.
 */
export function wakePattern(phrase: string = DEFAULT_WAKE): RegExp | null {
  const words = phrase.toLowerCase().split(/\s+/).filter(Boolean);
  const name = words.filter((word) => !GREETINGS.has(word)).join('');
  if (!/^[a-z0-9]+$/.test(name)) return null;
  const spelled = [...name].join('[\\s.-]?');
  return new RegExp(`^(?:(?:hey|hi|hello|ok|okay)\\b[\\s,.!-]*)?${spelled}(?![a-z0-9])[\\s,.:;!?—–-]*`, 'i');
}

/** Remove a leading wake phrase. Returns the remaining text and whether it was present. */
export function stripWakePhrase(text: string, phrase: string = DEFAULT_WAKE): { text: string; present: boolean } {
  const normalized = text.replace(/\s+/g, ' ').trim();
  const match = wakePattern(phrase)?.exec(normalized);
  if (!match) return { text: normalized, present: false };
  return { text: normalized.slice(match[0].length).trim(), present: true };
}

const micMessage = (error: unknown): string => {
  const name = (error as { name?: unknown } | null)?.name;
  return name === 'NotAllowedError' || name === 'SecurityError' ? MIC_BLOCKED : MIC_FAILED;
};

/** Says nothing the source button does not. Other openings ("Yes, that's right.") do. */
const FILLER = 'Here is what our sources say.';
const SOURCE_LINE = /^Source: .+?, ((?:published|retrieved) \d{1,2} \p{L}+ \d{4})\.\s*/u;

type Shown = Pick<VoiceSessionSnapshot, 'answer' | 'notes' | 'sources'>;

/**
 * What the screen shows: the answer first, then its warnings, and each source once with its
 * date. Everything else the API wants shown is kept, as a note if it fits nowhere else.
 */
export const shownAnswer = (answer: VoiceAnswer): Shown => {
  const main: string[] = [];
  const notes: string[] = [];
  const statements: string[] = [];
  const sources: Shown['sources'] = (answer.sources || []).map(({ publisher, url }) => ({ publisher, url }));
  let source = 0;
  for (const { role, text: block } of answer.display || []) {
    const text = (typeof block === 'string' ? block : block?.text) || '';
    if (!text || text === FILLER) continue;
    if (role === 'statement') statements.push(text);
    if (role === 'source') {
      const of = sources[source++];
      const dated = SOURCE_LINE.exec(text);
      const known = of && dated && text.startsWith(`Source: ${of.publisher}, `);
      if (known) of.when = dated[1];
      const rest = known ? text.slice(dated[0].length) : text; // "This source has been replaced…"
      if (rest) notes.push(rest);
    } else (role === 'caveat' ? notes : main).push(text);
  }
  const { speech, local } = answer;
  // A language whose voice is switched off comes without speech, and is answered in writing.
  const theirs = speech ? (speech.language === 'en' ? null : speech.text) : local?.answer;
  if (theirs) {
    // Their language first, then the English it was translated from, to check it against.
    const english = statements.join(' ');
    // Some warnings are in the words already. The others, such as "translated by a computer", are not.
    const others = (local?.caveats ?? []).filter((note) => !theirs.includes(note));
    return { answer: english ? `${theirs}\n\nEnglish: ${english}` : theirs, notes: others, sources };
  }
  return { answer: main.join(' ') || speech?.text || '', notes, sources };
};

/** Quiet sound kept from before speech is confirmed, so that its first word is not lost. */
const PRE_ROLL_FRAMES = Math.ceil(320 / FRAME_MS);
/** A tap this soon after an answer ended was meant to interrupt it. */
const LATE_TAP_MS = 700;
/** The most kept while nobody is speaking; older sound is dropped. "Send now" may use it. */
const RECENT_FRAMES = Math.ceil(10_000 / FRAME_MS);
/** Sound without a voice in it (a generator starting up) does not keep a recording going. */
const UNVOICED_MS = 2500;
/** A short sound that has not become a word after this long, 0.64 s, is a hum. */
const CHECK_FRAMES = 20;
/** Someone asked for their language who says nothing for this long may not know which there are. */
const OFFER_AFTER_MS = 6000;
/** No sound at all from the microphone for this long means that it has failed. */
const DEAD_MIC_MS = 5000;
const LEVEL_EVERY = 3;

/** Something InfoTrust is doing for the person: working on a question, or talking. */
interface Turn {
  abort: AbortController;
  /** The question it is about, unless it is only a courtesy. */
  question: string | null;
  language: QALanguage | null;
  /** The question is already among the earlier ones. */
  remembered: boolean;
  /** What is being said aloud, */
  saying: string;
  /** and whether that is one of the fixed replies, not an answer. */
  fixed: boolean;
  /** Set while the person may be interrupting: nothing goes on until it is settled. */
  hold: {
    settled: Promise<void>;
    settle: () => void;
    phase: VoicePhase;
    message: string | null;
    /** Frames for which a short sound has been judged on the device; 0 once it is a word. */
    checking: number;
  } | null;
}

/** A recording of the person, from just before their first word. */
interface Take {
  frames: Float32Array[];
  quiet: number;
  unvoiced: number;
  /** Set once it has been sent. More speech takes it back and adds to it. */
  sent: AbortController | null;
  /** It reached the longest length, or "Send now" was pressed: more speech is not added to it. */
  closed?: boolean;
}

export class VoiceSession {
  private deps: Required<Omit<VoiceSessionDeps, 'cue' | 'compress'>> & Pick<VoiceSessionDeps, 'cue' | 'compress'>;
  private snap: VoiceSessionSnapshot;
  private listeners = new Set<() => void>();
  /** Changes whenever the conversation starts, stops or fails. */
  private seq = 0;
  private mic: ConversationMic | null = null;
  private detector = new SpeechDetector();
  private recent: Float32Array[] = [];
  private take: Take | null = null;
  private turn: Turn | null = null;
  private playback: Playback | null = null;
  private frames = 0;
  private framesSeen = 0;
  private quietFrames = 0;
  private micTimer: unknown = null;
  /** True once checkStatus() confirmed the voice service is usable. */
  private statusChecked = false;
  private status: VoiceSessionStatus | null = null;
  private introduced = false;
  /** The languages have been read out, */
  private offered = false;
  /** or asked for once more. The next time they are read out. */
  private askedAgain = false;
  /** Earlier questions, oldest first. In memory only, and cleared with the conversation. */
  private earlier: EarlierQuestion[] = [];
  /** How the last question stands among the earlier ones, if it does. */
  private lastAsked: string | null = null;
  /** InfoTrust asked which language to use for this question. */
  private languageAskedFor: string | null = null;
  /** InfoTrust asked "Did you mean…?" about this question, and may answer it only after a yes. */
  private meant: { question: string; language: QALanguage } | null = null;
  /** Times in a row that InfoTrust could not tell what was asked. */
  private unheard = 0;
  /** The last thing they said was not made out. */
  private missed = false;
  /** They tapped to talk. Somebody who only taps questions is not listened to. */
  private talking = false;
  private lastSpeech: SpeechBinding | null = null;
  private keptAudio = new Map<string, Blob>();

  constructor(deps: VoiceSessionDeps) {
    this.deps = {
      ...deps,
      setTimer: deps.setTimer ?? ((fn, ms) => setTimeout(fn, ms)),
      clearTimer: deps.clearTimer ?? ((id) => clearTimeout(id as ReturnType<typeof setTimeout>)),
      silenceMs: deps.silenceMs ?? 1200,
      noSpeechMs: deps.noSpeechMs ?? 20_000,
      maxTurnMs: deps.maxTurnMs ?? 30_000,
      requestMs: deps.requestMs ?? 45_000,
      wakePhrase: deps.wakePhrase || DEFAULT_WAKE,
      introduce: deps.introduce ?? false,
    };
    this.snap = {
      phase: 'idle',
      transcript: '',
      answer: '',
      outcome: '',
      notes: [],
      sources: [],
      level: 0,
      message: null,
      muted: false,
      wakePhrase: deps.wakePhrase || DEFAULT_WAKE,
      turns: 0,
      language: null,
      tapToInterrupt: false,
      micOpen: false,
      questions: [],
      yesNo: null,
    };
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  getSnapshot = () => this.snap;

  private set(patch: Partial<VoiceSessionSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    this.snap = { ...this.snap, ...this.toTap() };
    this.listeners.forEach((fn) => fn());
  }

  // --- Tapping instead of talking ----------------------------------------------------------

  private toTap(): Pick<VoiceSessionSnapshot, 'questions' | 'yesNo'> {
    const { phase, answer, outcome, language } = this.snap;
    const texts = (code: QALanguage) => this.status?.prepared?.[code];
    if (this.meant) return { questions: [], yesNo: texts(this.meant.language) ?? { yes: 'Yes', no: 'No' } };
    const free = phase === 'idle' || phase === 'listening' || phase === 'speaking' || phase === 'error';
    const answered = answer !== '' && (outcome === 'answered' || outcome === 'partially_answered');
    return { questions: free && (!answered || this.missed) ? texts(language ?? 'en')?.questions ?? [] : [], yesNo: null };
  }

  /** Get the questions to tap when the screen opens. It opens no microphone, and without them people can still talk. */
  async loadQuestions(): Promise<void> {
    const status = this.deps.isOnline() ? await this.deps.checkStatus().catch(() => null) : null;
    if (!status?.available || this.status) return;
    this.status = status;
    this.set({});
  }

  /** One of the five questions was tapped. It is asked in exactly these words, with or without a microphone. */
  choose(question: string): void {
    const { questions, language } = this.snap;
    if (!questions.includes(question)) return;
    if (!this.deps.isOnline()) {
      this.fail(VOICE_UNAVAILABLE);
      return;
    }
    this.dropTake();
    this.introduced = true; // nobody has to say which language it is any more
    void this.answer(question, language ?? 'en');
  }

  /** "Did you mean…?" was answered with a tap. */
  confirm(yes: boolean): void {
    const { meant } = this;
    if (!meant) return;
    this.dropTake();
    this.meant = null;
    if (yes) void this.answer(meant.question, meant.language);
    else void this.askToRepeat();
  }

  toggleMute(): boolean {
    const muted = !this.snap.muted;
    if (muted) this.stop();
    this.set({ muted });
    return muted;
  }

  // --- Opening and closing ---------------------------------------------------------------

  /** Check the service and leave the session ready (idle) when voice is configured. */
  async init(): Promise<VoiceSessionStatus | null> {
    this.statusChecked = false;
    this.set({ phase: 'checking', message: null, level: 0 });
    const seq = this.seq;
    if (!this.deps.isOnline()) {
      this.fail(VOICE_UNAVAILABLE);
      return null;
    }
    try {
      const status = await this.deps.checkStatus();
      if (seq !== this.seq) return null;
      if (!status.available) {
        this.fail(status.message || voiceFailureMessage(status.code) || VOICE_UNAVAILABLE);
        return null;
      }
      this.set({
        phase: 'idle',
        wakePhrase: status.wake_phrase || this.snap.wakePhrase,
        message: null,
      });
      this.statusChecked = true;
      this.status = status;
      return status;
    } catch {
      if (seq === this.seq) this.fail(VOICE_UNAVAILABLE);
      return null;
    }
  }

  /**
   * Opened by saying "InfoTrust": say hello, and listen. The status is fetched fresh each
   * time because the signature on the greeting's wording expires. If it cannot be spoken,
   * its words are shown and InfoTrust listens anyway.
   */
  greet(): Promise<void> {
    this.statusChecked = false;
    return this.open(true);
  }

  /**
   * Open the microphone and start the conversation.
   *
   * The microphone is acquired **before** any network await. Browsers (Safari in
   * particular) only allow `getUserMedia` while the click's transient activation
   * is alive; awaiting `/voice/status` first consumed it, so the permission
   * prompt never appeared. The capability check now happens after the stream
   * exists; if voice is not configured the stream is released immediately.
   */
  start(): Promise<void> {
    return this.open(this.deps.introduce && !this.introduced);
  }

  private async open(hello: boolean): Promise<void> {
    if (this.mic || this.turn) return; // already open, or opening, or reading out the languages
    this.talking = true;
    // A stale "microphone off" flag must never prevent an explicit start.
    this.set({ muted: false, tapToInterrupt: false });
    const seq = ++this.seq;
    if (!(await this.openMic())) return;
    if (!this.statusChecked) await this.init();
    if (seq !== this.seq) return;
    if (!hello) {
      this.listen();
      return;
    }
    this.introduced = true;
    const turn = this.begin(null);
    await this.say('greeting', this.status, turn, GREETING);
  }

  /** False if it failed, or is not wanted any more. */
  private async openMic(): Promise<boolean> {
    const mic = this.deps.createMic();
    if (!mic) {
      this.fail(VOICE_UNAVAILABLE);
      return false;
    }
    this.mic = mic;
    this.set({ phase: 'requesting', message: null, level: 0 });
    let echoCancelled: boolean;
    try {
      ({ echoCancelled } = await mic.open({
        onFrame: (sound, own) => {
          if (this.mic === mic) this.hear(sound, own);
        },
        onLost: () => {
          if (this.mic === mic) this.fail(MIC_FAILED, true);
        },
      }));
    } catch (error) {
      if (this.mic === mic) this.fail(micMessage(error), true);
      return false;
    }
    if (this.mic !== mic) return false;
    this.set({ micOpen: true, tapToInterrupt: this.snap.tapToInterrupt || !echoCancelled });
    this.watchMic(mic);
    return true;
  }

  private closeMic() {
    if (this.micTimer !== null) this.deps.clearTimer(this.micTimer);
    this.micTimer = null;
    this.dropTake();
    this.mic?.close();
    this.mic = null;
    this.recent = [];
    this.detector.reset();
    this.set({ micOpen: false, level: 0 });
  }

  /** A microphone that has gone silent for good (some phones, after a call) must not look open. */
  private watchMic(mic: ConversationMic) {
    this.framesSeen = this.frames;
    this.micTimer = this.deps.setTimer(() => {
      if (this.mic !== mic) return;
      if (this.framesSeen === this.frames) this.fail(MIC_FAILED, true);
      else this.watchMic(mic);
    }, DEAD_MIC_MS);
  }

  async retry(): Promise<void> {
    this.seq += 1;
    this.teardown();
    // start() acquires the mic before checking status, preserving the gesture.
    await this.start();
  }

  /** Stop everything and close the microphone. */
  stop() {
    this.seq += 1;
    this.meant = null;
    this.teardown();
    this.set({ phase: 'idle', level: 0, message: null });
  }

  /** Stop, and forget everything that was asked and answered. */
  endConversation() {
    this.stop();
    this.forget();
    this.set({ transcript: '', answer: '', notes: [], sources: [], turns: 0, language: null, tapToInterrupt: false });
  }

  dispose() {
    this.seq += 1;
    this.teardown();
    this.forget();
    this.listeners.clear();
  }

  private forget() {
    this.earlier = [];
    this.languageAskedFor = null;
    this.meant = null;
    this.unheard = 0;
    this.missed = false;
    this.lastSpeech = null;
    this.keptAudio.clear();
    this.introduced = false;
    this.offered = false;
    this.askedAgain = false;
    this.detector = new SpeechDetector();
  }

  private fail(message: string, keepSession = false) {
    this.seq += 1;
    this.teardown();
    this.deps.cue?.('error');
    this.set({ phase: keepSession ? 'error' : 'unavailable', message, level: 0 });
  }

  private teardown() {
    this.talking = false;
    this.dropTake();
    this.cancelTurn();
    this.closeMic();
  }

  // --- Hearing ---------------------------------------------------------------------------

  private hear(sound: Float32Array, own: Float32Array) {
    this.frames += 1;
    const { phase } = this.snap;
    if (phase !== 'listening' && phase !== 'thinking' && phase !== 'speaking') return;
    const recording = this.take !== null && !this.take.sent;
    const playing = this.playback !== null && !this.turn?.hold;
    this.recent.push(sound);
    if (!this.take?.closed) this.take?.frames.push(sound);
    // While someone may be interrupting, or once they have, only the pre-roll is worth keeping.
    const keep = phase === 'listening' && !this.take ? RECENT_FRAMES : LONGEST_RUN + PRE_ROLL_FRAMES;
    if (this.recent.length > keep) this.recent.splice(0, this.recent.length - keep);
    const heard = this.detector.push(sound, own, phase === 'listening' ? 'listening' : 'interrupting', recording);
    if (this.detector.leaky && !this.snap.tapToInterrupt) this.set({ tapToInterrupt: true });
    if (this.frames % LEVEL_EVERY === 0) {
      const level = phase === 'listening' ? heard.rms : phase === 'speaking' ? loudness(own) : 0;
      if (level || this.snap.level) this.set({ level: Math.min(1, level * 4) });
    }

    if (recording) {
      const take = this.take!;
      take.quiet = heard.sound ? 0 : take.quiet + 1;
      take.unvoiced = heard.voiced ? 0 : take.unvoiced + 1;
      take.closed = take.frames.length * FRAME_MS > this.deps.maxTurnMs;
      if (take.closed || take.quiet * FRAME_MS > this.deps.silenceMs || take.unvoiced * FRAME_MS > UNVOICED_MS) void this.send(take);
      return;
    }
    // A short sound paused InfoTrust, and it is still being judged here on the device.
    const { turn } = this;
    if (turn?.hold?.checking) {
      turn.hold.checking += 1;
      if (heard.speech) this.record(heard.since);
      else if (!heard.maybe || turn.hold.checking > CHECK_FRAMES) {
        this.detector.dismiss();
        this.carryOn(turn);
      }
      return;
    }
    if (heard.maybe && !heard.speech && playing && !this.snap.tapToInterrupt) {
      this.hold(true);
      return;
    }
    // A beep, or the last of InfoTrust's voice, may still be coming back: wait until it has passed.
    // Where only a tap may interrupt, that goes for all it says.
    if (heard.speech && !(playing ? this.snap.tapToInterrupt : heard.own)) {
      this.record(heard.since);
      return;
    }
    if (phase !== 'listening') return;
    this.quietFrames += 1;
    const quiet = this.quietFrames * FRAME_MS;
    if (quiet > OFFER_AFTER_MS && this.choosing && !this.offered) void this.offerLanguages();
    else if (quiet > this.deps.noSpeechMs) {
      if (!this.snap.turns) this.fail(NO_SPEECH, true);
      else {
        this.stop();
        this.set({ message: NOBODY_SPOKE });
      }
    }
  }

  /** Speech is confirmed. Be silent at once, and keep listening until it ends. */
  private record(since: number) {
    // Somebody who never stops, or a television: first hear what was sent of it.
    if (this.take?.closed) return;
    if (this.take) {
      // They paused and went on: the same sentence. What was sent of it no longer counts.
      this.take.sent?.abort();
      this.take.sent = null;
      this.take.quiet = 0;
      this.take.unvoiced = 0;
    } else {
      this.take = { frames: this.recent.slice(-(since + PRE_ROLL_FRAMES)), quiet: 0, unvoiced: 0, sent: null };
      this.hold();
    }
    this.recent = [];
    this.set({ phase: 'listening', message: null });
  }

  /** Pause what InfoTrust is doing until it is known what the person said, or whether they said a word at all. */
  private hold(checking = false) {
    const { turn } = this;
    if (!turn) return;
    if (turn.hold) {
      turn.hold.checking = 0; // it was a word
      return;
    }
    this.playback?.pause();
    let settle = () => {};
    const settled = new Promise<void>((resolve) => {
      settle = resolve;
    });
    turn.hold = { settled, settle, phase: this.snap.phase, message: this.snap.message, checking: checking ? 1 : 0 };
  }

  /** It was only a noise, or "mm-hmm": go on from where InfoTrust stopped. */
  private carryOn(turn: Turn) {
    const { hold } = turn;
    if (!hold) return;
    turn.hold = null;
    this.set({ phase: hold.phase, message: hold.message, level: 0 });
    this.playback?.resume();
    hold.settle();
  }

  /**
   * End the present recording now instead of waiting for the pause. It is also how someone
   * whom the detector does not hear (a very noisy room) can be heard: it then sends the
   * last seconds.
   */
  finish(): void {
    if (this.snap.phase !== 'listening') return;
    if (!this.take && this.recent.every((frame) => loudness(frame) < MIN_RMS)) {
      this.fail(NO_SPEECH, true); // silence: there is nothing to send
      return;
    }
    if (!this.take) {
      this.take = { frames: this.recent, quiet: 0, unvoiced: 0, sent: null };
      this.recent = [];
    }
    this.take.closed = true;
    if (!this.take.sent) void this.send(this.take);
  }

  /** A tap on the orb: start, interrupt, or stop listening. */
  tap(): void {
    const { phase } = this.snap;
    if (phase === 'thinking' || phase === 'speaking') this.interrupt();
    else if (phase === 'listening' || phase === 'requesting') {
      // Just too late for the answer it was meant to interrupt: do not close the microphone.
      const late = phase === 'listening' && !this.take && this.quietFrames * FRAME_MS < LATE_TAP_MS;
      if (!late) this.stop();
    } else void this.start();
  }

  /** Be quiet and listen, whether InfoTrust thinks or speaks. */
  interrupt(): void {
    if (this.snap.phase !== 'thinking' && this.snap.phase !== 'speaking') return;
    this.dropTake();
    this.cancelTurn();
    this.listen();
  }

  private dropTake() {
    this.take?.sent?.abort();
    this.take = null;
  }

  private async send(take: Take) {
    if (!this.deps.isOnline()) {
      this.fail(VOICE_UNAVAILABLE);
      return;
    }
    const sent = new AbortController();
    take.sent = sent;
    this.detector.reset();
    this.deps.cue?.('done');
    this.set({ phase: 'thinking', level: 0, message: 'Transcribing…' });
    const frames = take.frames.slice(); // it goes on growing while they speak
    const small = this.deps.compress ? await this.deps.compress(frames).catch(() => null) : null;
    if (this.take !== take || take.sent !== sent) return;
    const audio = small ?? encodeWav(frames);
    let result: Transcript;
    try {
      const recording = { audio, mimeType: audio.type, durationMs: frames.length * FRAME_MS };
      result = await this.twice(sent, (signal) => this.deps.transcribe(recording, signal, this.expected));
    } catch (error) {
      if (this.take !== take || take.sent !== sent) return;
      const code = codeOf(error);
      if (code?.startsWith('VOICE_')) this.fail(voiceFailureMessage(code), voiceFailureIsRetryable(code));
      else this.fail("Sorry, that recording couldn't be used. Try again.", true);
      return;
    }
    // They went on speaking, or it was cancelled, while this was being transcribed.
    if (this.take !== take || take.sent !== sent) return;
    this.take = null;
    await this.understand(result);
  }

  // --- Answering -------------------------------------------------------------------------

  /** The language they asked for or clearly spoke. Not one that InfoTrust still has to ask about. */
  private get expected(): QALanguage | null {
    return this.languageAskedFor ? null : this.snap.language;
  }

  private async understand({ transcript, language, language_clear: clear, understood }: Transcript) {
    const interrupted = this.turn;
    const { text: said, present } = stripWakePhrase(transcript, this.snap.wakePhrase);
    const nothing = !/[\p{L}\p{N}]/u.test(said);
    const { hearsItself, echoes } = this.detector;
    let theirs = said; // without InfoTrust's own words, where a loudspeaker mixed them in
    let left = said; // and without even one of them
    const { meant } = this;
    const reply = meant && yesOrNo(said, meant.language);
    if (interrupted) {
      const { saying, fixed } = interrupted;
      left = withoutOwnWords(transcript, saying, 1);
      // Where an echo may be written down, "yes" counts only once InfoTrust is quiet.
      const wanted = (reply && !(reply === 'yes' && saying && (echoes || hearsItself)))
        || [left, said].some((words) => languageRequest(words) || conversationCommand(words));
      const own = !wanted && isOwnVoice(transcript, saying, hearsItself);
      // Its own words came back through the loudspeaker: trust only a tap from now on.
      if (own) this.set({ tapToInterrupt: true });
      const onlyOwn = !wanted && !left && (fixed || echoes);
      if (own || onlyOwn || (nothing && !present) || (!wanted && onlyNodding(said))) {
        this.carryOn(interrupted);
        return;
      }
      if (fixed || hearsItself) theirs = withoutOwnWords(said, saying);
      this.cancelTurn();
    }
    if (nothing) {
      // Just the wake phrase is answered by listening.
      this.missed ||= !present;
      this.listen(present ? null : NOT_CAUGHT);
      return;
    }
    if (meant && reply) {
      this.meant = null;
      if (reply === 'yes') await this.answer(meant.question, meant.language);
      else await this.askToRepeat();
      return;
    }
    if (onlyHumming(said) || (meant && onlyNodding(said))) {
      this.listen(meant && YES_OR_NO);
      return;
    }
    const text = withoutInterjection(theirs);
    // Where even a faint echo may be written down, what is left without it may be all they said.
    const alone = interrupted && (interrupted.fixed || echoes) ? left : '';
    const command = conversationCommand(text) ?? conversationCommand(alone);
    if (command) {
      await this.follow(command, text, interrupted !== null);
      return;
    }
    const request = languageRequest(text) ?? languageRequest(alone);
    // The answer itself named this language, and that is all there was: it may have been the echo.
    const itself = interrupted && echoes && languagesNamed(interrupted.saying).includes(request?.language as QALanguage);
    if (request && !(itself && !asksToSpeak(left))) {
      this.set({ transcript: text, language: request.language });
      const pending = request.rest || interrupted?.question || this.languageAskedFor;
      if (request.rest) await this.answer(request.rest, request.language);
      else await this.confirmLanguage(pending || null);
      return;
    }
    const { choosing } = this;
    const words = plainWords(text).split(' ');
    const its = new Set(plainWords(interrupted?.fixed ? interrupted.saying : '').split(' '));
    const notIts = words.filter((word) => !its.has(word)).length;
    // Which language the whole recording is in says little when most of it may be InfoTrust.
    const mixed = choosing && (theirs !== said || notIts * 2 <= words.length || (interrupted?.fixed === true && notIts < 3));
    const into = turnLanguage(text, asLanguage(language), mixed ? false : clear, this.snap.language);
    if (asksWhichLanguages(text, choosing)) {
      await this.offerLanguages(into);
      return;
    }
    if (understood === false && !request && !unclearRequest(text, choosing)) {
      // Not what they said, so it is no question. It may not be kept for later either.
      if (choosing) await this.askLanguage(interrupted?.question ?? null);
      else await this.askToRepeat();
      return;
    }
    if (request || unclearRequest(text, choosing) || (choosing && !into)) {
      const question = !request && !languagesNamed(text).length && notIts >= 3;
      await this.askLanguage(question ? text : interrupted?.question ?? null);
      return;
    }
    if (text.length < 3) {
      this.missed = true;
      this.listen(TOO_SHORT);
      return;
    }
    await this.answer(text, into);
  }

  /** InfoTrust has asked for the language, and does not know it yet. */
  private get choosing(): boolean {
    return this.introduced && this.snap.language === null;
  }

  /**
   * It was not clear which language they want. Ask again, and the time after that read out the
   * list. `question` is answered once they have said it.
   */
  private async askLanguage(question: string | null) {
    this.missed = true;
    if (question) this.languageAskedFor = question;
    if (this.askedAgain) {
      await this.offerLanguages();
      return;
    }
    this.askedAgain = true;
    const turn = this.begin(null);
    this.set({ phase: 'thinking', message: null });
    const status = await this.deps.checkStatus().catch(() => null);
    if (await this.mayGoOn(turn)) await this.say('which_language', status, turn, WHICH_LANGUAGE);
  }

  /** It is not known what they asked. The second time in a row, offer typing as well. */
  private async askToRepeat() {
    this.unheard += 1;
    this.missed = true;
    const turn = this.begin(null);
    this.set({ phase: 'thinking', message: null });
    const status = await this.deps.checkStatus().catch(() => null);
    if (!(await this.mayGoOn(turn))) return;
    if (this.unheard > 1) await this.say('offer_typing', status, turn, OFFER_TYPING);
    else await this.say('say_again', status, turn, SAY_AGAIN);
  }

  /** Read out the languages with the microphone closed, then open it again. A tap skips the rest. */
  private async offerLanguages(language = this.snap.language) {
    this.offered = true;
    this.askedAgain = false;
    const turn = this.begin(null);
    this.set({ phase: 'thinking', message: null });
    const status = await this.deps.checkStatus().catch(() => null);
    if (await this.mayGoOn(turn)) await this.say('languages', status, turn, LANGUAGES_OFFERED, { language });
  }

  /** "Okay", in that language. Then the question that was being answered, if any, in that language. */
  private async confirmLanguage(question: string | null) {
    const { language } = this.snap;
    this.meant = null;
    // It will be asked again now, so it is not an earlier question any more.
    if (question && this.lastAsked && this.earlier.at(-1)?.question === this.lastAsked) this.earlier.pop();
    const turn = this.begin(question);
    this.set({ phase: 'thinking', message: null });
    const status = await this.deps.checkStatus().catch(() => null);
    if (!(await this.mayGoOn(turn))) return;
    await this.say('switched', status, turn, null, { more: question !== null });
    if (!question || !(await this.mayGoOn(turn))) return;
    turn.remembered = true;
    await this.answer(question, language);
  }

  private async answer(text: string, language: QALanguage | null) {
    const turn = this.begin(text);
    turn.language = language;
    this.languageAskedFor = null;
    this.meant = null;
    this.missed = false;
    this.set({ transcript: text, answer: '', notes: [], sources: [], message: null, phase: 'thinking', level: 0, language });
    let answer: VoiceAnswer;
    try {
      answer = await this.within(turn.abort, (signal) => this.deps.ask(text, language, [...this.earlier], signal));
    } catch (error) {
      if (!(await this.mayGoOn(turn))) return;
      turn.remembered = true; // it can be asked again, but nothing follows from it
      const code = codeOf(error);
      if (code === 'QA_NOT_CONFIGURED') {
        this.fail('Grounded answers are not configured on this deployment yet. You can still search approved sources.');
      } else {
        this.fail("Sorry, I couldn't check the records just now. Please try again.", true);
      }
      return;
    }
    if (!(await this.mayGoOn(turn))) return;
    this.remember(text, answer);
    turn.remembered = true;
    const askedBack = (kind: string) => answer.clarifications?.some((item) => item.kind === kind) ?? false;
    if (askedBack('language')) this.languageAskedFor = text;
    if (askedBack('say_again') && this.unheard) {
      await this.askToRepeat();
      return;
    }
    this.meant = answer.did_you_mean ?? null;
    if (this.meant) turn.question = null; // it may not be what they asked
    else this.unheard = askedBack('say_again') ? 1 : 0;
    this.lastSpeech = answer.speech ?? null;
    const shown = shownAnswer(answer);
    this.set({
      ...shown,
      answer: shown.answer || "I don't have an answer to that yet.",
      outcome: answer.outcome,
      transcript: text,
      turns: this.snap.turns + 1,
      language: language ?? asLanguage(answer.original_language),
    });
    if (!answer.speech) {
      this.turn = null;
      this.listen(this.meant ? YES_OR_NO : TEXT_ONLY);
      return;
    }
    await this.speak(answer.speech, turn);
  }

  private remember(text: string, answer: VoiceAnswer) {
    this.lastAsked = null;
    if (answer.outcome === 'unavailable' || answer.outcome === 'out_of_scope') return;
    // It was, or may be, not what they asked.
    if (answer.did_you_mean || answer.clarifications?.some((item) => item.kind === 'say_again')) return;
    const kind = answer.clarifications?.find((item) => item.kind && ASKED_BACK.includes(item.kind))?.kind;
    this.addEarlier(answer.understood_as || text, (kind as AskedBack | undefined) ?? null);
  }

  private addEarlier(question: string, askedBack: AskedBack | null = null) {
    this.lastAsked = question;
    this.earlier = [...this.earlier, { question, asked_back: askedBack }].slice(-MAX_EARLIER);
  }

  private async follow(command: VoiceCommand, text: string, interrupting: boolean) {
    if (command === 'end' || (command === 'stop' && !interrupting)) {
      this.stop();
      this.set({ transcript: text, message: STOPPED });
      return;
    }
    if (command === 'stop' || command === 'wait') {
      this.listen();
      return;
    }
    if (command === 'repeat') {
      if (this.lastSpeech) await this.speak(this.lastSpeech, this.begin(null));
      else this.listen(this.meant ? YES_OR_NO : this.snap.answer ? TEXT_ONLY : NOTHING_TO_REPEAT);
      return;
    }
    const turn = this.begin(null);
    this.set({ transcript: text, phase: 'thinking', message: null });
    // Asked for each time, because the signature on the wording expires.
    const status = await this.deps.checkStatus().catch(() => null);
    if (await this.mayGoOn(turn)) await this.say('thanks', status, turn, WELCOME);
  }

  /**
   * A fixed reply in the conversation's language: spoken, or written where that language cannot be
   * spoken. `words` are shown if there is neither.
   */
  private async say(
    kind: FixedReply,
    status: VoiceSessionStatus | null,
    turn: Turn,
    words: string | null,
    { more = false, language = this.snap.language }: { more?: boolean; language?: QALanguage | null } = {}
  ) {
    const local = language ? status?.replies?.by_language?.[language]?.[kind] : null;
    const written = language && !local ? status?.replies?.written?.[language]?.[kind] : null;
    const binding = local ?? (written ? null : status?.replies?.[kind]);
    if (binding) {
      if (kind === 'languages') this.closeMic(); // or InfoTrust would hear itself name them
      await this.speak(binding, turn, { courtesy: binding.text, more });
    } else if (!more) {
      this.turn = null;
      this.listen(written ?? words);
    }
  }

  /** Listen for the next thing the person says. `message` replaces the usual caption. */
  private listen(message: string | null = null) {
    if (!this.mic && !this.talking) {
      // They tapped a question, and never asked to be listened to.
      this.set({ phase: 'idle', level: 0, message });
      return;
    }
    if (!this.mic) {
      // Closed while the languages were read out.
      void this.openMic().then((open) => {
        if (!open) return;
        this.detector.ownEnded();
        this.listen(message);
      });
      return;
    }
    this.quietFrames = 0;
    this.deps.cue?.('listen');
    this.set({ phase: 'listening', level: 0, message });
  }

  private begin(question: string | null): Turn {
    this.cancelTurn();
    const turn: Turn = {
      abort: new AbortController(), question, language: this.snap.language, remembered: false, saying: '', fixed: false, hold: null,
    };
    this.turn = turn;
    return turn;
  }

  /** Nothing of the present turn may be shown or spoken after this. */
  private cancelTurn() {
    const { turn } = this;
    this.playback?.stop();
    this.playback = null;
    if (!turn) return;
    this.turn = null;
    // "And in Lagos?" may still follow a question that was cut short.
    if (turn.question && !turn.remembered) this.addEarlier(turn.question);
    turn.abort.abort();
    turn.hold?.settle();
  }

  /** Waits while the person may be interrupting. False once the turn has been cancelled. */
  private async mayGoOn(turn: Turn): Promise<boolean> {
    while (this.turn === turn && turn.hold) await turn.hold.settled;
    return this.turn === turn;
  }

  /**
   * The speech service sometimes fails once. The recording, or the text, is still here, so
   * try again before asking the person to repeat themselves.
   */
  private async twice<T>(abort: AbortController, run: (signal: AbortSignal) => Promise<T>): Promise<T> {
    try {
      return await this.within(abort, run);
    } catch (error) {
      if (abort.signal.aborted || !(error as { again?: boolean }).again) throw error;
      return this.within(abort, run);
    }
  }

  /** A request that ends with `abort`, or when the service takes too long. */
  private async within<T>(abort: AbortController, run: (signal: AbortSignal) => Promise<T>): Promise<T> {
    let timer: unknown;
    const late = new AbortController();
    const cancelled = () => late.abort();
    abort.signal.addEventListener('abort', cancelled);
    try {
      return await Promise.race([
        run(late.signal).catch((error: unknown) => {
          // The service answered, with an error that may pass. Our own time limit is not one.
          const code = codeOf(error);
          throw code === 'VOICE_PROVIDER_TIMEOUT' || code === 'VOICE_PROVIDER_ERROR'
            ? Object.assign(new Error('failed once'), { code, again: true })
            : error;
        }),
        new Promise<never>((_, reject) => {
          timer = this.deps.setTimer(() => {
            reject(Object.assign(new Error('too slow'), { code: 'VOICE_PROVIDER_TIMEOUT' }));
            late.abort();
          }, this.deps.requestMs);
        }),
      ]);
    } finally {
      this.deps.clearTimer(timer);
      abort.signal.removeEventListener('abort', cancelled);
    }
  }

  /**
   * `courtesy` is the caption of a reply that is not an answer: if it cannot be spoken, it is
   * only shown. With `more`, something else follows it.
   */
  private async speak(binding: SpeechBinding, turn: Turn, { courtesy, more = false }: { courtesy?: string; more?: boolean } = {}) {
    turn.saying = binding.text;
    turn.fixed = courtesy !== undefined;
    this.set({ phase: 'speaking', message: courtesy ?? 'Speaking…', level: 0 });
    try {
      const audio = await this.audioFor(binding, turn.abort);
      if (!(await this.mayGoOn(turn))) return;
      this.playback = this.deps.play(audio);
      await this.playback.done;
    } catch (error) {
      if (!(await this.mayGoOn(turn))) return;
      this.playback = null;
      if (courtesy) {
        if (more) return;
        this.turn = null;
        this.listen(courtesy);
        return;
      }
      const code = codeOf(error);
      const isVoiceCode = code?.startsWith('VOICE_') ?? false;
      this.fail(
        isVoiceCode ? voiceFailureMessage(code) : 'The answer could not be played. Try again.',
        isVoiceCode ? voiceFailureIsRetryable(code) : true
      );
      return;
    }
    if (!(await this.mayGoOn(turn))) return;
    this.playback = null;
    turn.saying = '';
    if (more) return;
    this.turn = null;
    this.listen();
  }

  /** Audio already fetched for exactly these words, or new audio, kept for next time. */
  private async audioFor(binding: SpeechBinding, abort: AbortController): Promise<Blob> {
    const key = `${binding.language}\n${binding.text}`;
    const kept = this.keptAudio.get(key);
    if (kept) {
      this.keptAudio.delete(key);
      this.keptAudio.set(key, kept);
      return kept;
    }
    const audio = await this.twice(abort, (signal) => this.deps.synthesize(binding, signal));
    if (abort.signal.aborted) return audio;
    this.keptAudio.set(key, audio);
    while (this.keptAudio.size > MAX_KEPT_AUDIO) this.keptAudio.delete(this.keptAudio.keys().next().value as string);
    return audio;
  }
}

function codeOf(error: unknown): string | null {
  const code = (error as { code?: unknown } | null)?.code;
  return typeof code === 'string' ? code : null;
}
