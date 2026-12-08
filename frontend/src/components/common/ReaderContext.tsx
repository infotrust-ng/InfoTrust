import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { useApi } from '../../context/ApiContext';
import type { AskQaInput, QADisplayBlock, QAResponse } from '../../types/api';
import { offlineCache, isUnreachable } from '../../services/offlineCache';
import { listenForWake } from '../../services/wakeMicrophone';
import { wakeSettings } from '../../services/wakeDetection';
import { makeCuePlayer, makeSpeaker } from '../../services/readerAudio';
import { makeConversationHost } from '../../services/conversationHost';
import { makeVoiceMetrics } from '../../services/voiceMetrics';
import { ONLINE_SPEECH_ERROR, PLAIN_STATUS, SPEECH_RATES, VoiceAssistant, isMetered, packPolicy, readerBlocks } from '../../services/voiceAssistant';
import type { RecognitionLike, RecognitionStatic, VoiceSnapshot, VoiceState } from '../../services/voiceAssistant';

export type CheckClaim = (body: AskQaInput) => Promise<QAResponse>;

const WAKE = 'infotrust_voice_wake_word';
const RATE = 'infotrust_reader_rate';
const DECLINED = 'infotrust_voice_pack_declined';
/** Online voice (Gemini Live) is pending owner approval; typing is the fallback until then. */
const ONLINE_VOICE = false;
/**
 * Gemini Live conversation for the adult-operated demo. Off unless VITE_GEMINI_LIVE=on.
 * Any refusal (consent, token, quota, microphone) silently continues with Talk.
 */
const GEMINI_LIVE = import.meta.env?.VITE_GEMINI_LIVE === 'on';
const BUSY: VoiceState[] = ['listening', 'choosing', 'confirming', 'thinking', 'speaking'];

function read(store: Storage | undefined, key: string) { try { return store?.getItem(key) ?? null; } catch { return null; } }
function write(store: Storage | undefined, key: string, value: string) { try { store?.setItem(key, value); } catch { /* optional */ } }
const local = () => (typeof localStorage === 'undefined' ? undefined : localStorage);
const session = () => (typeof sessionStorage === 'undefined' ? undefined : sessionStorage);

/** Precise state for assistive technology only; never shown on screen. */
const SR_STATE: Record<VoiceState, string> = {
  checking: 'Checking whether this device can recognise speech', unsupported: 'Private speech recognition is unavailable on this device',
  needs_download: 'An English speech pack is needed for private voice input', downloading: 'Downloading the English speech pack',
  idle: 'Voice ready', sleeping: 'Waiting for the wake word InfoTrust', listening: 'Listening',
  choosing: 'Choose check a claim or ask a question', confirming: 'Review your words',
  thinking: 'Checking', speaking: 'Reading aloud',
};

export function srStatus(snap: VoiceSnapshot): string {
  const mic = BUSY.includes(snap.state) || snap.state === 'sleeping' ? 'microphone on' : 'microphone off';
  const wake = snap.state === 'sleeping' ? 'wake word listening' : snap.wakeEnabled ? 'wake word paused' : 'wake word off';
  const state = snap.readingBack ? 'Reading back your words' : SR_STATE[snap.state];
  return `${state}. ${mic}, ${wake}.${snap.message ? ' ' + snap.message : ''}`;
}

export type FieldTap = 'listening' | 'stopped' | 'preparing' | 'type';

export const TOAST = {
  ready: 'Voice is ready',
  preparing: PLAIN_STATUS.preparing,
  unavailable: PLAIN_STATUS.unavailable,
  micBlocked: 'Allow the microphone to use voice, or type your claim.',
  needsWifi: 'Voice needs Wi-Fi the first time — you can type for now',
} as const;

interface ReaderValue {
  engine: VoiceAssistant;
  snap: VoiceSnapshot;
  busy: boolean;
  /** The search field shows this turn (every turn except “read updates”). */
  fieldActive: boolean;
  panelOpen: boolean;
  closePanel: () => void;
  tapFieldMic: () => FieldTap;
  registerClaim: (fn: CheckClaim | null) => void;
  typeInstead: (draft: string) => void;
  toast: (message: string) => void;
}

const ReaderContext = createContext<ReaderValue | null>(null);

export function useReader(): ReaderValue {
  const value = useContext(ReaderContext);
  if (!value) throw new Error('useReader must be used inside ReaderProvider');
  return value;
}

