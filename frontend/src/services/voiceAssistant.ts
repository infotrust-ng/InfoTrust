/**
 * infoTrust voice assistant engine (English, on-device).
 *
 * Talk to infoTrust, hear the answer, interrupt it at any time, and wake it by
 * saying "InfoTrust" or "Info". The engine is UI-free and receives everything
 * it touches (speech recognition, speech output, the QA API, cached updates)
 * as dependencies, so it can be tested without a microphone.
 *
 * Privacy rules (see backend/app/modules/ai/VOICE_ASSISTANT.md):
 * - Speech recognition must run ON THE DEVICE (`processLocally = true`). If the
 *   browser can't do that, voice is unavailable; audio is never sent to a
 *   cloud speech service.
 * - The wake word is opt-in, off by default, and also on-device only.
 * - Voice questions reach the QA API with `transcript_confirmed: true` only
 *   after the user confirmed the transcript: either explicitly ("yes"), or by
 *   hearing it read back in full without objecting.
 * - Only the backend's validated `display` blocks are spoken, never raw model
 *   output.
 *
 * Wake words: the on-device recogniser writes accented pronunciations of
 * "InfoTrust" in many ways ("info trust", "infor trust", "imfo trust",
 * "in for trust"...). `matchWakePhrase` accepts these with fuzzy matching. A
 * dedicated wake-word model trained on Nigerian voices can replace it later
 * behind the same interface.
 */

// ---------------------------------------------------------------------------
// Pure text helpers (exported for tests)
// ---------------------------------------------------------------------------

