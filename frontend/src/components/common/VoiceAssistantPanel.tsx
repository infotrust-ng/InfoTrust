import React, { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { Mic, MicOff, X, Download, AudioLines } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import {
  Cue,
  RecognitionLike,
  RecognitionStatic,
  SpeakableUpdate,
  VoiceAssistant,
  VoiceState,
} from '../../services/voiceAssistant';

const WAKE_PREF_KEY = 'infotrust_voice_wake_word';

function getRecognitionCtor(): (new () => RecognitionLike) | null {
  const w = window as unknown as { SpeechRecognition?: new () => RecognitionLike };
  // On-device recognition is only exposed on the unprefixed constructor.
  return w.SpeechRecognition ?? null;
}

function pickVoice(lang: string): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis?.getVoices() ?? [];
  return (
    voices.find((v) => v.lang === lang) ||
    voices.find((v) => v.lang === 'en-NG') ||
    voices.find((v) => v.lang.startsWith('en-GB')) ||
    voices.find((v) => v.lang.startsWith('en')) ||
    null
  );
}

/** Short tones so blind users know when the assistant starts and stops listening. */
function makeCuePlayer() {
  let ctx: AudioContext | null = null;
  const tone = (freq: number, at: number, dur = 0.09) => {
    if (!ctx) return;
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
      ctx = ctx ?? new AudioContext();
      if (cue === 'wake') {
        tone(660, 0);
        tone(990, 0.1);
      } else if (cue === 'listen') tone(880, 0);
      else if (cue === 'done') {
        tone(740, 0);
        tone(494, 0.1);
      } else tone(220, 0, 0.2);
    } catch {
      /* audio not available */
    }
  };
}

/** Speaks one sentence at a time; a newer sentence or cancel() silences older callbacks. */
function makeSpeaker() {
  let current: SpeechSynthesisUtterance | null = null;
  return {
    speak(text: string, lang: string, onEnd: () => void) {
      const synth = window.speechSynthesis;
      if (!synth) {
        onEnd();
        return;
      }
      const u = new SpeechSynthesisUtterance(text);
      const voice = pickVoice(lang);
      if (voice) u.voice = voice;
      u.lang = voice?.lang || lang;
      u.onend = () => u === current && onEnd();
      u.onerror = () => u === current && onEnd();
      current = u;
      synth.speak(u);
    },
    cancel() {
      current = null;
      window.speechSynthesis?.cancel();
    },
  };
}

const STATUS: Record<VoiceState, string> = {
  checking: 'Checking what your browser supports...',
  unsupported: 'Voice is not available in this browser.',
  needs_download: 'One-time download needed.',
  downloading: 'Downloading the English speech pack...',
  idle: 'Press Talk or Alt+V to ask about the election.',
  sleeping: 'Waiting for you to say "InfoTrust".',
  listening: 'Listening...',
  confirming: 'Say yes to check it, or ask again.',
  thinking: 'Checking...',
  speaking: 'Speaking. Talk at any time to interrupt, or say stop.',
};

const ANNOUNCE: Partial<Record<VoiceState, string>> = {
  listening: 'Listening.',
  idle: 'Voice assistant stopped.',
  sleeping: 'Waiting for the wake word.',
};

/**
 * Floating voice assistant: talk to infoTrust, hear answers, interrupt at any
 * time, and optionally wake it by saying "InfoTrust". All listening happens on
 * the device. Shortcut: Alt+V to talk, Escape to stop.
 */
