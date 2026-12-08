import type { AskQaInput, QALanguage } from '../types/api.ts';
import { openConversationAudio } from './conversationAudio.ts';
import { askAudioConsent, conversationConsent } from './conversationConsent.ts';
import { CheckedVoicePlayback, ConfirmedVoiceClaim, type SentencePacket } from './conversationFacts.ts';
import { ConversationSession } from './conversationSession.ts';
import { makeLiveConnector, mintLease, type LiveLink, type ToolCall } from './liveTransport.ts';
import { makeSpeaker } from './readerAudio.ts';
import { isLikelyEcho, type SpeakableAnswer } from './voiceAssistant.ts';
import type { VoiceMetrics } from './voiceMetrics.ts';

const LANGUAGES = new Set<QALanguage>(['en', 'pcm', 'ha', 'yo', 'ig']);
// English and Nigerian Pidgin confirmations. Anything else, or any hesitation, is not a yes.
const AFFIRM = /^(?:yes|yeah|yea|yep|yup|ya|correct|right|that s right|that is right|exactly|sure|ok|okay|go ahead|check it|check am|check|send it|send|na so|na im|e correct|ehen|oya|abeg check)(?: |$)/u;
const NEGATE = /(?:^| )(?:no|not|nope|wait|change|actually|don t|dont|cancel|stop|wrong|but|mba)(?: |$)/u;
const STOP = /^(?:stop|stop it|be quiet|quiet|cancel)$/u;
// Spoken turns that carry these may state a fact the checker did not supply; counted for review.
const FACTUAL = /\d|\b(?:january|february|march|april|may|june|july|august|september|october|november|december|percent|million|thousand|hundred)\b/iu;

const words = (text: string) => text.normalize('NFKC').toLocaleLowerCase('en').replace(/[\p{P}\s]+/gu, ' ').trim();
export function isAffirmative(text: string) {
  const said = words(text);
  return !!said && said.split(' ').length <= 8 && AFFIRM.test(said) && !NEGATE.test(said);
}

type HostEvents = { speaking: (active: boolean) => void; end: () => void; fallback: () => void };
type Ask = (body: AskQaInput, signal: AbortSignal) => Promise<{ display?: SpeakableAnswer['display'] }>;
export type ConversationHostDeps = {
  eligible: boolean;
  metrics: VoiceMetrics;
  storage?: Pick<Storage, 'getItem' | 'setItem'>;
  consentPrompt?: typeof askAudioConsent;
  mint?: typeof mintLease;
  Socket?: Parameters<typeof makeLiveConnector>[1];
  openAudio?: typeof openConversationAudio;
  speaker?: ReturnType<typeof makeSpeaker>;
  ask?: Ask;
  confirmWaitMs?: number;
};

