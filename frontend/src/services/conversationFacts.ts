import { readerBlocks, type ReaderBlock, type SpeakableAnswer } from './voiceAssistant.ts';
import type { makeSpeaker } from './readerAudio.ts';
import { ApiClient } from './api.ts';
import type { AskQaInput, QALanguage } from '../types/api.ts';

type Display = SpeakableAnswer['display'];
type Draft = { claim: string; language: QALanguage };
const unavailable = "I couldn't find a checked answer for that.";
const safeEmpty: ReaderBlock[] = [{ role: 'clarification', text: unavailable, lang: 'en' }];
const languages = new Set(['en', 'pcm', 'yo', 'ig', 'ha']);

/** The host drives confirmation from the user's actions, independently of model tool arguments. */
export class ConfirmedVoiceClaim {
  private draft?: Draft;
  private heard = false;
  private confirmed = false;
  private revision = 0;
  private abort?: AbortController;

  private playback: CheckedVoicePlayback;
  constructor(playback: CheckedVoicePlayback) { this.playback = playback; }

  reset() {
    this.playback.interrupted();
    this.revision++;
    this.abort?.abort();
    this.draft = undefined;
    this.heard = this.confirmed = false;
  }

  /** `speak` may resolve false when the line was not voiced; the claim then cannot be confirmed. */
  async readBack(claim: string, language: QALanguage, speak: (line: string) => Promise<boolean | void>) {
    this.reset();
    const revision = this.revision;
    claim = claim.trim();
    if (claim.length < 3 || claim.length > 1000 || !languages.has(language)) return;
    this.draft = { claim, language };
    const voiced = await speak(readBackLine(claim, language));
    if (this.revision === revision && voiced !== false) this.heard = true;
  }

  yes() { this.confirmed = this.heard; }

  /** The claim awaiting the user's answer, once its read-back has finished. */
  awaiting(): Draft | undefined { return this.heard && !this.confirmed ? this.draft : undefined; }

  async ask_infotrust(claim: string, language: QALanguage,
    ask: (body: AskQaInput, signal: AbortSignal) => Promise<{ display?: Display }> =
      async (body, signal) => (await new ApiClient().askQa(body, { signal })).data) {
    if (!this.confirmed || !this.draft || this.draft.claim !== claim || this.draft.language !== language) {
      return { status: 'confirmation_required' as const, blocks: [] };
    }
    const revision = this.revision;
    this.draft = undefined;
    this.confirmed = this.heard = false;
    this.abort = new AbortController();
    this.playback.checking();
    let result;
    try {
      result = await ask({ text: claim, selected_language: language, entered_by: 'voice',
        transcript_confirmed: true }, this.abort.signal);
    } catch (error) {
      if (revision !== this.revision) return { status: 'cancelled' as const, blocks: [] };
      this.playback.interrupted();
      throw error;
    }
    if (revision !== this.revision) return { status: 'cancelled' as const, blocks: [] };
    const returnedAt = performance.now();
    const blocks = readerBlocks(result?.display);
    const playbackId = this.playback.begin(result?.display, returnedAt);
    return { status: 'checked' as const, blocks, playbackId };
  }
}

export type SentencePacket = { pcm?: Int16Array; transcriptDelta?: string; complete?: boolean };
export type RequestSentence = (
  request: { text: string; instruction: string },
  signal: AbortSignal,
  receive: (packet: SentencePacket) => void,
) => void;
type Fallback = 'different_transcript' | 'no_audio' | 'output_limit' | 'timeout' | 'render_error';
type Output = ReturnType<typeof makeSpeaker> & {
  requestSentence: RequestSentence;
  play: (frames: Int16Array[], onStart: () => void, onEnd: () => void) => void;
  clearPlayback: () => void;
  route?: (index: number, reason: Fallback | 'matched') => void;
  firstCheckedSpeech?: (ms: number) => void;
  unavailable?: () => void;
  /** The last line of a checked answer finished playing. */
  finished?: () => void;
};

// Compare spoken words, not typography: transcripts rarely reproduce quotes, ellipses or
// capitals. Every letter and digit must still match in order, so “5” versus “50” or a
// changed name falls back.
function canonical(text: string) {
  return text.normalize('NFKC').toLocaleLowerCase('en').replace(/[\p{P}\s]+/gu, ' ').trim();
}

const readBackLines: Partial<Record<QALanguage, (claim: string) => string>> = {
  pcm: claim => `You dey ask whether “${claim}”, abi?`,
};
export function readBackLine(claim: string, language: QALanguage) {
  return (readBackLines[language] ?? (c => `You're asking whether “${c}”, right?`))(claim);
}

const sentenceSplitter = typeof Intl.Segmenter === 'function'
  ? new Intl.Segmenter(undefined, { granularity: 'sentence' }) : undefined;

function sentences(text: string) {
  return sentenceSplitter
    ? Array.from(sentenceSplitter.segment(text), part => part.segment.trim()).filter(Boolean)
    : [text.trim()];
}

