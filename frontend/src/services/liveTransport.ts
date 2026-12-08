import { resolveDefaultApiBaseUrl } from './api.ts';
import type { SentencePacket } from './conversationFacts.ts';
import type { ConversationSetup, Lease, Link, LinkEvents } from './conversationSession.ts';

/** Gemini Live over a browser WebSocket, authenticated only by a single-use ephemeral token. */
export const LIVE_URL = 'wss://generativelanguage.googleapis.com/ws/'
  + 'google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained';

type Fail = Error & { fallback?: boolean; status?: number; code?: string };
function failure(message: string, extra: Partial<Fail>): Fail {
  return Object.assign(new Error(message), extra);
}

/**
 * Ask our backend for a token. Any refusal (rate limit, missing key, Google quota or outage)
 * is final for this session and hands over to Talk. A network error may be retried.
 */
export async function mintLease(signal: AbortSignal, fetchImpl: typeof fetch = fetch,
  base = resolveDefaultApiBaseUrl(), now = Date.now): Promise<Lease> {
  let res: Response;
  try {
    res = await fetchImpl(`${base}/api/v1/voice/token`, {
      method: 'POST', signal, credentials: 'omit', headers: { Accept: 'application/json' },
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw failure('voice token unreachable', {});
  }
  const receivedAt = now();
  if (!res.ok) throw failure('voice token refused', { fallback: true, status: res.status });
  let data: { token?: unknown; model?: unknown; new_session_expires_in?: unknown } | undefined;
  try { data = (await res.json())?.data; } catch { /* handled below */ }
  const window = Number(data?.new_session_expires_in);
  if (typeof data?.token !== 'string' || !data.token.startsWith('auth_tokens/') || !(window > 0)) {
    throw failure('voice token malformed', { fallback: true });
  }
  return {
    value: data.token,
    model: typeof data.model === 'string' ? data.model : undefined,
    newSessionExpiresAt: receivedAt + window * 1000,
  };
}

/** Field names follow the BidiGenerateContentSetup wire format (google-genai 3.7 converter). */
export function wireSetup({ model, config: c }: ConversationSetup) {
  return {
    model: model.startsWith('models/') ? model : `models/${model}`,
    generationConfig: { responseModalities: c.responseModalities, speechConfig: c.speechConfig },
    systemInstruction: { parts: [{ text: c.systemInstruction }] },
    tools: c.tools,
    realtimeInputConfig: c.realtimeInputConfig,
    inputAudioTranscription: c.inputAudioTranscription,
    outputAudioTranscription: c.outputAudioTranscription,
    sessionResumption: c.sessionResumption,
    contextWindowCompression: c.contextWindowCompression,
  };
}

export function pcmToBase64(pcm: Int16Array) {
  const bytes = new Uint8Array(pcm.length * 2);
  const view = new DataView(bytes.buffer);
  pcm.forEach((sample, i) => view.setInt16(i * 2, sample, true));
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

export function base64ToPcm(data: string) {
  const binary = atob(data);
  const view = new DataView(new ArrayBuffer(binary.length - (binary.length % 2)));
  for (let i = 0; i < view.byteLength; i++) view.setUint8(i, binary.charCodeAt(i));
  const pcm = new Int16Array(view.byteLength / 2);
  for (let i = 0; i < pcm.length; i++) pcm[i] = view.getInt16(i * 2, true);
  return pcm;
}

export type ToolCall = { id: string; name: string; args: Record<string, unknown> };
export type ToolReply = {
  id: string; name: string; response: Record<string, unknown>;
  scheduling?: 'SILENT' | 'WHEN_IDLE' | 'INTERRUPT';
};

/** What the host hears outside verified sentence requests. */
export type LiveHandlers = {
  /** Audio of the model's own conversational turn. */
  audio: (pcm: Int16Array) => void;
  /** The model's own turn ended normally or was cut off by the user. */
  turnEnd: (interrupted: boolean) => void;
  inputText: (text: string) => void;
  outputText: (text: string) => void;
  toolCall: (calls: ToolCall[]) => void;
  toolCancel: (ids: string[]) => void;
  /** Server-side voice activity cut the model off (before the session's interrupt runs). */
  bargeIn?: () => void;
};

export type LiveLink = Link & { toolResponse: (replies: ToolReply[]) => void };

type Pending = { text: string; signal: AbortSignal; receive: (packet: SentencePacket) => void };
type ServerContent = {
  modelTurn?: { parts?: Array<{ inlineData?: { data?: string; mimeType?: string } }> };
  inputTranscription?: { text?: string };
  outputTranscription?: { text?: string };
  interrupted?: boolean;
  turnComplete?: boolean;
};

const QUOTA = /RESOURCE_EXHAUSTED|quota|rate limit|exceeded/iu;
// If the model goes quiet mid-turn without completing it, release the sentence queue.
const QUIET_MS = 3000;
const DRAIN_MS = 15000;

type SocketLike = Pick<WebSocket, 'send' | 'close' | 'readyState'> & {
  binaryType: string;
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onclose: ((ev: { code: number; reason: string }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
};

export function makeLiveConnector(handlers: LiveHandlers,
  Socket: new (url: string) => SocketLike = WebSocket as unknown as new (url: string) => SocketLike) {
  return (lease: Lease, setup: ConversationSetup, events: LinkEvents, signal: AbortSignal) =>
    new Promise<LiveLink>((resolve, reject) => {
      signal.throwIfAborted();
      const ws = new Socket(`${LIVE_URL}?access_token=${encodeURIComponent(lease.value)}`);
      ws.binaryType = 'arraybuffer';
      let ready = false;
      let closed = false;
      let goingAway = false;
      const queue: Pending[] = [];
      let active: Pending | undefined;
      let modelBusy = false;
      let quiet: ReturnType<typeof setTimeout> | undefined;
      let drain: ReturnType<typeof setTimeout> | undefined;
      const decoder = new TextDecoder();

      const send = (message: unknown) => {
        if (!closed && ws.readyState === 1) ws.send(JSON.stringify(message));
      };
      const shutdown = (why: Fail = failure('live session aborted', {})) => {
        if (closed) return;
        closed = true;
        if (!ready) reject(why);
        clearTimeout(quiet);
        clearTimeout(drain);
        signal.removeEventListener('abort', abort);
        queue.length = 0;
        active = undefined;
        try { ws.close(1000); } catch { /* already closed */ }
      };
      const abort = () => shutdown();
      signal.addEventListener('abort', abort, { once: true });

      const idle = () => !active && !modelBusy;
      const maybeReconnect = () => {
        // goAway: reconnect between turns so no answer is cut in half.
        if (goingAway && idle() && !queue.length && !closed) { shutdown(); events.dropped(false); }
      };
      const pump = () => {
        while (!closed && idle() && queue.length) {
          const next = queue.shift()!;
          if (next.signal.aborted) continue;
          active = next;
          clearTimeout(drain);
          drain = setTimeout(() => { if (active === next) { active = undefined; pump(); } }, DRAIN_MS);
          send({ clientContent: { turns: [{ role: 'user', parts: [{ text: next.text }] }], turnComplete: true } });
        }
        maybeReconnect();
      };
      const busy = () => {
        modelBusy = true;
        clearTimeout(quiet);
        quiet = setTimeout(() => { modelBusy = false; pump(); }, QUIET_MS);
      };
      const endModelTurn = (interrupted: boolean) => {
        clearTimeout(quiet);
        if (modelBusy) { modelBusy = false; handlers.turnEnd(interrupted); }
      };

      const content = (sc: ServerContent) => {
        if (sc.inputTranscription?.text) {
          handlers.inputText(sc.inputTranscription.text);
          events.activity();
        }
        if (sc.interrupted) {
          // The user spoke over the model. Our own requests never overlap a turn, so this is barge-in.
          active = undefined;
          clearTimeout(drain);
          endModelTurn(true);
          handlers.bargeIn?.();
          events.interrupted();
        }
        for (const part of sc.modelTurn?.parts ?? []) {
          const data = part.inlineData?.data;
          if (!data || !/^audio\/pcm/u.test(part.inlineData?.mimeType ?? 'audio/pcm')) continue;
          const pcm = base64ToPcm(data);
          events.activity();
          if (active) { if (!active.signal.aborted) active.receive({ pcm }); }
          else { busy(); handlers.audio(pcm); }
        }
        const said = sc.outputTranscription?.text;
        if (said) {
          if (active) { if (!active.signal.aborted) active.receive({ transcriptDelta: said }); }
          else handlers.outputText(said);
        }
        if (sc.turnComplete) {
          if (active) {
            const done = active;
            active = undefined;
            clearTimeout(drain);
            if (!done.signal.aborted) done.receive({ complete: true });
          } else endModelTurn(false);
          pump();
        }
      };

      const link: LiveLink = {
        send(pcm) {
          if (!ready || closed) throw new Error('Live session closed');
          send({ realtimeInput: { audio: { data: pcmToBase64(pcm), mimeType: 'audio/pcm;rate=16000' } } });
        },
        close: () => shutdown(),
        requestSentence(request, sentenceSignal, receive) {
          if (closed) throw new Error('Live session closed');
          // The model receives the instruction and the checked text; only the text is compared.
          const pending = { text: `${request.instruction}\n\n${request.text}`, signal: sentenceSignal, receive };
          queue.push(pending);
          sentenceSignal.addEventListener('abort', () => {
            const at = queue.indexOf(pending);
            if (at >= 0) queue.splice(at, 1);
            // An active request stays active until its turn completes, so the next one cannot overlap it.
          }, { once: true });
          pump();
        },
        toolResponse(replies) { send({ toolResponse: { functionResponses: replies } }); },
      };

      ws.onopen = () => { send({ setup: wireSetup(setup) }); };
      ws.onmessage = ({ data }) => {
        if (closed) return;
        let message: Record<string, any>;
        try {
          message = JSON.parse(typeof data === 'string' ? data : decoder.decode(data as ArrayBuffer));
        } catch { return; }
        if (message.setupComplete && !ready) { ready = true; resolve(link); }
        if (message.serverContent) content(message.serverContent);
        if (message.toolCall?.functionCalls) {
          busy();
          handlers.toolCall(message.toolCall.functionCalls.map((c: ToolCall) =>
            ({ id: String(c.id ?? ''), name: String(c.name ?? ''), args: c.args ?? {} })));
        }
        if (message.toolCallCancellation?.ids) handlers.toolCancel(message.toolCallCancellation.ids.map(String));
        const update = message.sessionResumptionUpdate;
        if (update?.resumable && update.newHandle) events.resumeHandle(update.newHandle);
        if (message.goAway) { goingAway = true; maybeReconnect(); }
      };
      ws.onerror = () => { /* onclose follows with the reason. */ };
      ws.onclose = ({ code, reason }) => {
        const wasOpen = !closed;
        const quota = QUOTA.test(reason ?? '');
        shutdown(failure('live setup failed', quota ? { status: 429, code: 'RESOURCE_EXHAUSTED' } : { status: code }));
        if (ready && wasOpen) events.dropped(quota);
      };
    });
}