export function normalize(text: string): string {
  return text
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9' ]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function editDistance(a: string, b: string): number {
  const dp = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    let prev = dp[0];
    dp[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const tmp = dp[j];
      dp[j] = Math.min(dp[j] + 1, dp[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = tmp;
    }
  }
  return dp[b.length];
}

const WAKE_PREFIXES = new Set(['hey', 'hi', 'ok', 'okay', 'oya', 'abeg', 'please', 'hello', 'yo', 'e', 'eh']);
const FULL_WAKE = 'infotrust';
/** Single words the recogniser produces for a short "info" in Nigerian accents. */
const SHORT_WAKE = new Set(['info', 'infor', 'imfo', 'enfo', 'infoh', 'infoo', 'infos']);

export interface WakeMatch {
  matched: boolean;
  /** Words spoken after the wake phrase, e.g. a question in the same breath. */
  remainder: string;
}

/**
 * Detects "InfoTrust" / "Info" at the start of an utterance (optionally after
 * "hey", "ok", "oya"...). Matching only at the start keeps false triggers
 * from ordinary conversation low.
 */
export function matchWakePhrase(text: string): WakeMatch {
  // Keep the original words so a question said after the wake word keeps its
  // capitals and punctuation; match on the normalized form.
  const tokens = text
    .trim()
    .split(/\s+/)
    .map((orig) => ({ orig, norm: normalize(orig).replace(/ /g, '') }))
    .filter((t) => t.norm);
  const words = tokens.map((t) => t.norm);
  const rest = (from: number) =>
    tokens
      .slice(from)
      .map((t) => t.orig)
      .join(' ')
      .replace(/^[,.:;!?\s]+/, '');
  let start = 0;
  while (start < words.length && start < 2 && WAKE_PREFIXES.has(words[start])) start++;
  // "infotrust" may arrive as 1-3 words ("in for trust"). Pick the closest
  // match, preferring fewer words so the next word isn't swallowed.
  let best: { span: number; dist: number } | null = null;
  for (const span of [1, 2, 3]) {
    if (start + span > words.length) continue;
    const joined = words.slice(start, start + span).join('');
    if (joined.length < 7) continue;
    const dist = editDistance(joined, FULL_WAKE);
    if (dist <= 2 && (!best || dist < best.dist)) best = { span, dist };
  }
  if (best) return { matched: true, remainder: rest(start + best.span) };
  if (start < words.length && SHORT_WAKE.has(words[start])) {
    return { matched: true, remainder: rest(start + 1) };
  }
  return { matched: false, remainder: '' };
}

export type VoiceCommand = 'stop' | 'repeat' | 'next' | 'previous' | 'read_updates' | 'yes' | 'no';

const COMMANDS: Array<[VoiceCommand, RegExp]> = [
  ['stop', /^(stop|cancel|quiet|be quiet|shut up|enough|pause|abeg stop|make you stop|stop it|thats enough|that's enough|okay stop|ok stop)$/],
  ['repeat', /^(repeat|say (it|that) again|again|come again|what did you say|pardon|i didn'?t (hear|get) (it|that))$/],
  ['next', /^(next|next one|next update|go on|continue|carry on|another one)$/],
  ['previous', /^(previous|back|go back|last one|previous one|previous update)$/],
  ['read_updates', /^(read|read (the )?(latest )?(updates|news)|(the )?latest updates|what'?s new|whats new|any updates|news|updates|wetin dey happen|wetin dey sup)$/],
  ['yes', /^(yes|yeah|yep|yup|correct|right|that'?s right|thats right|sure|go ahead|ok|okay|send|send it|na so|ehen|exactly)$/],
  ['no', /^(no|nope|nah|wrong|that'?s wrong|thats wrong|not that|no be so|incorrect)$/],
];

/** Short spoken commands. Anything else is treated as a question. */
export function parseCommand(text: string): VoiceCommand | null {
  const t = normalize(text).replace(/^(please|abeg|infotrust|info) /, '').replace(/ (please|abeg)$/, '');
  for (const [command, pattern] of COMMANDS) if (pattern.test(t)) return command;
  return null;
}

/**
 * True when what the microphone heard is most likely the assistant's own
 * voice coming back through the speakers (so it must not count as the user
 * interrupting).
 */
export function isLikelyEcho(heard: string, speaking: string): boolean {
  const h = normalize(heard).split(' ').filter((w) => w.length > 1);
  if (h.length === 0) return true;
  const s = new Set(normalize(speaking).split(' '));
  const overlap = h.filter((w) => s.has(w)).length;
  return overlap / h.length >= 0.6;
}

export function splitSentences(text: string): string[] {
  return text
    .replace(/\s+/g, ' ')
    .split(/(?<=[.!?])\s+(?=[A-Z0-9"'(])/)
    .map((s) => s.trim())
    .filter(Boolean);
}

type TextLike = string | { text: string; lang?: string } | null | undefined;
export interface SpeakableAnswer {
  outcome: string;
  headline: TextLike;
  statements: Array<{ text: TextLike }>;
  caveats?: Array<{ text: TextLike }>;
  display?: Array<{ role: string; text: TextLike }>;
}

const DISPLAY_ROLES = new Set(['headline', 'clarification', 'statement', 'translation', 'caveat', 'source']);

/** Keep each supported display block intact, including its punctuation and source wording. */
export function answerToSentences(answer: SpeakableAnswer): string[] {
  const failure = ["I couldn't get a checked answer for that. Please try again."];
  if (!Array.isArray(answer?.display) || !answer.display.length) return failure;
  const blocks: string[] = [];
  for (const block of answer.display) {
    if (!block || !DISPLAY_ROLES.has(block.role)) return failure;
    const text = typeof block.text === 'string' ? block.text : block.text?.text;
    if (typeof text !== 'string' || !text.trim() || text.length > 2000) return failure;
    if (typeof block.text === 'object' && block.text?.lang !== undefined && typeof block.text.lang !== 'string') {
      return failure;
    }
    blocks.push(text);
  }
  return blocks;
}

export function describeAge(iso: string, now: number = Date.now()): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes === 1) return '1 minute ago';
  if (minutes < 60) return `${minutes} minutes ago`;
  const hours = Math.floor(minutes / 60);
  if (hours === 1) return '1 hour ago';
  if (hours < 24) return `${hours} hours ago`;
  return `on ${new Date(iso).toLocaleDateString('en-NG', { day: 'numeric', month: 'long', year: 'numeric' })}`;
}

export function savedAgeNotice(syncedAt: string | null, online: boolean): string {
  const reason = online ? "InfoTrust couldn't be reached." : "You're offline.";
  const age = syncedAt && Number.isFinite(Date.parse(syncedAt)) && Date.parse(syncedAt) <= Date.now()
    ? `Last synced ${describeAge(syncedAt)}.`
    : 'The sync time is unknown.';
  return `${reason} Reading saved data. ${age}`;
}

export interface SpeakableUpdate {
  claim: string;
  label: string;
  summary: string;
  published_at: string;
  last_checked_at: string;
}

const spokenDate = (iso: string) =>
  new Date(iso).toLocaleDateString('en-NG', { day: 'numeric', month: 'long', year: 'numeric' });

export function updateToSentences(u: SpeakableUpdate, index: number, total: number): string[] {
  const verdict = u.label.replace(/_/g, ' ');
  return [
    `Update ${index + 1} of ${total}.`,
    ...splitSentences(`Claim: ${u.claim}`),
    `Verdict: ${verdict}.`,
    ...splitSentences(u.summary),
    `Published ${spokenDate(u.published_at)}. Last checked ${spokenDate(u.last_checked_at)}.`,
  ];
}

// ---------------------------------------------------------------------------
// Engine
// ---------------------------------------------------------------------------

/** The subset of the Web Speech `SpeechRecognition` API the engine uses. */
export interface RecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  processLocally?: boolean;
  onspeechstart?: (() => void) | null;
  onresult: ((event: any) => void) | null;
  onerror: ((event: any) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

export interface RecognitionStatic {
  available?: (opts: { langs: string[]; processLocally: boolean }) => Promise<string>;
  install?: (opts: { langs: string[]; processLocally: boolean }) => Promise<boolean>;
}

export type VoiceState =
  | 'checking'
  | 'unsupported'
  | 'needs_download'
  | 'downloading'
  | 'idle'
  | 'sleeping'
  | 'listening'
  | 'confirming'
  | 'thinking'
  | 'speaking';

export interface VoiceTurn {
  id: number;
  role: 'user' | 'assistant';
  text: string;
}

export interface VoiceSnapshot {
  state: VoiceState;
  interim: string;
  turns: VoiceTurn[];
  wakeEnabled: boolean;
  lang: string | null;
  message: string | null;
  pendingQuestion: string | null;
}

export type Cue = 'wake' | 'listen' | 'done' | 'error';

export interface VoiceDeps {
  createRecognition: () => RecognitionLike | null;
  recognitionStatic: RecognitionStatic | null;
  speak: (text: string, lang: string, onEnd: () => void, onError: () => void) => void;
  cancelSpeech: () => void;
  ask: (text: string) => Promise<SpeakableAnswer>;
  loadUpdates: () => Promise<SpeakableUpdate[] | {
    items: SpeakableUpdate[];
    cached: boolean;
    syncedAt: string | null;
  }>;
  isOnline: () => boolean;
  lastSyncedAt: () => string | null;
  cue: (cue: Cue) => void;
  /** Recogniser confidence (0..1) at or above which a read-back is enough confirmation. */
  confidenceThreshold?: number;
  /** How long to wait for a follow-up after the assistant finishes speaking. */
  followUpMs?: number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
}

/** English variants to try for on-device recognition, Nigerian English first. */
export const CANDIDATE_LANGS = ['en-NG', 'en-GB', 'en-US'];

export class VoiceAssistant {
  private deps: Required<Pick<VoiceDeps, 'confidenceThreshold' | 'followUpMs'>> & VoiceDeps;
  private snap: VoiceSnapshot = {
    state: 'checking',
    interim: '',
    turns: [],
    wakeEnabled: false,
    lang: null,
    message: null,
    pendingQuestion: null,
  };
  private listeners = new Set<() => void>();
  private recognition: RecognitionLike | null = null;
  private recognitionRunning = false;
  private wantRecognition = false;
  private turnId = 0;
  private speechQueue: string[] = [];
  private speakingText = '';
  private lastSpoken: string[] = [];
  private afterSpeech: (() => void) | null = null;
  private timer: unknown = null;
  private autoConfirm = false;
  private cachedUpdates = false;
  private updatesSyncedAt: string | null = null;
  private replayUpdate = false;
  private requestSeq = 0;
  private wakeResultIndex = -1;
  private updates: SpeakableUpdate[] = [];
  private updateIndex = -1;

  constructor(deps: VoiceDeps) {
    this.deps = {
      confidenceThreshold: 0.85,
      followUpMs: 8000,
      setTimer: (fn, ms) => setTimeout(fn, ms),
      clearTimer: (id) => clearTimeout(id as ReturnType<typeof setTimeout>),
      ...deps,
    };
  }

  // --- subscription (works with React's useSyncExternalStore) ---
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = () => this.snap;
  private set(patch: Partial<VoiceSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    this.listeners.forEach((fn) => fn());
  }
  private addTurn(role: VoiceTurn['role'], text: string) {
    this.set({ turns: [...this.snap.turns, { id: ++this.turnId, role, text }].slice(-30) });
  }

  // --- setup ---

  /** Finds an English language that can be recognised on this device. */
  async init(): Promise<void> {
    const probe = this.deps.createRecognition();
    if (!probe || !('processLocally' in probe)) {
      this.set({ state: 'unsupported', message: "This browser can't recognise speech. Use Chrome, or type your question." });
      return;
    }
    const stat = this.deps.recognitionStatic;
    if (!stat?.available) {
      this.set({
        state: 'unsupported',
        message:
          "This browser can't recognise speech on your device, and infoTrust doesn't send your voice to online speech services. Use an up-to-date Chrome, or type your question.",
      });
      return;
    }
    let downloadable: string | null = null;
    for (const lang of CANDIDATE_LANGS) {
      let status = 'unavailable';
      try {
        status = await stat.available({ langs: [lang], processLocally: true });
      } catch {
        status = 'unavailable';
      }
      if (status === 'available') {
        this.set({ state: 'idle', lang, message: null });
        return;
      }
      if ((status === 'downloadable' || status === 'downloading') && !downloadable) downloadable = lang;
    }
    if (downloadable) {
      this.set({
        state: 'needs_download',
        lang: downloadable,
        message: 'To listen privately on your device, Chrome needs to download an English speech pack once (about 60 MB). Use Wi-Fi if you can.',
      });
      return;
    }
    this.set({
      state: 'unsupported',
      message: "On-device speech recognition isn't available on this device. Type your question instead.",
    });
  }

  async installLanguagePack(): Promise<void> {
    const lang = this.snap.lang;
    const install = this.deps.recognitionStatic?.install;
    if (!lang || !install) return;
    this.set({ state: 'downloading', message: 'Downloading the English speech pack...' });
    let ok = false;
    try {
      ok = await install({ langs: [lang], processLocally: true });
    } catch {
      ok = false;
    }
    if (ok) this.set({ state: 'idle', message: null });
    else this.set({ state: 'needs_download', message: "The speech pack didn't download. Check your connection and try again." });
  }

  get ready(): boolean {
    return !['checking', 'unsupported', 'needs_download', 'downloading'].includes(this.snap.state);
  }

  // --- public controls ---

  /** Push-to-talk: start listening for one question now. */
  startListening() {
    if (!this.ready) return;
    this.requestSeq++;
    this.set({ pendingQuestion: null, message: null });
    this.interruptSpeech();
    this.deps.cue('listen');
    this.toListening();
  }

  /** Stop voice, including wake-word listening. */
  stop() {
    if (!this.ready) return;
    this.requestSeq++;
    this.set({ pendingQuestion: null, wakeEnabled: false, message: null });
    this.interruptSpeech();
    this.clearTimer();
    this.deps.cue('done');
    this.toRest();
  }

  setWakeEnabled(on: boolean) {
    if (!this.ready) return;
    this.set({ wakeEnabled: on });
    if (on && this.snap.state === 'idle') {
      this.deps.cue('listen');
      this.toRest();
    }
    if (!on && this.snap.state === 'sleeping') this.toRest();
  }

  dispose() {
    this.requestSeq++;
    this.stopRecognition();
    this.clearTimer();
    this.interruptSpeech();
    this.listeners.clear();
  }

  // --- states ---

  private toRest() {
    this.set({ interim: '' });
    if (this.snap.wakeEnabled) {
      this.set({ state: 'sleeping' });
      this.ensureRecognition();
    } else {
      this.set({ state: 'idle' });
      this.stopRecognition();
    }
  }

  private toListening(timeoutMs = 10000) {
    this.set({ state: 'listening', interim: '' });
    this.ensureRecognition();
    this.startTimer(timeoutMs, () => {
      if (this.snap.state === 'listening') {
        this.deps.cue('done');
        this.toRest();
      }
    });
  }

  // --- recognition plumbing ---

  private ensureRecognition() {
    this.wantRecognition = true;
    if (this.recognitionRunning) return;
    if (!this.recognition) {
      const rec = this.deps.createRecognition();
      if (!rec || !('processLocally' in rec)) {
        this.wantRecognition = false;
        this.set({ state: 'unsupported', wakeEnabled: false, message: 'Private voice input is unavailable. Type your question.' });
        return;
      }
      rec.lang = this.snap.lang || 'en-US';
      rec.continuous = true;
      rec.interimResults = true;
      rec.processLocally = true;
      if (rec.processLocally !== true) {
        this.wantRecognition = false;
        this.set({ state: 'unsupported', wakeEnabled: false, message: 'Private voice input is unavailable. Type your question.' });
        return;
      }
      // Speech can begin before the recogniser produces an interim transcript.
      rec.onspeechstart = () => { this.autoConfirm = false; };
      rec.onresult = (e) => this.onResult(e);
      rec.onerror = (e) => this.onError(e);
      rec.onend = () => {
        this.recognitionRunning = false;
        this.wakeResultIndex = -1;
        // Browsers end sessions after silence; keep listening while needed.
        this.autoConfirm = false;
        if (this.wantRecognition) this.deps.setTimer!(() => {
          if (this.wantRecognition && this.recognition === rec) this.ensureRecognition();
        }, 250);
      };
      this.recognition = rec;
    }
    try {
      this.recognition.start();
      this.recognitionRunning = true;
    } catch {
      this.onError({ error: 'audio-capture' });
    }
  }

  private stopRecognition() {
    this.wantRecognition = false;
    const rec = this.recognition;
    if (!rec) return;
    rec.onspeechstart = null;
    rec.onresult = null;
    rec.onerror = null;
    rec.onend = null;
    this.recognition = null;
    this.recognitionRunning = false;
    this.wakeResultIndex = -1;
    try { rec.abort(); } catch { /* already ended */ }
  }

  private onError(e: { error?: string }) {
    const code = e?.error;
    if (code === 'no-speech' || code === 'aborted') {
      this.autoConfirm = false;
      return;
    }
    this.stop();
    const pack = code === 'service-not-allowed' || code === 'language-not-supported';
    this.set({
      state: pack ? 'needs_download' : 'idle',
      message: pack ? 'An English speech pack is needed to listen privately.'
        : 'Microphone unavailable. Check microphone access or type your question.',
    });
    this.deps.cue('error');
  }

  private onResult(event: any) {
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      const alt = result[0];
      let text: string = alt?.transcript || '';
      const confidence: number = typeof alt?.confidence === 'number' ? alt.confidence : 0;
      if (!text.trim()) continue;
      const state = this.snap.state;

      if (state === 'sleeping') {
        if (parseCommand(text) === 'stop') {
          this.stop();
          return;
        }
        const wake = matchWakePhrase(text);
        if (!wake.matched) continue;
        this.wakeResultIndex = i;
        this.deps.cue('wake');
        this.toListening();
        text = wake.remainder;
        if (!text) continue;
      } else if (i === this.wakeResultIndex) {
        // Same breath as the wake word: drop the wake word from the text.
        const wake = matchWakePhrase(text);
        if (wake.matched) text = wake.remainder;
        if (!text) continue;
      }

      const command = parseCommand(text);
      if (command === 'stop') {
        this.stop();
        return;
      }
      const echo = this.speakingText !== '' && isLikelyEcho(text, this.speakingText);
      if (this.snap.state === 'confirming') {
        // Any possible correction holds automatic send, even before a final result.
        // Ignore fragments of our own utterance, but allow an explicit objection.
        if (this.speakingText && normalize(this.speakingText).includes(normalize(text)) && command !== 'no') continue;
        this.autoConfirm = false;
        this.interruptSpeech();
      }

      if (this.snap.state === 'speaking' || this.snap.state === 'thinking') {
        if (command === 'no' && result.isFinal && !echo) {
          this.requestSeq++;
          this.addTurn('user', text);
          this.say(['Okay. Please ask again.'], () => this.toListening());
          return;
        }
        // Barge-in: the user started talking over the assistant.
        const words = normalize(text).split(' ').filter(Boolean).length;
        if (words < 2 || echo) continue;
        this.requestSeq++;
        this.interruptSpeech();
        this.deps.cue('listen');
        this.toListening();
      } else if (echo && this.snap.state !== 'confirming') {
        continue; // the assistant hearing its own prompt
      }

      if (this.snap.state !== 'listening' && this.snap.state !== 'confirming') continue;

      if (!result.isFinal) {
        this.set({ interim: text });
        if (this.snap.state === 'listening') this.startTimer(10000, () => {
          if (this.snap.state === 'listening') this.toRest();
        });
        continue;
      }
      this.set({ interim: '' });
      this.handleUtterance(text.trim(), confidence);
    }
  }

  // --- conversation logic ---

  private handleUtterance(text: string, confidence: number) {
    this.clearTimer();
    const command = parseCommand(text);

    if (this.snap.state === 'confirming' && this.snap.pendingQuestion !== null) {
      if (command === 'repeat') {
        this.autoConfirm = false;
        this.say([`I heard: ${this.snap.pendingQuestion}`], () => {}, { state: 'confirming' });
        return;
      }
      if (command === 'yes') {
        this.addTurn('user', text);
        this.confirmQuestion();
        return;
      }
      if (command === 'no') {
        this.addTurn('user', text);
        this.set({ pendingQuestion: null });
        this.say(['Please say your question again.'], () => this.toListening());
        return;
      }
      this.set({ pendingQuestion: null });
    }

    this.addTurn('user', text);

    switch (command) {
      case 'stop':
        this.stop();
        return;
      case 'repeat':
        if (this.replayUpdate) this.readUpdates(this.updateIndex, true);
        else if (this.lastSpoken.length) this.say(this.lastSpoken, () => this.afterAnswer());
        else this.say(["I haven't said anything yet. Ask me about the election."], () => this.afterAnswer());
        return;
      case 'read_updates':
        this.readUpdates(0);
        return;
      case 'next':
        this.readUpdates(this.updateIndex + 1);
        return;
      case 'previous':
        this.readUpdates(Math.max(0, this.updateIndex - 1), true);
        return;
      case 'yes':
      case 'no':
        this.say(['What would you like to know about the election?'], () => this.toListening());
        return;
    }

    if (normalize(text).split(' ').length < 2) {
      this.say(["Sorry, I didn't catch that. Please ask again."], () => this.toListening());
      return;
    }

    if (!this.deps.isOnline()) {
      this.say(
        [
          "You're offline, so I can't check new questions right now.",
          'I can read the election updates saved on this device. Say: read updates.',
        ],
        () => this.afterAnswer()
      );
      return;
    }

    this.set({ pendingQuestion: text, message: null });
    this.autoConfirm = confidence >= this.deps.confidenceThreshold && this.recognitionRunning;
    const prompt = this.autoConfirm
      ? `Say no to change the question. I heard: ${text}`
      : `I heard: ${text}`;
    this.say([prompt], () => {
      if (this.autoConfirm) this.confirmQuestion();
      else this.say(['Send this question, or say it again.'], () => {}, { state: 'confirming' });
    }, { state: 'confirming' });
  }

  /** Starting an edit immediately holds the draft for explicit confirmation. */
  editQuestion(text: string) {
    if (this.snap.state !== 'confirming') return;
    this.autoConfirm = false;
    this.interruptSpeech();
    this.set({ pendingQuestion: text });
  }

  confirmQuestion() {
    const question = this.snap.pendingQuestion?.trim();
    if (!question || this.snap.state !== 'confirming') return;
    this.autoConfirm = false;
    this.set({ pendingQuestion: null, message: null });
    void this.askQuestion(question);
  }

  private async askQuestion(question: string) {
    const seq = ++this.requestSeq;
    try {
      const response = this.deps.ask(question);
      this.say(['Checking.'], () => {}, { state: 'thinking' });
      const answer = await response;
      if (seq !== this.requestSeq) return;
      this.replayUpdate = false;
      this.say(answerToSentences(answer), () => this.afterAnswer(), { remember: true });
    } catch {
      if (seq !== this.requestSeq) return;
      this.say(["I couldn't reach InfoTrust. You can say read updates."], () => this.afterAnswer());
    }
  }

  private async readUpdates(index: number, useLoadedFeed = false) {
    const seq = ++this.requestSeq;
    this.set({ state: 'thinking' });
    if ((!useLoadedFeed && index === 0) || this.updates.length === 0) {
      try {
        const feed = await this.deps.loadUpdates();
        if (seq !== this.requestSeq) return;
        this.updates = Array.isArray(feed) ? feed : feed.items;
        this.cachedUpdates = Array.isArray(feed) ? !this.deps.isOnline() : feed.cached;
        this.updatesSyncedAt = Array.isArray(feed) ? this.deps.lastSyncedAt() : feed.syncedAt;
      } catch {
        if (seq !== this.requestSeq) return;
        this.updates = [];
        this.replayUpdate = false;
      }
    }
    if (this.updates.length === 0) {
      this.say(['There are no election updates saved yet. Connect to the internet once to save them.'], () => this.afterAnswer());
      return;
    }
    if (index >= this.updates.length) {
      this.say(["That's all the updates for now. Say: read updates, to start again."], () => this.afterAnswer());
      return;
    }
    this.updateIndex = index;
    const intro: string[] = [];
    this.replayUpdate = true;
    if (this.cachedUpdates || !this.deps.isOnline()) {
      intro.push(savedAgeNotice(this.updatesSyncedAt, this.deps.isOnline()));
    }
    const more = index + 1 < this.updates.length ? ['Say next for the next update, or ask me a question.'] : [];
    this.say([...intro, ...updateToSentences(this.updates[index], index, this.updates.length), ...more], () => this.afterAnswer(), {
      remember: true,
    });
  }

  /** After answering, listen for a follow-up without needing the wake word. */
  private afterAnswer() {
    this.deps.cue('listen');
    this.toListening(this.deps.followUpMs);
  }

  // --- speech output ---

  private say(
    sentences: string[],
    then: () => void,
    opts: { remember?: boolean; state?: VoiceState } = {}
  ) {
    this.interruptSpeech();
    this.clearTimer();
    const clean = sentences.filter((s) => s.trim());
    if (opts.remember) this.lastSpoken = clean;
    this.addTurn('assistant', clean.join(' '));
    this.speechQueue = [...clean];
    this.afterSpeech = then;
    this.set({ state: opts.state ?? 'speaking', interim: '' });
    this.ensureRecognition(); // keep listening so the user can interrupt
    this.speakNext();
  }

  private speakNext() {
    const next = this.speechQueue.shift();
    if (next === undefined) {
      this.speakingText = '';
      const then = this.afterSpeech;
      this.afterSpeech = null;
      then?.();
      return;
    }
    this.speakingText = next;
    const token = this.afterSpeech;
    this.deps.speak(next, this.snap.lang || 'en-NG', () => {
      if (this.afterSpeech !== token) return; // interrupted
      this.speakNext();
    }, () => {
      if (this.afterSpeech !== token) return;
      this.interruptSpeech();
      if (this.snap.state === 'confirming') {
        this.autoConfirm = false;
        this.set({ message: 'Read-back unavailable. Review your question and choose Send, or say it again.' });
      } else {
        this.set({ message: 'Speech unavailable. Read the conversation on screen.' });
        if (this.snap.state !== 'thinking') this.toRest();
      }
    });
  }

  private interruptSpeech() {
    this.speechQueue = [];
    this.speakingText = '';
    this.afterSpeech = null;
    this.deps.cancelSpeech();
  }

  // --- timers ---

  private startTimer(ms: number, fn: () => void) {
    this.clearTimer();
    this.timer = this.deps.setTimer!(fn, ms);
  }

  private clearTimer() {
    if (this.timer !== null) this.deps.clearTimer!(this.timer);
    this.timer = null;
  }
}