// Only the URL itself is elided. Keep publisher, dates and qualifications in the same sentence.
function forSpeech(text: string) {
  return text.replace(/(?:https?:\/\/|www\.)[^\s<>"“”]+/giu, url => 'link' + (url.match(/[.!?,;:)]+$/u)?.[0] ?? ''));
}

export class CheckedVoicePlayback {
  private output: Output;
  private epoch = 0;
  private request?: AbortController;
  private playPrepared?: () => void;

  constructor(output: Output) { this.output = output; }

  private interruptWaiters = new Set<() => void>();

  interrupted() {
    this.epoch++;
    const waiters = [...this.interruptWaiters];
    this.interruptWaiters.clear();
    waiters.forEach(fn => fn());
    this.playPrepared = undefined;
    this.request?.abort();
    this.output.clearPlayback();
    this.output.cancel();
  }

  checking() {
    this.interrupted();
    this.render('Okay, let me check that…', signalResult => {
      if (Array.isArray(signalResult)) this.output.play(signalResult, () => {}, () => {});
    });
  }

  // The transport must scope both audio and transcription to this single response.
  // Hold PCM until the final transcript matches, even when a partial match is exact.
  private render(text: string, ready: (result: Int16Array[] | Fallback) => void) {
    const request = new AbortController();
    this.request = request;
    const expected = canonical(text);
    let transcript = '';
    let samples = 0;
    const frames: Int16Array[] = [];
    const finish = (result: Int16Array[] | Fallback) => {
      if (request.signal.aborted) return;
      request.abort();
      ready(result);
    };
    const timer = setTimeout(() => finish('timeout'), 12000);
    request.signal.addEventListener('abort', () => clearTimeout(timer), { once: true });
    try {
      this.output.requestSentence({ text, instruction: 'Read this one sentence verbatim, without an introduction or additional words.' },
        request.signal, ({ pcm, transcriptDelta = '', complete }) => {
          if (request.signal.aborted) return;
          samples += pcm?.length ?? 0;
          if (samples > 24000 * 30 || transcript.length + transcriptDelta.length > 16000) {
            finish('output_limit');
            return;
          }
          if (pcm?.length) frames.push(pcm.slice());
          transcript += transcriptDelta;
          const actual = canonical(transcript);
          if (complete) {
            if (actual !== expected) finish('different_transcript');
            else if (!samples) finish('no_audio');
            else finish(frames);
          } else if (/\s$/u.test(transcriptDelta) && !expected.startsWith(actual)) {
            finish('different_transcript');
          }
        });
    } catch { finish('render_error'); }
  }

  /**
   * One verified line outside an answer (the read-back). Resolves true once it has played,
   * false if it was interrupted or could not be voiced either way.
   */
  say(text: string, lang = 'en-NG') {
    this.interrupted();
    const epoch = this.epoch;
    return new Promise<boolean>(resolve => {
      let done = false;
      const finish = (voiced = true) => { if (!done) { done = true; resolve(voiced && this.epoch === epoch); } };
      const onInterrupt = () => { if (this.epoch !== epoch) finish(false); };
      this.interruptWaiters.add(onInterrupt);
      this.render(text, result => {
        if (this.epoch !== epoch) return finish(false);
        const reason = Array.isArray(result) ? 'matched' : result;
        if (this.output.route) this.output.route(-1, reason);
        else console.info('voice.sentence_route', { index: -1, reason });
        if (Array.isArray(result)) this.output.play(result, () => {}, () => finish());
        else this.output.speak(text, lang, () => finish(), () => {
          finish(false);
          if (this.output.unavailable) this.output.unavailable();
        }, 1, () => {});
      });
    });
  }

  begin(display: Display, returnedAt = performance.now()) {
    this.interrupted();
    const epoch = this.epoch;
    const blocks = readerBlocks(display);
    const hasStatement = blocks.some(b => b.role === 'statement');
    const lines = (blocks.length ? blocks : safeEmpty)
      .filter(b => !(hasStatement && b.role === 'headline' && b.text === 'Here is what our sources say.'))
      .flatMap(b => sentences(forSpeech(b.text)).map(text => ({ text, lang: b.lang || 'en-NG' })));
    let nextToRequest = 0;
    let playing = false;
    let timed = false;
    const prepare = (index: number) => {
      if (this.epoch !== epoch || index !== nextToRequest || index >= lines.length) return;
      nextToRequest++;
      this.render(lines[index].text, result => {
        if (this.epoch !== epoch) return;
        if (playing) this.playPrepared = () => play(index, result);
        else play(index, result);
      });
    };
    const play = (index: number, result: Int16Array[] | Fallback) => {
      if (this.epoch !== epoch) return;
      playing = true;
      let ended = false;
      const end = () => {
        if (ended || this.epoch !== epoch) return;
        ended = true;
        playing = false;
        const prepared = this.playPrepared;
        this.playPrepared = undefined;
        if (prepared) prepared();
        else if (index + 1 >= lines.length) this.output.finished?.();
        else prepare(index + 1); // Also handles audio backends that omit the start event.
      };
      const fail = () => {
        if (ended || this.epoch !== epoch) return;
        ended = true;
        this.interrupted();
        if (this.output.unavailable) this.output.unavailable();
        else console.warn('voice.checked_speech_unavailable');
      };
      const start = () => {
        if (ended || this.epoch !== epoch) return;
        if (index === 0 && !timed && blocks.length) {
          timed = true;
          const ms = Math.round(performance.now() - returnedAt);
          if (this.output.firstCheckedSpeech) this.output.firstCheckedSpeech(ms);
          else console.info('voice.first_checked_speech_start_ms', ms);
        }
        prepare(index + 1);
      };
      // Log a route only when its sentence takes the speaker. A prepared sentence
      // cancelled by barge-in has used neither conversation nor fallback playback.
      const reason = Array.isArray(result) ? 'matched' : result;
      if (this.output.route) this.output.route(index, reason);
      else console.info('voice.sentence_route', { index, reason });
      if (Array.isArray(result)) {
        this.output.play(result, start, end);
      } else {
        const { text, lang } = lines[index];
        this.output.clearPlayback();
        this.output.speak(text, lang, end, fail, 1, start);
      }
    };
    prepare(0);
    return epoch;
  }
}