export const VoiceAssistantPanel: React.FC = () => {
  const { askQaAction, fetchFeed, isOnline, lastSyncedAt } = useApi();
  const [open, setOpen] = useState(false);
  const [announcement, setAnnouncement] = useState('');

  // The engine lives for the whole session; keep the latest API helpers in refs.
  const live = useRef({ askQaAction, fetchFeed, isOnline, lastSyncedAt });
  useEffect(() => {
    live.current = { askQaAction, fetchFeed, isOnline, lastSyncedAt };
  });

  const engine = useMemo(() => {
    const Ctor = getRecognitionCtor();
    const speaker = makeSpeaker();
    return new VoiceAssistant({
      createRecognition: () => (Ctor ? new Ctor() : null),
      recognitionStatic: (Ctor as unknown as RecognitionStatic) ?? null,
      speak: speaker.speak,
      cancelSpeech: speaker.cancel,
      ask: (text) =>
        live.current.askQaAction({
          text,
          selected_language: 'en',
          entered_by: 'voice',
          // Sent only after the user confirmed or heard the read-back without objecting.
          transcript_confirmed: true,
        }),
      loadUpdates: async () => {
        const feed = await live.current.fetchFeed();
        return feed.items.slice(0, 10) as SpeakableUpdate[];
      },
      isOnline: () => live.current.isOnline && navigator.onLine,
      lastSyncedAt: () => live.current.lastSyncedAt,
      cue: makeCuePlayer(),
    });
  }, []);

  const snap = useSyncExternalStore(engine.subscribe, engine.getSnapshot);

  useEffect(() => {
    engine.init().then(() => {
      let wanted = false;
      try {
        wanted = localStorage.getItem(WAKE_PREF_KEY) === 'on';
      } catch {
        /* storage blocked */
      }
      if (wanted) engine.setWakeEnabled(true);
    });
    return () => engine.dispose();
  }, [engine]);

  useEffect(() => {
    const text = ANNOUNCE[snap.state];
    if (text) setAnnouncement(text);
  }, [snap.state]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey && (e.key === 'v' || e.key === 'V')) {
        e.preventDefault();
        setOpen(true);
        if (['listening', 'speaking', 'thinking', 'confirming'].includes(engine.getSnapshot().state)) engine.stop();
        else engine.startListening();
      } else if (e.key === 'Escape' && open) {
        engine.stop();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [engine, open]);

  const busy = ['listening', 'speaking', 'thinking', 'confirming'].includes(snap.state);
  const ready = engine.ready;

  const toggleWake = (on: boolean) => {
    engine.setWakeEnabled(on);
    try {
      localStorage.setItem(WAKE_PREF_KEY, on ? 'on' : 'off');
    } catch {
      /* storage blocked */
    }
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
          {snap.state === 'sleeping' ? <AudioLines className="w-6 h-6" aria-hidden="true" /> : <Mic className="w-6 h-6" aria-hidden="true" />}
        </button>
      )}

      {open && (
        <section
          aria-label="Voice assistant"
          className="fixed right-4 bottom-24 sm:bottom-6 z-50 w-[min(24rem,calc(100vw-2rem))] max-h-[70vh] flex flex-col rounded-2xl bg-white border border-neutral-200 shadow-2xl text-neutral-900"
        >
          <header className="flex items-center justify-between px-4 py-3 border-b border-neutral-200">
            <h2 className="text-sm font-semibold">Voice assistant</h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="p-1 rounded hover:bg-neutral-100"
              aria-label="Close voice assistant panel"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </header>

          <ol className="flex-1 overflow-y-auto px-4 py-3 space-y-2 text-sm" aria-label="Conversation">
            {snap.turns.length === 0 && !snap.interim && (
              <li className="text-neutral-500">
                Ask things like "When is the next governorship election in Anambra?" or say "read updates".
              </li>
            )}
            {snap.turns.map((t) => (
              <li key={t.id} className={t.role === 'user' ? 'text-right' : ''}>
                <span className="sr-only">{t.role === 'user' ? 'You said: ' : 'infoTrust said: '}</span>
                <span
                  className={`inline-block rounded-xl px-3 py-2 ${
                    t.role === 'user' ? 'bg-emerald-50 text-emerald-950' : 'bg-neutral-100 text-neutral-900'
                  }`}
                >
                  {t.text}
                </span>
              </li>
            ))}
            {snap.interim && (
              <li className="text-right" aria-hidden="true">
                <span className="inline-block rounded-xl px-3 py-2 bg-emerald-50/60 text-emerald-900 italic">{snap.interim}</span>
              </li>
            )}
          </ol>

          <div className="px-4 py-3 border-t border-neutral-200 space-y-3">
            <p className="text-xs text-neutral-600">{snap.message || STATUS[snap.state]}</p>

            {snap.state === 'needs_download' && (
              <button
                type="button"
                onClick={() => engine.installLanguagePack()}
                className="w-full flex items-center justify-center gap-2 rounded-xl bg-emerald-800 text-white py-2.5 text-sm font-semibold hover:bg-emerald-900"
              >
                <Download className="w-4 h-4" aria-hidden="true" /> Download speech pack
              </button>
            )}

            {ready && (
              <>
                <button
                  type="button"
                  onClick={() => (busy ? engine.stop() : engine.startListening())}
                  className={`w-full flex items-center justify-center gap-2 rounded-xl py-3 text-sm font-semibold text-white ${
                    busy ? 'bg-red-700 hover:bg-red-800' : 'bg-emerald-800 hover:bg-emerald-900'
                  }`}
                  aria-keyshortcuts="Alt+V"
                >
                  {busy ? <MicOff className="w-4 h-4" aria-hidden="true" /> : <Mic className="w-4 h-4" aria-hidden="true" />}
                  {busy ? 'Stop' : 'Talk'}
                </button>
                <label className="flex items-start gap-2 text-xs text-neutral-700">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={snap.wakeEnabled}
                    onChange={(e) => toggleWake(e.target.checked)}
                  />
                  <span>
                    Wake word: start when I say <strong>"InfoTrust"</strong> or <strong>"Info"</strong>. Listens on this
                    device only, while this page is open.
                  </span>
                </label>
              </>
            )}
          </div>
        </section>
      )}
    </>
  );
};
