import type { RequestSentence } from './conversationFacts.ts';

/** Transport-independent session lifecycle. No provider credentials are stored here. */
export function silenceDuration(raw?: string) {
  const ms = Number(raw);
  return Number.isInteger(ms) && ms >= 500 && ms <= 900 ? ms : 700;
}

function conversationSetup(resume?: string) {
  return {
    model: 'gemini-3.8-live',
    config: {
      responseModalities: ['AUDIO'],
      inputAudioTranscription: {}, outputAudioTranscription: {},
      speechConfig: { voiceConfig: { prebuiltVoiceConfig: { voiceName: 'Sulafat' } } },
      sessionResumption: resume ? { handle: resume } : {},
      contextWindowCompression: { slidingWindow: {} },
      realtimeInputConfig: { automaticActivityDetection: {
        disabled: false, startOfSpeechSensitivity: 'START_SENSITIVITY_HIGH',
        silenceDurationMs: silenceDuration(import.meta.env?.VITE_VOICE_SILENCE_MS),
      } },
      // On 3.8 Live proactive audio is always enabled and affective dialog was removed.
      systemInstruction: [
        'You are InfoTrust, a warm, calm Nigerian friend who checks facts. Match the user’s energy. Speak in short sentences.',
        'Mirror the language and register of the person speaking, including when they switch. Never read lists or URLs.',
        'Small talk is welcome. Never express an opinion on a candidate or party, in any language.',
        'For a factual question, read back the claim in one short line and wait for an explicit yes.',
        'If corrected, read the corrected claim back and wait again. Then use ask_infotrust.',
        'When asked to read one checked sentence, read that exact text in the same voice. Do not add a second opener or repeat the answer. Let the person interrupt or change their mind.',
        'Every name, date, number, verdict and source in your answer must come from the returned display blocks.',
        'Preserve qualifications, uncertainty and sources. If there is no checked answer, say so plainly.',
      ].join(' '),
      tools: [{ functionDeclarations: [{ name: 'ask_infotrust', behavior: 'NON_BLOCKING',
        description: 'Check the confirmed claim against InfoTrust records and return the validated display blocks.',
        parameters: { type: 'OBJECT', properties: { claim: { type: 'STRING' },
          language: { type: 'STRING', enum: ['en', 'pcm', 'ha', 'yo', 'ig'] } }, required: ['claim', 'language'] },
      }] }],
    },
  };
}

type Lease = { value: string; newSessionExpiresAt: number };
type Link = { send: (pcm: Int16Array) => void; close: () => void; requestSentence: RequestSentence };
type LinkEvents = {
  interrupted: () => void;
  activity: () => void;
  resumeHandle: (handle?: string) => void;
  dropped: (quota: boolean) => void;
};
type SessionDeps = {
  consent: (signal: AbortSignal) => Promise<boolean>;
  mint: (signal: AbortSignal) => Promise<Lease>;
  connect: (lease: Lease, setup: ReturnType<typeof conversationSetup>, events: LinkEvents, signal: AbortSignal) => Promise<Link>;
  interrupt: () => void;
  micActive: (active: boolean) => void;
  rest: () => void;
  fallback: () => void;
  warn?: (reason: 'quota') => void;
  now?: () => number;
  latency?: (ms: number) => void;
};

export class ConversationSession {
  private deps: SessionDeps;
  private active?: AbortController;
  private link?: Link;
  private handle?: string;
  private attempt = 0;
  private retries = 0;
  private idle?: ReturnType<typeof setTimeout>;
  private retry?: ReturnType<typeof setTimeout>;
  private transmitting = false;
  private speechEndedAt?: number;

  constructor(deps: SessionDeps) { this.deps = deps; }

  async start() {
    if (this.active) return;
    this.active = new AbortController();
    this.retries = 0;
    const signal = this.active.signal;
    let allowed = false;
    try { allowed = await this.deps.consent(signal); } catch { /* Treat dismissal as a decline. */ }
    if (signal.aborted) return;
    if (!allowed) { this.stop(true); return; }
    this.activity();
    return this.open(signal);
  }