export function ReaderProvider({ children, onType, onShowField }: {
  children: React.ReactNode;
  onType: (draft: string) => void;
  /** Bring the homepage search field on screen (wake word or Alt+V from another view). */
  onShowField: () => void;
}) {
  const api = useApi();
  const live = useRef(api);
  useEffect(() => { live.current = api; }, [api]);
  const claim = useRef<CheckClaim | null>(null);

  const engine = useMemo(() => {
    type SpeechConstructor = (new () => RecognitionLike) & RecognitionStatic;
    const browser = window as Window & { SpeechRecognition?: SpeechConstructor; webkitSpeechRecognition?: SpeechConstructor };
    const Ctor = browser.SpeechRecognition;
    const OnlineCtor = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
    const speaker = makeSpeaker();
    const input = (text: string): AskQaInput => ({ text, entered_by: 'voice', selected_language: 'en', transcript_confirmed: true });
    let conversation;
    if (GEMINI_LIVE) {
      const metrics = makeVoiceMetrics(local());
      // Live-check readout from a remote-debugging console. Timings and reasons only, no words.
      Object.assign(window, {
        infotrustVoiceReport: metrics.report, infotrustVoiceEvents: metrics.events, infotrustVoiceClear: metrics.clear,
      });
      conversation = makeConversationHost({ eligible: true, metrics, storage: local() });
    }
    return new VoiceAssistant({
      conversation,
      createOnlineRecognition: OnlineCtor && window.isSecureContext ? () => new OnlineCtor() : undefined,
      createRecognition: () => Ctor ? new Ctor() : null, recognitionStatic: Ctor ?? null,
      listenForWake, wakeSettings: wakeSettings(import.meta.env),
      speak: speaker.speak, cancelSpeech: speaker.cancel, cue: makeCuePlayer(),
      ask: text => live.current.askQaAction(input(text)),
      checkClaim: text => (claim.current ?? live.current.askQaAction)(input(text)),
      loadUpdates: async () => {
        const { data, cached, syncedAt } = await live.current.fetchFeedWithOrigin();
        return { items: data.items.slice(0, 10), cached, syncedAt };
      },
      loadUpdateDisplay: async (item, cached) => {
        const key = `${item.report_id}/${item.version}`;
        if (!cached) {
          try {
            const { display, outcome } = await live.current.askQaAction({ text: item.claim, selected_language: 'en' });
            const keep = outcome === 'answered' && readerBlocks(display).some(b => b.role === 'source');
            const syncedAt = await offlineCache.saveReaderUpdate(key, keep ? display : []);
            return { display, syncedAt, cached: false };
          } catch (err) { if (!isUnreachable(err)) throw err; }
        }
        const saved = await offlineCache.loadReaderUpdate<QADisplayBlock[]>(key);
        return { display: saved?.data, syncedAt: saved?.syncedAt ?? null, cached: true };
      },
      isOnline: () => live.current.isOnline && navigator.onLine,
      lastSyncedAt: () => live.current.lastSyncedAt,
      initialRate: Number(read(local(), RATE)), saveRate: rate => write(local(), RATE, String(rate)),
    });
  }, []);
  const snap = useSyncExternalStore(engine.subscribe, engine.getSnapshot);
  const busy = BUSY.includes(snap.state);
  const [declined, setDeclined] = useState(() => read(session(), DECLINED) === 'yes');
  const [panelOpen, setPanelOpen] = useState(false);
  const [toasts, setToasts] = useState<Array<{ id: number; text: string }>>([]);
  const toastId = useRef(0);

  const toast = useCallback((text: string) => {
    const id = ++toastId.current;
    setToasts(list => [...list.filter(t => t.text !== text), { id, text }].slice(-3));
    setTimeout(() => setToasts(list => list.filter(t => t.id !== id)), 4000);
  }, []);

  useEffect(() => {
    let active = true;
    let wake = engine.getSnapshot().wakeEnabled;
    let blocked = false;
    const unsubscribe = engine.subscribe(() => {
      const now = engine.getSnapshot();
      if (wake !== now.wakeEnabled) write(local(), WAKE, now.wakeEnabled ? 'on' : 'off');
      wake = now.wakeEnabled;
      if (now.message === ONLINE_SPEECH_ERROR) toast(now.message);
      if (now.micBlocked && !blocked) toast(TOAST.micBlocked);
      blocked = now.micBlocked;
    });
    // Wake stays off unless the voter switched it on in the accessibility menu.
    engine.init().then(() => { if (active && read(local(), WAKE) === 'on') engine.setWakeEnabled(true); });
    return () => { active = false; unsubscribe(); engine.dispose(); };
  }, [engine, toast]);

  // “Read updates” is the only turn that opens the Reader panel. Others (including the wake
  // word) run in the search field, which is brought on screen if another view is showing.
  useEffect(() => {
    if (busy && snap.updates && !panelOpen) setPanelOpen(true);
    if (busy && !snap.updates && !panelOpen && !document.getElementById('search-input')) onShowField();
  }, [busy, snap.updates, panelOpen, onShowField]);

  useEffect(() => {
    const stopHidden = () => { if (document.hidden) engine.stopOnlineField(); };
    document.addEventListener('visibilitychange', stopHidden);
    return () => document.removeEventListener('visibilitychange', stopHidden);
  }, [engine]);

  const tapFieldMic = useCallback((): FieldTap => {
    const s = engine.getSnapshot();
    if (BUSY.includes(s.state)) {
      engine.stop(false);
      return 'stopped';
    }
    if ((!GEMINI_LIVE || !engine.ready) && engine.canStartOnlineField) {
      if (window.confirm("Use online voice for this turn? Your browser may send microphone audio to its speech service. You’ll confirm the words before InfoTrust checks them.")) {
        if (engine.startOnlineField()) {
          setPanelOpen(false);
          return 'listening';
        }
      } else {
        return 'type';
      }
    }
    if (engine.ready) {
      setPanelOpen(false);
      engine.startListening('claim', { field: true });
      return 'listening';
    }
    if (s.state === 'checking' || s.state === 'downloading') { toast(TOAST.preparing); return 'preparing'; }
    if (s.state !== 'needs_download') { toast(TOAST.unavailable); return 'type'; }
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean; type?: string } }).connection;
    const metered = isMetered(connection);
    const choice = packPolicy({ declined, metered, onlineVoice: ONLINE_VOICE });
    if (choice !== 'install') { toast(metered && !declined ? TOAST.needsWifi : TOAST.unavailable); return 'type'; }
    toast(TOAST.preparing);
    // install() runs inside the tap so Chrome can show its own prompt; typing stays available.
    void engine.installLanguagePack().then(ok => {
      if (ok) toast(TOAST.ready);
      else {
        write(session(), DECLINED, 'yes');
        setDeclined(true);
      }
    });
    return 'preparing';
  }, [engine, declined, toast]);

  const closePanel = useCallback(() => {
    engine.stop(false);
    setPanelOpen(false);
  }, [engine]);

  const registerClaim = useCallback((fn: CheckClaim | null) => { claim.current = fn; }, []);
  const value: ReaderValue = {
    engine, snap, busy, panelOpen, closePanel, tapFieldMic, registerClaim, toast,
    fieldActive: busy && !panelOpen,
    typeInstead: draft => { engine.stop(false, false); setPanelOpen(false); onType(draft); },
  };
  return <ReaderContext.Provider value={value}>
    {children}
    <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">{srStatus(snap)}</div>
    {/* Sonner-style toasts: short, self-dismissing, announced politely. */}
    <div role="status" aria-live="polite" aria-relevant="additions"
      className="fixed z-[90] bottom-4 inset-x-4 sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[22rem] flex flex-col gap-2 pointer-events-none">
      {toasts.map(t => <div key={t.id}
        className="reader-toast pointer-events-auto bg-white border border-neutral-200 shadow-lg rounded-xl px-4 py-3 text-sm font-medium text-neutral-900">
        {t.text}
      </div>)}
    </div>
  </ReaderContext.Provider>;
}

