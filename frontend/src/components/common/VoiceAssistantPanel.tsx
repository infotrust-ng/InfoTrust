import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { Mic, MicOff, X, RefreshCw, Send, Trash2 } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import { defaultApiClient } from '../../services/api';
import {
  Cue,
  MIC_BLOCKED_MESSAGE,
  MIC_FAILED_MESSAGE,
  VOICE_LANGUAGES,
  voiceLanguageLabel,
  VOICE_UNAVAILABLE_MESSAGE,
  VoiceAssistant,
  VoiceLanguage,
  VoiceState,
} from '../../services/voiceAssistant';
import { createMicRecorder, playAudio } from '../../services/voiceRecorder';
import { primeAudioContext } from '../../services/audioContext';
import { VoiceWave, type WavePhase } from './VoiceWave';

/** Short tones so blind users know when recording starts and stops. */
function makeCuePlayer() {
  const tone = (ctx: AudioContext, freq: number, at: number, dur = 0.09) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, ctx.currentTime + at);
    gain.gain.exponentialRampToValueAtTime(0.15, ctx.currentTime + at + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + at + dur);
    osc.connect(gain).connect(ctx.destination);
    osc.start(ctx.currentTime + at);
    osc.stop(ctx.currentTime + at + dur + 0.02);
  };
  return (cue: Cue) => {
    try {
      // The shared context is unlocked by the gesture that started the turn.
      const ctx = primeAudioContext();
      if (!ctx) return;
      if (cue === 'listen') tone(ctx, 880, 0);
      else if (cue === 'done') {
        tone(ctx, 740, 0);
        tone(ctx, 494, 0.1);
      } else tone(ctx, 220, 0, 0.2);
    } catch {
      /* audio not available */
    }
  };
}

const STATUS: Record<VoiceState, string> = {
  checking: 'Checking the online voice service...',
  unavailable: VOICE_UNAVAILABLE_MESSAGE,
  idle: 'Press Talk or Alt+V, ask your question, then press Stop.',
  requesting: 'Waiting for microphone permission...',
  recording: 'Recording... press Stop when you finish.',
  transcribing: 'Transcribing online...',
  confirming: 'Check the transcript, edit it if needed, then press Ask.',
  thinking: 'Checking official records...',
  speaking: 'Speaking the answer. Press Stop to end.',
};

function wavePhase(state: VoiceState, message: string | null): WavePhase {
  switch (state) {
    case 'requesting':
    case 'recording':
    case 'transcribing':
    case 'speaking':
      return state;
    case 'thinking':
      return 'processing';
    case 'unavailable':
      return 'error';
    default:
      return message === MIC_BLOCKED_MESSAGE || message === MIC_FAILED_MESSAGE ? 'error' : 'idle';
  }
}

const ANNOUNCE: Partial<Record<VoiceState, string>> = {
  recording: 'Recording.',
  confirming: 'Transcript ready. Check it, then press Ask.',
  unavailable: VOICE_UNAVAILABLE_MESSAGE,
};

/**
 * Floating voice assistant (online only): record a question, confirm the
 * transcript, hear InfoTrust's validated answer. No offline or browser speech
 * fallback. Shortcut: Alt+V to talk/stop, Escape to stop.
 */
