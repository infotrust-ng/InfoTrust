import { WakeGate, wakeSettings, type WakeSettings } from './wakeDetection.ts';

/** On-device English recognition, confirmation and validated Reader playback. */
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

export interface WakeMatch {
  matched: boolean;
  /** Words spoken after the wake phrase, e.g. a question in the same breath. */
  remainder: string;
}

/** Accept only the full name, including common local recognition spellings. */
export function matchWakePhrase(text: string): WakeMatch {
  const match = /^(?:hey[ ,]+)?(?:infotrust|info[ -]+trust|infor trust|imfo trust|in for trust|info tros|infotrus)\b[,.!? ]*/i.exec(text.trim());
  return { matched: !!match, remainder: match ? text.trim().slice(match[0].length) : '' };
}

export const SPEECH_RATES = [0.85, 1, 1.25, 1.5, 1.75, 2] as const;
export type ReaderIntent = 'claim' | 'question' | 'auto';
type ResolvedIntent = Exclude<ReaderIntent, 'auto'>;

const QUESTION_SHAPE = /^(?:(?:actually|please|wait|instead)[, ]+)?(?:who|what|where|when|why|how|which|can|could|does|did|do|is|are|has|have|will)\b/i;

/** With `soft`, a preferred claim yields to the choice prompt only for question-shaped speech. */
function resolveIntent(text: string, preferred: ReaderIntent, soft = false) {
  const claim = /^(?:please )?(?:check|verify) (?:this |the |my )?claim(?: that)?[,:. ]+/i;
  const question = /^(?:ask (?:a |this )?question|my question is)[,:. ]+/i;
  if (claim.test(text)) return { kind: 'claim' as const, text: text.replace(claim, '').trim() };
  if (question.test(text)) return { kind: 'question' as const, text: text.replace(question, '').trim() };
  const questionShaped = /\?$/.test(text) || QUESTION_SHAPE.test(text);
  if (preferred !== 'auto' && !(soft && preferred === 'claim' && questionShaped)) return { kind: preferred, text };
  if (preferred === 'auto' && questionShaped) {
    return { kind: 'question' as const, text };
  }
  return { kind: 'auto' as const, text };
}

export type VoiceCommand = 'stop' | 'off' | 'faster' | 'slower' | 'sources' | 'repeat' | 'next' | 'previous' | 'read_updates' | 'yes' | 'no';