  activity() {
    if (!this.active) return;
    clearTimeout(this.idle);
    this.idle = setTimeout(() => this.stop(), 20_000);
  }

  // Use the last locally voiced sample and the first worklet render on the same monotonic clock.
  userStopped(at: number) { if (this.active) this.speechEndedAt = at; }

  playbackStarted(at = performance.now()) {
    if (this.speechEndedAt !== undefined && at >= this.speechEndedAt) {
      const ms = Math.round(at - this.speechEndedAt);
      if (this.deps.latency) this.deps.latency(ms);
      else console.info('voice.first_audio_ms', ms);
    }
    this.speechEndedAt = undefined;
  }

  finalUserTranscript(text: string) {
    if (/^(?:bye(?: bye)?|goodbye|thank you|thanks)[.!?,\s]*$/iu.test(text.trim())) this.stop();
    else this.activity();
  }

  requestSentence: RequestSentence = (request, signal, receive) => {
    signal.throwIfAborted();
    const link = this.link;
    if (!link) throw new Error('No active conversation');
    link.requestSentence(request, signal, packet => {
      if (this.link === link && !signal.aborted) receive(packet);
    });
  };

  capture(frame: Int16Array) {
    if (!this.link || !frame.length) return;
    if (!this.transmitting) {
      this.transmitting = true;
      this.deps.micActive(true);
    }
    try { this.link.send(frame); }
    catch { this.dropped(false); }
  }

  private disconnect() {
    ++this.attempt;
    this.speechEndedAt = undefined;
    const link = this.link;
    this.link = undefined;
    link?.close();
    if (this.transmitting) this.deps.micActive(false);
    this.transmitting = false;
    this.deps.interrupt();
  }

  stop(fallback = false) {
    if (!this.active) return;
    this.active.abort();
    this.active = undefined;
    clearTimeout(this.retry);
    clearTimeout(this.idle);
    this.handle = undefined;
    this.disconnect();
    if (fallback) this.deps.fallback();
    else this.deps.rest();
  }

  private dropped(quota: boolean) {
    if (!this.active) return;
    if (quota) {
      if (this.deps.warn) this.deps.warn('quota');
      else console.warn('voice.quota_exhausted');
      this.stop(true);
      return;
    }
    if (this.retries >= 3) { this.stop(true); return; }
    this.disconnect();
    const signal = this.active.signal;
    this.retry = setTimeout(() => { void this.open(signal); }, 250 * 2 ** this.retries++);
  }

  private async open(signal: AbortSignal) {
    if (signal.aborted) return;
    const attempt = ++this.attempt;
    const current = () => !signal.aborted && attempt === this.attempt;
    const now = this.deps.now ?? Date.now;
    try {
      // A one-use connection lease must be fresh even when conversation context is resumed.
      let lease = await this.deps.mint(signal);
      if (!current()) return;
      if (lease.newSessionExpiresAt <= now() + 5000) lease = await this.deps.mint(signal);
      if (!current()) return;
      if (lease.newSessionExpiresAt <= now() + 5000) throw new Error('Expired lease');
      const link = await this.deps.connect(lease, conversationSetup(this.handle), {
        interrupted: () => { if (current()) { this.speechEndedAt = undefined; this.deps.interrupt(); } },
        activity: () => {
          if (current()) { this.retries = 0; this.activity(); }
        },
        resumeHandle: handle => { if (current()) this.handle = handle; },
        dropped: quota => { if (current()) this.dropped(quota); },
      }, signal);
      if (!current()) { link.close(); return; }
      this.link = link;
    } catch (error) {
      if (!current()) return;
      const status = (error as { status?: number; code?: string } | null);
      this.dropped(status?.status === 429 || status?.code === 'RESOURCE_EXHAUSTED');
    }
  }
}