/** Drives one Gemini Live conversation for VoiceAssistant's `conversation` hook. */
export function makeConversationHost(deps: ConversationHostDeps) {
  return (signal: AbortSignal, events: HostEvents) => {
    const { metrics } = deps;
    const speaker = deps.speaker ?? makeSpeaker();
    const audioAbort = new AbortController();
    let audio: Awaited<ReturnType<typeof openConversationAudio>> | undefined;
    let opening: Promise<void> | undefined;
    let link: LiveLink | undefined;
    let free: ReturnType<NonNullable<typeof audio>['stream']> | undefined;
    let speaking = false;
    let userText = '';
    let assistantText = '';
    let modelTurn = '';
    let lastVoiced: number | undefined;
    let echoCheck = false;
    let checking = false; // A confirmed lookup is in flight.
    let answering = false; // A confirmed lookup's answer owns the speaker.
    let readingBack = false;
    let waiting: ToolCall[] = [];

    const setSpeaking = (on: boolean) => {
      if (on === speaking) return;
      speaking = on;
      if (!signal.aborted) events.speaking(on);
    };
    const remember = (text: string) => { assistantText = (assistantText + ' ' + text).slice(-400); };
    const reply = (call: ToolCall | undefined, response: Record<string, unknown>) => {
      if (call) link?.toolResponse([{ id: call.id, name: call.name, response, scheduling: 'SILENT' }]);
    };
    const settleWaiting = (response: Record<string, unknown>) => {
      const calls = waiting;
      waiting = [];
      for (const call of calls) reply(call, response);
    };

    const output = {
      speak(text: string, lang: string, end: () => void, fail: () => void, rate: number, start: () => void) {
        remember(text);
        speaker.speak(text, lang, () => { setSpeaking(false); end(); }, () => { setSpeaking(false); fail(); },
          rate, () => { setSpeaking(true); start(); });
      },
      cancel() { speaker.cancel(); setSpeaking(false); },
      requestSentence(request: { text: string; instruction: string }, s: AbortSignal, receive: (p: SentencePacket) => void) {
        remember(request.text);
        session.requestSentence(request, s, receive);
      },
      play(frames: Int16Array[], start: () => void, end: () => void) {
        if (!audio) { end(); return; }
        audio.play(frames, () => { setSpeaking(true); start(); }, () => { setSpeaking(false); end(); });
      },
      clearPlayback() { free = undefined; audio?.clearPlayback(); setSpeaking(false); },
      route: (index: number, reason: string) => metrics.record('route', { index, reason }),
      firstCheckedSpeech: (ms: number) => metrics.record('first_checked_speech', { ms }),
      finished: () => { answering = false; },
      unavailable: () => {
        // A checked sentence could not be voiced either way. Never skip a caveat: hand over to Talk.
        metrics.record('talk_fallback', { reason: 'device_voice_unavailable' });
        session.stop(true);
      },
    };
    const playback = new CheckedVoicePlayback(output);
    const tool = new ConfirmedVoiceClaim(playback);

    async function runCheck(claim: string, language: QALanguage, call?: ToolCall) {
      if (call) waiting.push(call);
      checking = answering = true;
      let result;
      try {
        result = await tool.ask_infotrust(claim, language, deps.ask);
      } catch {
        checking = false;
        metrics.record('tool', { status: 'error', language });
        settleWaiting({ status: 'unavailable' });
        if (!signal.aborted) playback.begin([]); // “I couldn't find a checked answer for that.”
        return;
      }
      checking = false;
      metrics.record('tool', { status: result.status, language });
      if (result.status !== 'checked') { answering = false; settleWaiting({ status: result.status }); return; }
      // Context for follow-ups only. SILENT: the model must not speak over the verified reading.
      settleWaiting({ status: 'checked', display: result.blocks.map(b => b.text) });
    }

    async function readBack(claim: string, language: QALanguage) {
      readingBack = true;
      metrics.record('tool', { status: 'confirmation_required', language });
      try { await tool.readBack(claim, language, line => playback.say(line, 'en-NG')); }
      finally { readingBack = false; }
    }

    function flushUser() {
      const text = userText.trim();
      userText = '';
      if (!text || signal.aborted) return;
      // Each turn needs its own voiced sample; without one, skip the timing rather than misreport it.
      if (lastVoiced !== undefined) session.userStopped(lastVoiced);
      lastVoiced = undefined;
      if (echoCheck) {
        echoCheck = false;
        if (isLikelyEcho(text, assistantText)) metrics.record('echo_suspected');
      }
      if (STOP.test(words(text))) { session.stop(); return; }
      session.finalUserTranscript(text);
      const draft = tool.awaiting();
      if (!draft) return;
      if (isAffirmative(text)) {
        tool.yes();
        void runCheck(draft.claim, draft.language);
      } else {
        tool.reset(); // A correction or new topic: a later “yes” must not confirm the old claim.
      }
    }

    async function onToolCall(call: ToolCall) {
      if (call.name !== 'ask_infotrust') { reply(call, { status: 'unknown_tool' }); return; }
      const claim = String(call.args.claim ?? '').trim();
      const language = String(call.args.language ?? '') as QALanguage;
      if (!LANGUAGES.has(language) || claim.length < 3) { reply(call, { status: 'invalid_request' }); return; }
      if (checking || answering) { waiting.push(call); return; } // The user's yes already started it.
      const draft = tool.awaiting();
      if (draft && draft.claim === claim && draft.language === language) {
        // The model heard a yes whose transcript has not reached us yet. Give it a moment.
        await new Promise(resolve => setTimeout(resolve, deps.confirmWaitMs ?? 800));
        flushUser();
        if (checking || answering) { waiting.push(call); return; }
      }
      reply(call, { status: 'confirmation_required' });
      await readBack(claim, language);
    }

    const connect = makeLiveConnector({
      audio(pcm) {
        flushUser();
        if (answering || readingBack || !audio) return; // Verified speech owns the speaker.
        free ??= audio.stream(() => setSpeaking(true), () => setSpeaking(false));
        free.push(pcm);
      },
      turnEnd() {
        free?.finish();
        free = undefined;
        if (modelTurn) metrics.record('model_turn', { factual_tokens: FACTUAL.test(modelTurn) });
        modelTurn = '';
      },
      inputText(text) { userText += text; },
      outputText(text) {
        remember(text);
        if (!answering && !readingBack) modelTurn += text;
      },
      toolCall(calls) {
        flushUser();
        for (const call of calls) void onToolCall(call);
      },
      toolCancel(ids) {
        if (waiting.some(call => ids.includes(call.id))) tool.reset();
        waiting = waiting.filter(call => !ids.includes(call.id));
      },
      bargeIn() {
        metrics.record('interrupted', { speaking });
        if (speaking) echoCheck = true;
      },
    }, deps.Socket);

    const ensureAudio = async () => {
      if (audio) return;
      opening ??= (deps.openAudio ?? openConversationAudio)(audioAbort.signal, frame => {
        let peak = 0;
        for (const sample of frame) peak = Math.max(peak, Math.abs(sample));
        if (peak > 1200) lastVoiced = performance.now(); // Local proxy for the end of the user's speech.
        session.capture(frame);
      }, () => session.playbackStarted(), () => {
        metrics.record('talk_fallback', { reason: 'audio_device' });
        session.stop(true);
      }).then(graph => { audio = graph; });
      try { await opening; } catch (error) {
        opening = undefined;
        if (audioAbort.signal.aborted) throw error;
        metrics.record('talk_fallback', { reason: 'microphone' });
        throw Object.assign(new Error('microphone unavailable'), { fallback: true });
      }
    };

    const session = new ConversationSession({
      consent: s => conversationConsent(deps.eligible, deps.storage, deps.consentPrompt ?? askAudioConsent, s),
      async mint(s) {
        await ensureAudio();
        try { return await (deps.mint ?? mintLease)(s); } catch (error) {
          const status = (error as { status?: number; fallback?: boolean });
          if (status.fallback) metrics.record('talk_fallback', { reason: `token_${status.status ?? 'invalid'}` });
          throw error;
        }
      },
      async connect(lease, setup, linkEvents, s) {
        link = await connect(lease, setup, linkEvents, s);
        return link;
      },
      interrupt() {
        free = undefined;
        tool.reset(); // Cancels a pending lookup, the read-back and every queued sentence.
        checking = answering = false;
        settleWaiting({ status: 'cancelled' });
      },
      micActive: () => {},
      rest: () => { if (!signal.aborted) events.end(); },
      fallback: () => {
        if (!signal.aborted) { metrics.record('talk_fallback', { reason: 'session' }); events.fallback(); }
      },
      warn: reason => metrics.record('talk_fallback', { reason }),
      latency: ms => metrics.record('first_audio', { ms }),
    });

    signal.addEventListener('abort', () => {
      session.stop();
      tool.reset();
      audioAbort.abort();
      audio?.close();
      speaker.cancel();
    }, { once: true });
    metrics.record('session_start');
    void session.start();
  };
}