const COMMANDS: Array<[VoiceCommand, RegExp]> = [
  ['off', /^turn off voice$/],
  ['sources', /^read (?:the )?sources?$/],
  ['faster', /^(?:faster|speak faster|speed up)$/],
  ['slower', /^(?:slower|speak slower|slow down)$/],
  ['stop', /^(stop|cancel|quiet|be quiet|shut up|enough|pause|abeg stop|make you stop|stop it|thats enough|that's enough|okay stop|ok stop)$/],
  ['repeat', /^(replay|repeat|say (it|that) again|again|come again|what did you say|pardon|i didn'?t (hear|get) (it|that))$/],
  ['next', /^(next|next one|next update|go on|continue|carry on|another one)$/],
  ['previous', /^(previous|back|go back|last one|previous one|previous update)$/],
  ['read_updates', /^(read|read (the )?(latest )?(updates|news)|(the )?latest updates|what'?s new|whats new|any updates|news|updates|wetin dey happen|wetin dey sup)$/],
  ['yes', /^(yes|yeah|yep|yup|correct|right|that'?s right|thats right|sure|go ahead|ok|okay|send|send it|na so|ehen|exactly|check it|check|check am|check that|check this|check claim|check the claim|check my claim)$/],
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

type TextLike = string | { text: string; lang?: string } | null | undefined;
export interface SpeakableAnswer {
  outcome: string;
  headline: TextLike;
  statements: Array<{ text: TextLike }>;
  caveats?: Array<{ text: TextLike }>;
  display?: Array<{ role: string; text: TextLike }>;
}

const DISPLAY_ROLES = new Set(['headline', 'clarification', 'statement', 'translation', 'caveat', 'source']);

export interface ReaderBlock { role: string; text: string; lang?: string }
const NO_ANSWER = "I couldn't get a checked answer for that. Please try again.";

export function readerBlocks(display: SpeakableAnswer['display']): ReaderBlock[] {
  if (!Array.isArray(display) || !display.length) return [];
  const blocks: ReaderBlock[] = [];
  for (const block of display) {
    if (!block || !DISPLAY_ROLES.has(block.role)) return [];
    const text = typeof block.text === 'string' ? block.text : block.text?.text;
    const lang = typeof block.text === 'object' ? block.text?.lang : undefined;
    if (typeof text !== 'string' || !text.trim() || text.length > 2000 ||
        (lang !== undefined && typeof lang !== 'string')) return [];
    blocks.push({ role: block.role, text, lang });
  }
  return blocks;
}

export function answerToSentences(answer: SpeakableAnswer): string[] {
  const blocks = readerBlocks(answer?.display);
  return blocks.length ? blocks.map(block => block.text) : [NO_ANSWER];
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

/** The only status wording shown on screen. Precise states go to screen readers. */
export const PLAIN_STATUS = {
  listening: 'Listening… say your claim',
  checking: 'Checking…',
  preparing: 'Getting voice ready — you can type for now',
  ready: 'Voice is ready',
  unavailable: "Voice isn't available on this phone — please type",
} as const;

export function visibleStatus(
  snap: Pick<VoiceSnapshot, 'state' | 'micBlocked'>,
  ui: { requested?: boolean; declined?: boolean; justReady?: boolean } = {},
): string | null {
  if (snap.micBlocked) return PLAIN_STATUS.unavailable;
  switch (snap.state) {
    case 'listening': return PLAIN_STATUS.listening;
    case 'thinking': return PLAIN_STATUS.checking;
    case 'downloading': return PLAIN_STATUS.preparing;
    case 'checking': return ui.requested ? PLAIN_STATUS.preparing : null;
    case 'unsupported': return ui.requested ? PLAIN_STATUS.unavailable : null;
    case 'needs_download': return ui.requested && ui.declined ? PLAIN_STATUS.unavailable : null;
    case 'idle': return ui.justReady ? PLAIN_STATUS.ready : null;
    default: return null;
  }
}

/** Speech-pack choice on a mic tap: ask Chrome once, prefer online voice on metered links. */
export function packPolicy(o: { declined: boolean; metered: boolean; onlineVoice: boolean }): 'install' | 'online' | 'type' {
  if (o.declined) return o.onlineVoice ? 'online' : 'type';
  if (o.metered) return o.onlineVoice ? 'online' : 'type';
  return 'install';
}

/** Save-data or a cellular link, where available. */
export function isMetered(connection: { saveData?: boolean; type?: string } | undefined | null): boolean {
  return !!connection && (connection.saveData === true || connection.type === 'cellular');
}

export interface SpeakableUpdate {
  claim: string;
  report_id?: string;
  version?: number;
  display?: SpeakableAnswer['display'];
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
  onnomatch?: (() => void) | null;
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
  | 'choosing'
  | 'confirming'
  | 'thinking'
  | 'speaking';

export interface VoiceTurn {
  id: number;
  role: 'user' | 'assistant';
  text: string;
}

export interface VoiceSnapshot {
  intent: ReaderIntent;
  rate: number;
  muted: boolean;
  readingBack: boolean;
  blocks: ReaderBlock[];
  activeBlock: number | null;
  savedNotice: string | null;
  transcript: string;
  state: VoiceState;
  interim: string;
  turns: VoiceTurn[];
  wakeEnabled: boolean;
  lang: string | null;
  message: string | null;
  pendingQuestion: string | null;
  /** The last start failed for a reason other than a missing speech pack. */
  micBlocked: boolean;
  /** InfoTrust is producing speech right now (drives the calm wave). */
  talking: boolean;
  /** The current playback is the public updates list (the only Reader panel use). */
  updates: boolean;
}

export type Cue = 'listen' | 'done' | 'input' | 'error' | 'saved';

export interface VoiceDeps {
  createRecognition: () => RecognitionLike | null;
  recognitionStatic: RecognitionStatic | null;
  createOnlineRecognition?: () => RecognitionLike;
  /** Optional adult-demo host. The ordinary Talk path remains available when it declines. */
  conversation?: (signal: AbortSignal, events: {
    speaking: (active: boolean) => void; end: () => void; fallback: () => void;
  }) => void;
  listenForWake?: (signal: AbortSignal, onScore: (score: number) => void, onFailure: () => void) => void;
  wakeSettings?: WakeSettings;
  speak: (text: string, lang: string, onEnd: () => void, onError: () => void, rate: number, onStart: () => void) => void;
  cancelSpeech: () => void;
  ask: (text: string) => Promise<SpeakableAnswer>;
  checkClaim: (text: string) => Promise<SpeakableAnswer>;
  loadUpdateDisplay?: (update: SpeakableUpdate, cached: boolean) => Promise<{ display: SpeakableAnswer['display']; syncedAt: string | null; cached: boolean }>;
  initialRate?: number;
  saveRate?: (rate: number) => void;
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
  setTimer?: (fn: () => void, ms: number) => unknown;
}

/** English variants to try for on-device recognition, Nigerian English first. */
export const ONLINE_SPEECH_ERROR = 'Online speech could not start. Check microphone access and your connection.';

export const CANDIDATE_LANGS = ['en-NG', 'en-GB', 'en-US'];

export class VoiceAssistant {
  private deps: Required<Pick<VoiceDeps, 'confidenceThreshold'>> & VoiceDeps;
  private snap: VoiceSnapshot = {
    intent: 'auto', rate: 1, muted: false, readingBack: false, blocks: [], activeBlock: null, savedNotice: null, transcript: '',
    state: 'checking',
    interim: '',
    turns: [],
    wakeEnabled: false,
    lang: null,
    message: null,
    pendingQuestion: null,
    micBlocked: false,
    talking: false,
    updates: false,
  };
  private listeners = new Set<() => void>();
  private recognition: RecognitionLike | null = null;
  private recognitionRunning = false;
  // Restoring this state also switches a previously enabled wake listener back to local.
  private onlineTurn?: Pick<VoiceSnapshot, 'state' | 'lang' | 'message'>;
  private wantRecognition = false;
  private turnId = 0;
  private speechQueue: string[] = [];
  private speakingText = '';
  private afterSpeech: (() => void) | null = null;
  private blockOrder: number[] = [];
  private speechToken = 0;
  private misses = 0;
  private autoConfirm = false;
  private cachedUpdates = false;
  private updatesSyncedAt: string | null = null;
  private playbackOrigin: { syncedAt: string | null; cached: boolean } | null = null;
  private requestSeq = 0;
  private wakeResultIndex = -1;
  private conversation?: AbortController;
  private wakeSession: AbortController | null = null;
  private modelScoring = false;
  private stripModelWake = false;
  private wakeGate: WakeGate;
  private updates: SpeakableUpdate[] = [];
  private updateIndex = -1;
  /** Field turns prefer a claim and rest after one answer. */
  private oneShot = false;
  private softIntent = false;

  constructor(deps: VoiceDeps) {
    this.wakeGate = new WakeGate(deps.wakeSettings ?? wakeSettings());
    this.deps = {
      confidenceThreshold: 0.85,
      setTimer: (fn, ms) => setTimeout(fn, ms),
      ...deps,
    };
    this.snap.rate = SPEECH_RATES.find(rate => rate === deps.initialRate) ?? 1;
  }

  // --- subscription (works with React's useSyncExternalStore) ---
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = () => this.snap;
  private set(patch: Partial<VoiceSnapshot>) {
    if (patch.state && patch.state !== 'sleeping') this.stopWakeModel();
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
        message: 'To listen privately on your device, Chrome needs to download an English speech pack once. The size depends on your browser. Use Wi-Fi if you can.',
      });
      return;
    }
    this.set({
      state: 'unsupported',
      message: "On-device speech recognition isn't available on this device. Type your question instead.",
    });
  }

  /** Calls Chrome's install(), which shows its own prompt. Resolves true once voice is ready. */
  async installLanguagePack(): Promise<boolean> {
    const lang = this.snap.lang;
    const install = this.deps.recognitionStatic?.install;
    if (!lang || !install || this.snap.state !== 'needs_download') return false;
    this.set({ state: 'downloading', message: 'Downloading the English speech pack...' });
    let ok = false;
    try {
      ok = await install({ langs: [lang], processLocally: true });
    } catch {
      ok = false;
    }
    if (ok) {
      this.set({ state: 'idle', message: 'Voice is ready.' });
      this.deps.cue('listen');
    } else this.set({ state: 'needs_download', message: "The English speech pack wasn't installed. Type your claim instead." });
    return ok;
  }

  get ready(): boolean {
    return !['checking', 'unsupported', 'needs_download', 'downloading'].includes(this.snap.state);
  }

  // Only a foreground mic gesture invokes this path, after the browser-service disclosure.
  get canStartOnlineField(): boolean {
    return !!this.deps.createOnlineRecognition && this.deps.isOnline() &&
      ['idle', 'sleeping', 'unsupported', 'needs_download'].includes(this.snap.state);
  }

  startOnlineField(): boolean {
    if (!this.canStartOnlineField) return false;
    this.onlineTurn = { state: this.snap.state, lang: this.snap.lang, message: this.snap.message };
    this.stopRecognition();
    this.startLocalListening('claim', true);
    return true;
  }

  stopOnlineField() {
    if (this.onlineTurn) this.stop(false);
  }

  // --- public controls ---

  /** Push-to-talk: start listening for one question now. */
  startListening(intent: ReaderIntent = 'auto', opts: { field?: boolean } = {}) {
    if (!this.ready) return;
    if (!this.onlineTurn && opts.field && this.deps.conversation && this.deps.isOnline()) {
      this.endConversation();
      this.stopRecognition();
      this.interruptSpeech();
      const session = new AbortController();
      this.conversation = session;
      this.requestSeq++;
      this.set({ state: 'listening', intent, pendingQuestion: null, message: null, micBlocked: false,
        blocks: [], savedNotice: null, interim: '', transcript: '', updates: false });
      this.deps.cue('listen');
      const fallback = () => {
        if (session.signal.aborted) return;
        this.endConversation();
        this.startLocalListening(intent, true);
      };
      try {
        this.deps.conversation(session.signal, {
          speaking: active => { if (!session.signal.aborted) this.set({ talking: active }); },
          end: () => { if (!session.signal.aborted) this.stop(false); },
          fallback,
        });
      } catch { fallback(); }
      return;
    }
    this.startLocalListening(intent, !!opts.field);
  }

  private endConversation() {
    this.conversation?.abort();
    this.conversation = undefined;
  }

  private startLocalListening(intent: ReaderIntent, field: boolean) {
    this.endConversation();
    this.requestSeq++;
    this.misses = 0;
    this.stripModelWake = false;
    this.oneShot = field;
    this.softIntent = field && intent === 'claim';
    this.set({ intent, pendingQuestion: null, message: null, micBlocked: false, blocks: [], savedNotice: null, transcript: '', updates: false });
    this.interruptSpeech();
    this.deps.cue('listen');
    this.toListening();
  }

  /** Stop voice, including wake-word listening. */
  stop(disableWake = true, cue = true) {
    if (!this.ready) return;
    this.endConversation();
    this.requestSeq++;
    this.oneShot = false;
    this.softIntent = false;
    this.set({ pendingQuestion: null, wakeEnabled: !disableWake && this.snap.wakeEnabled, message: disableWake ? null : 'Turn stopped.' });
    this.interruptSpeech();
    if (cue) this.deps.cue('done');
    this.toRest();
  }

  setWakeEnabled(on: boolean) {
    if (!this.ready) return;
    this.set({ wakeEnabled: on });
    if (on && this.snap.state === 'idle') {
      this.deps.cue('listen');
      this.toRest();
    }
    if (!on && this.snap.state === 'sleeping') { this.deps.cue('done'); this.toRest(); }
  }

  dispose() {
    this.endConversation();
    this.requestSeq++;
    this.stopWakeModel();
    this.stopRecognition();
    this.interruptSpeech();
    this.listeners.clear();
  }

  // --- states ---

  private stopWakeModel() {
    if (!this.wakeSession) return;
    this.wakeSession.abort();
    this.wakeSession = null;
    this.modelScoring = false;
    this.wakeGate.resetFrames();
  }

  private startWakeModel() {
    if (!this.deps.listenForWake || this.wakeSession) return;
    const session = new AbortController();
    this.wakeSession = session;
    this.deps.listenForWake(session.signal, score => {
      if (session.signal.aborted) return;
      this.modelScoring = true;
      if (this.wakeGate.acceptScore(score, performance.now())) {
        this.startListening('claim', { field: true });
        this.stripModelWake = !this.conversation;
      }
    }, () => { if (!session.signal.aborted) this.stopWakeModel(); });
  }

  private toRest() {
    if (this.onlineTurn) {
      this.stopRecognition();
      const previous = this.onlineTurn;
      this.onlineTurn = undefined;
      this.set({ lang: previous.lang });
      if (previous.state === 'unsupported' || previous.state === 'needs_download') {
        this.set({ state: previous.state, wakeEnabled: false, message: previous.message, interim: '' });
        return;
      }
    }
    this.stripModelWake = false;
    this.set({ interim: '' });
    if (this.snap.wakeEnabled) {
      this.set({ state: 'sleeping' });
      this.ensureRecognition();
      if (this.snap.state === 'sleeping') this.startWakeModel();
    } else {
      this.set({ state: 'idle' });
      this.stopRecognition();
    }
  }

  private toListening() {
    this.set({ state: 'listening', interim: '' });
    this.ensureRecognition();
  }

  setRate(rate: number) {
    if (!SPEECH_RATES.some(r => r === rate)) return;
    this.set({ rate });
    this.deps.saveRate?.(rate);
  }

  setMuted(muted: boolean) {
    this.autoConfirm = false;
    this.set({ muted });
    if (muted) {
      this.interruptSpeech();
      if (this.snap.state === 'speaking') this.toRest();
    }
  }

  // --- recognition plumbing ---

  private ensureRecognition() {
    this.wantRecognition = true;
    if (this.recognitionRunning) return;
    if (!this.recognition) {
      const rec = this.onlineTurn ? this.deps.createOnlineRecognition?.() : this.deps.createRecognition();
      if (!rec || (!this.onlineTurn && !('processLocally' in rec))) {
        this.wantRecognition = false;
        this.set({ state: 'unsupported', wakeEnabled: false, message: 'Private voice input is unavailable. Type your question.' });
        return;
      }
      rec.lang = this.snap.lang || 'en-US';
      rec.continuous = true;
      rec.interimResults = true;
      if ('processLocally' in rec) rec.processLocally = !this.onlineTurn;
      if (!this.onlineTurn && rec.processLocally !== true) {
        this.wantRecognition = false;
        this.set({ state: 'unsupported', wakeEnabled: false, message: 'Private voice input is unavailable. Type your question.' });
        return;
      }
      // Speech can begin before the recogniser produces an interim transcript.
      rec.onspeechstart = () => { this.autoConfirm = false; };
      rec.onnomatch = () => this.reprompt(false);
      rec.onresult = (e) => { if (this.recognition === rec) this.onResult(e); };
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
    rec.onnomatch = null;
    rec.onspeechstart = null;
    rec.onresult = null;
    rec.onerror = null;
    rec.onend = null;
    this.recognition = null;
    this.recognitionRunning = false;
    this.wakeResultIndex = -1;
    try { rec.abort(); } catch { /* already ended */ }
  }

  private reprompt(silence: boolean) {
    if (this.snap.state !== 'listening' || this.misses >= 2) return;
    this.misses++;
    const prompt = this.misses === 2 ? 'Try “read updates”, or choose Type instead.'
      : silence ? 'I didn’t hear anything. Speak when you’re ready.' : 'I couldn’t make out the words. Please say them again.';
    this.deps.cue('input');
    this.say([prompt], () => this.toListening());
  }

  private onError(e: { error?: string }) {
    const code = e?.error;
    if (code === 'no-speech' || code === 'aborted') {
      if (code === 'no-speech') this.reprompt(true);
      this.autoConfirm = false;
      return;
    }
    if (this.onlineTurn) {
      this.stop(false, false);
      this.set({ message: ONLINE_SPEECH_ERROR });
      this.deps.cue('error');
      return;
    }
    this.stop(true, false);
    const pack = code === 'service-not-allowed' || code === 'language-not-supported';
    this.set({
      state: pack ? 'needs_download' : 'idle',
      micBlocked: !pack,
      message: pack ? 'An English speech pack is needed to listen privately.'
        : 'Microphone unavailable. Check microphone access or type your question.',
    });
    this.deps.cue('error');
  }

  private onResult(event: any) {
    if (!this.wantRecognition) return;
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      const alt = result[0];
      let text: string = alt?.transcript || '';
      const confidence: number = typeof alt?.confidence === 'number' ? alt.confidence : 0;
      if (!text.trim()) continue;
      const state = this.snap.state;

      if (state === 'sleeping') {
        if (parseCommand(text) === 'off') {
          this.stop();
          return;
        }
        if (this.modelScoring) continue;
        const wake = matchWakePhrase(text);
        if (!wake.matched || !this.wakeGate.acceptWake(performance.now())) continue;
        this.wakeResultIndex = i;
        this.startListening('claim', { field: true });
        if (this.conversation) return;
        text = wake.remainder;
        if (!text) continue;
      } else if (this.stripModelWake || i === this.wakeResultIndex) {
        if (this.stripModelWake) {
          this.wakeResultIndex = i;
          this.stripModelWake = false;
        }
        // Same breath as the wake word: drop the wake word from the text.
        const wake = matchWakePhrase(text);
        if (wake.matched) text = wake.remainder;
        if (!text) continue;
      }

      const command = parseCommand(text);
      if (command === 'stop' || command === 'off') {
        this.stop(command === 'off');
        return;
      }
      const echo = this.speakingText !== '' && isLikelyEcho(text, this.speakingText);
      if ((command === 'faster' || command === 'slower') && !echo) {
        if (result.isFinal) {
          const pos = SPEECH_RATES.findIndex(rate => rate === this.snap.rate);
          this.setRate(SPEECH_RATES[Math.max(0, Math.min(SPEECH_RATES.length - 1, pos + (command === 'faster' ? 1 : -1)))]);
        }
        continue;
      }
      if (this.snap.state === 'choosing') {
        if (!result.isFinal || normalize(text) === normalize(this.speakingText)) continue;
        if (/^(?:(?:check|verify) (?:the |this |my |a )?)?claim$/i.test(text.trim())) this.chooseIntent('claim');
        else if (/^(?:answer (?:the |this |my |a )?)?question$/i.test(text.trim())) this.chooseIntent('question');
        else {
          this.interruptSpeech();
          const field = this.oneShot;
          this.startListening(field ? 'claim' : 'auto', { field });
          this.handleUtterance(text.trim(), confidence);
        }
        return;
      }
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
        if ((!command && words < 2) || echo) continue;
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
        continue;
      }
      this.set({ interim: '' });
      this.handleUtterance(text.trim(), confidence);
    }
  }

  // --- conversation logic ---

  private handleUtterance(text: string, confidence: number) {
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
        this.say([`Please say your ${this.snap.intent} again.`], () => this.toListening());
        return;
      }
      this.set({ pendingQuestion: null });
    }

    this.addTurn('user', text);

    switch (command) {
      case 'off':
      case 'stop':
        this.stop(command === 'off');
        return;
      case 'repeat':
        if (this.snap.blocks.length) this.replay();
        else this.say(["I haven't said anything yet. Ask me about the election."], () => this.afterAnswer());
        return;
      case 'sources':
        this.replay(true);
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

    if (text.trim().length < 3) {
      this.say(["Please say a little more, or choose Type instead."], () => this.toListening());
      return;
    }

    if (!this.deps.isOnline()) {
      this.set({ blocks: [], savedNotice: null, transcript: text });
      this.say(
        [
          "You're offline, so I can't check new questions right now.",
          'I can read the election updates saved on this device. Say: read updates.',
        ],
        () => this.afterAnswer()
      );
      return;
    }

    this.misses = 0;
    const draft = resolveIntent(text, this.snap.intent, this.softIntent);
    this.set({ pendingQuestion: draft.text, transcript: draft.text, intent: draft.kind, message: null,
      blocks: [], savedNotice: null });
    this.deps.cue('input');
    if (draft.kind === 'auto') {
      this.say(['Do you want me to check this claim, or answer a question?'], () => {}, { state: 'choosing' });
      return;
    }
    this.readBack(confidence);
  }

  chooseIntent(intent: ResolvedIntent) {
    if (this.snap.state !== 'choosing' || !this.snap.pendingQuestion) return;
    this.set({ intent });
    this.readBack(0);
  }

  private readBack(confidence: number) {
    const kind = this.snap.intent;
    const text = this.snap.pendingQuestion;
    if (this.oneShot) {
      // Search-field turns: one spoken read-back, then wait for an explicit yes.
      this.autoConfirm = false;
      this.say([`You said: ${text}. Should I ${kind === 'question' ? 'answer' : 'check'} it?`], () => {
        this.set({ readingBack: false });
      }, { state: 'confirming', readBack: true });
      return;
    }
    this.autoConfirm = !this.snap.muted && confidence >= this.deps.confidenceThreshold && this.recognitionRunning;
    const prompt = this.autoConfirm
      ? `Say no to change the ${kind}. I heard: ${text}`
      : `Your ${kind}. I heard: ${text}`;
    this.say([prompt], () => {
      this.set({ readingBack: false });
      if (this.autoConfirm) this.confirmQuestion();
      else this.say([`Send this ${kind}, or say it again.`], () => {}, { state: 'confirming' });
    }, { state: 'confirming', readBack: true });
  }

  /** CHECK CLAIM while still listening: treat the words so far as finished, then read them back. */
  finishListening() {
    if (this.snap.state !== 'listening') return;
    const words = this.snap.interim.trim();
    this.set({ interim: '' });
    if (words) this.handleUtterance(words, 0);
  }

  /** Starting an edit immediately holds the draft for explicit confirmation. */
  editQuestion(text: string) {
    if (this.snap.state !== 'confirming') return;
    this.autoConfirm = false;
    this.interruptSpeech();
    this.set({ pendingQuestion: text, transcript: text });
  }

  /** Explicit send. From the choice prompt, CHECK CLAIM means a claim. */
  confirmQuestion() {
    const question = this.snap.pendingQuestion?.trim();
    if (!question || question.length < 3 || question.length > 1000) return;
    if (this.snap.state === 'choosing') this.set({ intent: 'claim' });
    else if (this.snap.state !== 'confirming') return;
    this.autoConfirm = false;
    this.set({ pendingQuestion: null, message: null });
    void this.askQuestion(question);
  }

  private async askQuestion(question: string) {
    const seq = ++this.requestSeq;
    try {
      const response = this.snap.intent === 'claim' ? this.deps.checkClaim(question) : this.deps.ask(question);
      this.say(['Checking.'], () => {}, { state: 'thinking' });
      const answer = await response;
      if (seq !== this.requestSeq) return;
      this.playbackOrigin = { cached: false, syncedAt: new Date().toISOString() };
      this.present(readerBlocks(answer?.display));
    } catch {
      if (seq !== this.requestSeq) return;
      this.deps.cue('error');
      this.say(["I couldn't reach InfoTrust. You can say read updates."], () => this.afterAnswer());
    }
  }

  private async readUpdates(index: number, useLoadedFeed = false) {
    const seq = ++this.requestSeq;
    this.interruptSpeech();
    this.set({ state: 'thinking', blocks: [], savedNotice: null, updates: true });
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
      }
    }
    if (this.updates.length === 0) {
      this.set({ blocks: [], savedNotice: null });
      this.say(['There are no election updates saved yet. Connect to the internet once to save them.'], () => this.afterAnswer());
      return;
    }
    if (index >= this.updates.length) {
      this.say(["That's all the updates for now. Say: read updates, to start again."], () => this.afterAnswer());
      return;
    }
    this.updateIndex = index;
    const item = this.updates[index];
    let display = item.display;
    let cached = this.cachedUpdates || !this.deps.isOnline();
    let syncedAt = this.updatesSyncedAt;
    if (!display && this.deps.loadUpdateDisplay) {
      try {
        const saved = await this.deps.loadUpdateDisplay(item, cached);
        if (seq !== this.requestSeq) return;
        display = saved.display;
        cached = saved.cached;
        syncedAt = saved.syncedAt;
      } catch {
        if (seq !== this.requestSeq) return;
      }
    }
    const notice = cached ? savedAgeNotice(syncedAt, this.deps.isOnline()) : null;
    this.playbackOrigin = { cached, syncedAt };
    this.set({ savedNotice: notice, transcript: 'Read updates' });
    if (notice) this.deps.cue('saved');
    const intro = notice ? [notice] : [];
    this.present(readerBlocks(display), [...intro, `Update ${index + 1} of ${this.updates.length}.`]);
  }

  private present(blocks: ReaderBlock[], intro: string[] = []) {
    this.set({ blocks, intent: 'auto' });
    if (!blocks.length) {
      this.deps.cue('error');
      this.say([...intro, NO_ANSWER], () => this.afterAnswer());
      return;
    }
    const indices = blocks.map((_, i) => i);
    this.say([...intro, ...blocks.map(b => b.text)], () => this.afterAnswer(),
      { indices: [...intro.map(() => -1), ...indices] });
  }

  replay(sourcesOnly = false) {
    if (!this.ready) return;
    this.requestSeq++;
    this.set({ pendingQuestion: null, message: null });
    const blocks = this.snap.blocks;
    const indices = blocks.flatMap((b, i) => !sourcesOnly || b.role === 'source' ? [i] : []);
    const intro = this.playbackOrigin && (this.playbackOrigin.cached || !this.deps.isOnline())
      ? [savedAgeNotice(this.playbackOrigin.syncedAt, this.deps.isOnline())] : [];
    this.set({ savedNotice: intro[0] ?? null });
    if (intro.length) this.deps.cue('saved');
    this.say(indices.length ? [...intro, ...indices.map(i => blocks[i].text)] : ['There is no checked source to read.'],
      () => this.afterAnswer(), { indices: [...intro.map(() => -1), ...indices] });
  }

  /** Resume the opted-in wake listener or keep the active conversation open. */
  private afterAnswer() {
    const rest = this.snap.wakeEnabled || this.oneShot;
    this.oneShot = false;
    this.softIntent = false;
    this.deps.cue(rest ? 'done' : 'listen');
    this.set({ intent: 'auto' });
    if (rest) this.toRest();
    else this.toListening();
  }

  // --- speech output ---

  private say(
    sentences: string[],
    then: () => void,
    opts: { readBack?: boolean; state?: VoiceState; indices?: number[] } = {}
  ) {
    this.interruptSpeech();
    const clean = sentences.filter((s) => s.trim());
    this.addTurn('assistant', clean.join(' '));
    this.speechQueue = [...clean];
    this.blockOrder = opts.indices ?? [];
    this.afterSpeech = then;
    this.set({ state: opts.state ?? 'speaking', interim: '', readingBack: !!opts.readBack && !this.snap.muted });
    this.ensureRecognition(); // keep listening so the user can interrupt
    if (!this.ready) return;
    if (this.snap.muted) {
      this.interruptSpeech();
      if (this.snap.state === 'speaking') then();
      return;
    }
    this.speakNext();
  }

  private speakNext() {
    const next = this.speechQueue.shift();
    if (next === undefined) {
      this.speakingText = '';
      this.set({ activeBlock: null, talking: false });
      const then = this.afterSpeech;
      this.afterSpeech = null;
      then?.();
      return;
    }
    this.speakingText = next;
    if (!this.snap.talking) this.set({ talking: true });
    const index = this.blockOrder.shift() ?? -1;
    const token = ++this.speechToken;
    const lang = this.snap.blocks[index]?.lang || this.snap.lang || 'en-NG';
    this.deps.speak(next, lang, () => {
      if (this.speechToken !== token) return; // interrupted
      if (this.snap.activeBlock !== null) this.set({ activeBlock: null });
      this.speakNext();
    }, () => {
      if (this.speechToken !== token) return;
      this.interruptSpeech();
      if (this.snap.state === 'choosing') {
        this.set({ message: 'Choose Check claim or Answer a question.' });
      } else if (this.snap.state === 'confirming') {
        this.autoConfirm = false;
        this.set({ message: 'Read-back unavailable. Review your words and choose Send, or say it again.' });
      } else {
        this.set({ message: 'Speech unavailable. Read the conversation on screen.' });
        if (this.snap.state !== 'thinking') this.toRest();
      }
    }, this.snap.rate, () => {
      if (this.speechToken === token) this.set({ activeBlock: index >= 0 ? index : null });
    });
  }

  private interruptSpeech() {
    this.speechToken++;
    if (this.snap.readingBack) this.set({ readingBack: false });
    if (this.snap.activeBlock !== null) this.set({ activeBlock: null });
    if (this.snap.talking) this.set({ talking: false });
    this.speechQueue = [];
    this.speakingText = '';
    this.afterSpeech = null;
    this.deps.cancelSpeech();
  }

}