function Switch({ on, onChange, label, disabled }: { on: boolean; onChange: () => void; label: string; disabled?: boolean }) {
  return <button type="button" onClick={onChange} disabled={disabled} role="switch" aria-checked={on} aria-label={label}
    className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 disabled:opacity-50 disabled:cursor-default ${on ? 'bg-emerald-600' : 'bg-neutral-200'}`}>
    <span className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-xs ring-0 transition duration-200 ease-in-out ${on ? 'translate-x-5' : 'translate-x-0'}`} />
  </button>;
}

/** Voice settings, rendered inside the existing accessibility menu. */
export function VoiceSettingsSection() {
  const { engine, snap } = useReader();
  const row = 'flex items-center justify-between gap-3';
  return <div className="space-y-3">
    <div>
      <span className="font-semibold text-xs text-neutral-900 block">Voice</span>
      <span className="text-[11px] text-neutral-500">Tap the mic in the search bar to say your claim. Say “stop” at any time.</span>
    </div>
    <label className={row}>
      <span className="text-xs text-neutral-800">Reading speed</span>
      <select value={snap.rate} onChange={e => engine.setRate(Number(e.target.value))}
        className="border border-neutral-200 rounded-xl px-2 py-1 bg-white text-xs font-semibold">
        {SPEECH_RATES.map(rate => <option key={rate} value={rate}>{rate === 1 ? 'Normal' : `${rate}×`}</option>)}
      </select>
    </label>
    <div className={row}>
      <span className="text-xs text-neutral-800">Read answers aloud</span>
      <Switch on={!snap.muted} onChange={() => engine.setMuted(!snap.muted)} label="Read answers aloud" />
    </div>
    <div className={row}>
      <div>
        <span className="text-xs text-neutral-800 block">Start when I say “InfoTrust”</span>
        <span className="text-[11px] text-neutral-500">The microphone listens in the background. A dot on the mic shows it is on.</span>
      </div>
      <Switch on={snap.wakeEnabled} onChange={() => engine.setWakeEnabled(!snap.wakeEnabled)}
        label="Start when I say InfoTrust" disabled={!engine.ready} />
    </div>
  </div>;
}