export const VoiceAssistantPanel: React.FC = () => {
  const { askQaAction, isOnline } = useApi();
  const [open, setOpen] = useState(false);
  const [announcement, setAnnouncement] = useState('');
  const [draft, setDraft] = useState('');

  const live = useRef({ askQaAction, isOnline });
  useEffect(() => {
    live.current = { askQaAction, isOnline };
  });

  const engine = useMemo(
    () =>
      new VoiceAssistant({
        checkStatus: async () => (await defaultApiClient.getVoiceStatus()).data,
        createRecorder: createMicRecorder,
        transcribe: async (rec, language) =>
          (await defaultApiClient.transcribeVoice(rec.audio, rec.mimeType, rec.durationMs, language)).data,
        ask: (text, language) =>
          live.current.askQaAction({
            text,
            selected_language: language,
            entered_by: 'voice',
            // Sent only after the user saw and confirmed (or edited) the transcript.
            transcript_confirmed: true,
          }),
        synthesize: (binding) => defaultApiClient.speakAnswer(binding),
        play: playAudio,
        isOnline: () => live.current.isOnline && navigator.onLine,
        cue: makeCuePlayer(),
      }),
    []
  );

  const snap = useSyncExternalStore(engine.subscribe, engine.getSnapshot);
  const levelSource = useCallback(() => engine.levelSource(), [engine]);

  useEffect(() => {
    void engine.init();
    return () => engine.dispose();
  }, [engine]);

  // Going offline makes voice unavailable at once; coming back re-checks.
  useEffect(() => {
    if (!isOnline && engine.getSnapshot().state !== 'unavailable') void engine.init();
    if (isOnline && engine.getSnapshot().state === 'unavailable') void engine.retry();
  }, [engine, isOnline]);

  useEffect(() => {
    if (snap.state === 'confirming') setDraft(snap.draft);
    const text = ANNOUNCE[snap.state];
    if (text) setAnnouncement(text);
  }, [snap.state, snap.draft]);

  const busy = ['requesting', 'recording', 'transcribing', 'thinking', 'speaking'].includes(snap.state);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey && (e.key === 'v' || e.key === 'V')) {
        e.preventDefault();
        setOpen(true);
        const state = engine.getSnapshot().state;
        if (state === 'recording') void engine.stopRecording();
        else if (state === 'requesting' || state === 'speaking' || state === 'thinking' || state === 'transcribing') engine.stop();
        else if (state === 'idle') void engine.startRecording();
      } else if (e.key === 'Escape' && open) {
        engine.stop();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [engine, open]);

  const onTalk = () => {
    if (snap.state === 'recording') void engine.stopRecording();
    else if (busy) engine.stop();
    else void engine.startRecording();
  };

  return (
    <>
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {announcement}
      </div>

      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="fixed right-4 bottom-24 sm:bottom-6 z-50 w-14 h-14 rounded-full bg-emerald-800 text-white shadow-lg flex items-center justify-center hover:bg-emerald-900 focus-visible:outline focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-emerald-400"
          aria-label="Open voice assistant (Alt+V)"
        >
          <Mic className="w-6 h-6" aria-hidden="true" />
        </button>
      )}

      {open && (
        <section
          aria-label="Voice assistant"
          className="fixed right-4 bottom-24 sm:bottom-6 z-50 w-[min(24rem,calc(100vw-2rem))] max-h-[70vh] flex flex-col rounded-2xl bg-white border border-neutral-200 shadow-2xl text-neutral-900"
        >
          <header className="flex items-center justify-between px-4 py-3 border-b border-neutral-200">
            <h2 className="text-sm font-semibold">Voice assistant (online)</h2>
            <button
              type="button"
              onClick={() => {
                // Closing never leaves the microphone or playback running out of sight.
                engine.stop();
                setOpen(false);
              }}
              className="p-1 rounded hover:bg-neutral-100"
              aria-label="Close voice assistant panel"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </header>

          <ol className="flex-1 overflow-y-auto px-4 py-3 space-y-2 text-sm" aria-label="Conversation">
            {snap.turns.length === 0 && (
              <li className="text-neutral-500">
                Ask things like "When is the next governorship election in Anambra?"
              </li>
            )}
            {snap.turns.map((t) => (
              <li key={t.id} className={t.role === 'user' ? 'text-right' : ''}>
                <span className="sr-only">{t.role === 'user' ? 'You asked: ' : 'infoTrust answered: '}</span>
                <span
                  className={`inline-block rounded-xl px-3 py-2 ${
                    t.role === 'user' ? 'bg-emerald-50 text-emerald-950' : 'bg-neutral-100 text-neutral-900'
                  }`}
                >
                  {t.text}
                </span>
              </li>
            ))}
          </ol>

          <div className="px-4 py-3 border-t border-neutral-200 space-y-3">
            {snap.state === 'unavailable' ? (
              <div role="alert" className="rounded-xl border border-amber-300 bg-amber-50 text-amber-950 px-3 py-2 text-xs">
                <strong className="font-semibold">{VOICE_UNAVAILABLE_MESSAGE}</strong> You can still type your question in the
                search box.
              </div>
            ) : (
              <p className="text-xs text-neutral-600">{snap.message || STATUS[snap.state]}</p>
            )}

            {/* Always mounted at a fixed height so state changes never shift the layout. */}
            <VoiceWave phase={wavePhase(snap.state, snap.message)} getLevel={levelSource} />

            {snap.state === 'unavailable' && (
              <button
                type="button"
                onClick={() => void engine.retry()}
                className="w-full flex items-center justify-center gap-2 rounded-xl border border-neutral-300 py-2.5 text-sm font-semibold hover:bg-neutral-50"
              >
                <RefreshCw className="w-4 h-4" aria-hidden="true" /> Try again
              </button>
            )}

            {snap.state === 'confirming' && (
              <form
                className="space-y-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  void engine.confirm(draft);
                }}
              >
                <label htmlFor="voice-transcript" className="block text-xs font-semibold text-neutral-700">
                  We heard:
                </label>
                <textarea
                  id="voice-transcript"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  rows={2}
                  maxLength={1000}
                  className="w-full rounded-lg border border-neutral-300 px-2 py-1.5 text-sm"
                />
                <div className="flex gap-2">
                  <button
                    type="submit"
                    className="flex-1 flex items-center justify-center gap-2 rounded-xl bg-emerald-800 text-white py-2.5 text-sm font-semibold hover:bg-emerald-900"
                  >
                    <Send className="w-4 h-4" aria-hidden="true" /> Ask
                  </button>
                  <button
                    type="button"
                    onClick={() => engine.discard()}
                    className="flex items-center justify-center gap-2 rounded-xl border border-neutral-300 px-3 py-2.5 text-sm hover:bg-neutral-50"
                  >
                    <Trash2 className="w-4 h-4" aria-hidden="true" /> Discard
                  </button>
                </div>
              </form>
            )}

            {engine.ready && snap.state !== 'confirming' && (
              <>
                <label className="flex items-center gap-2 text-xs text-neutral-700">
                  <span>Language</span>
                  <select
                    value={snap.language}
                    disabled={busy}
                    onChange={(e) => engine.setLanguage(e.target.value as VoiceLanguage)}
                    className="flex-1 rounded-lg border border-neutral-300 px-2 py-1"
                  >
                    {VOICE_LANGUAGES.map((l) => (
                      <option key={l.code} value={l.code} disabled={l.support === 'unsupported'}>
                        {voiceLanguageLabel(l)}
                      </option>
                    ))}
                  </select>
                </label>
                {VOICE_LANGUAGES.find((l) => l.code === snap.language)?.support === 'experimental' && (
                  <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1" role="note">
                    Experimental language: the transcript may contain mistakes. Check it carefully before pressing Ask.
                  </p>
                )}
                <p className="text-[11px] text-neutral-500">
                  Hausa and Igbo voice are not yet supported. You can still type questions in any language.
                </p>
                <button
                  type="button"
                  onClick={onTalk}
                  className={`w-full flex items-center justify-center gap-2 rounded-xl py-3 text-sm font-semibold text-white ${
                    busy ? 'bg-red-700 hover:bg-red-800' : 'bg-emerald-800 hover:bg-emerald-900'
                  }`}
                  aria-keyshortcuts="Alt+V"
                >
                  {busy ? <MicOff className="w-4 h-4" aria-hidden="true" /> : <Mic className="w-4 h-4" aria-hidden="true" />}
                  {busy ? 'Stop' : 'Talk'}
                </button>
                <p className="text-[11px] text-neutral-500">
                  Your recording is sent to InfoTrust's online speech service to be transcribed. Answers come only from
                  official records.
                </p>
              </>
            )}
          </div>
        </section>
      )}
    </>
  );
};
