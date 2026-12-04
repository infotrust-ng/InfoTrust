import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { ArrowUpRight, BookOpen, Mic, MicOff, Square, X } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import type { AskQaInput, QADisplayBlock, QAResponse } from '../../types/api';
import { offlineCache, isUnreachable } from '../../services/offlineCache';
import { makeCuePlayer, makeSpeaker } from '../../services/readerAudio';
import { SPEECH_RATES, VoiceAssistant, readerBlocks } from '../../services/voiceAssistant';
import type { ReaderIntent, RecognitionLike, RecognitionStatic, VoiceState } from '../../services/voiceAssistant';
import { ReaderLevel } from './ReaderLevel';
import './reader.css';

const WAKE = 'infotrust_voice_wake_word';
const RATE = 'infotrust_reader_rate';
function read(key: string) { try { return localStorage.getItem(key); } catch { return null; } }
function write(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* optional */ } }

export type CheckClaim = (body: AskQaInput) => Promise<QAResponse>;
const captions: Record<VoiceState, string> = {
  checking: 'Checking this device', unsupported: 'Private speech unavailable', needs_download: 'Speech pack needed',
  downloading: 'Downloading speech pack', idle: 'Ready', sleeping: 'Waiting for “InfoTrust”',
  listening: 'Listening', choosing: 'Choose an action', confirming: 'Review your words',
  thinking: 'Checking records', speaking: 'Reading aloud',
};

export function VoiceAssistantPanel({ hero, claimAction, onType }: {
  hero: HTMLElement | null;
  claimAction: React.RefObject<CheckClaim | null>;
  onType: (draft: string) => void;
}) {
  const api = useApi();
  const live = useRef(api);
  useEffect(() => { live.current = api; }, [api]);
  const [placement, setPlacement] = useState<'hero' | 'compact' | null>(null);
  const [visibleElement, setVisibleElement] = useState<HTMLElement | null>(null);
  const heroVisible = !!hero && visibleElement === hero;
  const opener = useRef<HTMLElement | null>(null);
  const panel = useRef<HTMLElement>(null);
  const compact = useRef<HTMLButtonElement>(null);
  const heroButton = useRef<HTMLButtonElement>(null);
  const questionButton = useRef<HTMLButtonElement>(null);
  const restoreTo = useRef<'claim' | 'question' | 'compact'>('compact');

  const engine = useMemo(() => {
    const Ctor = (window as unknown as { SpeechRecognition?: (new () => RecognitionLike) & RecognitionStatic }).SpeechRecognition;
    const speaker = makeSpeaker();
    const input = (text: string): AskQaInput => ({ text, entered_by: 'voice', selected_language: 'en', transcript_confirmed: true });
    return new VoiceAssistant({
      createRecognition: () => Ctor ? new Ctor() : null, recognitionStatic: Ctor ?? null,
      speak: speaker.speak, cancelSpeech: speaker.cancel, cue: makeCuePlayer(),
      ask: text => live.current.askQaAction(input(text)),
      checkClaim: text => (claimAction.current ?? live.current.askQaAction)(input(text)),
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
      initialRate: Number(read(RATE)), saveRate: rate => write(RATE, String(rate)),
    });
  }, [claimAction]);
  const snap = useSyncExternalStore(engine.subscribe, engine.getSnapshot);
  const busy = ['listening', 'choosing', 'confirming', 'thinking', 'speaking'].includes(snap.state);
  const micOn = busy || snap.state === 'sleeping';
  const wakeLabel = snap.state === 'sleeping' ? 'Wake listening' : snap.wakeEnabled ? 'Wake paused' : 'Wake off';
  const status = `${snap.readingBack ? 'Reading back your words' : captions[snap.state]} · Mic ${micOn ? 'on' : 'off'} · ${wakeLabel}`;
  const where = placement === 'hero' && !hero ? 'compact' : placement;
  const open = where !== null;
  useEffect(() => {
    if (!hero) return;
    const observer = new IntersectionObserver(([entry]) => setVisibleElement(entry.isIntersecting ? hero : null));
    observer.observe(hero);
    return () => observer.disconnect();
  }, [hero]);

  useEffect(() => {
    let active = true;
    let wake = engine.getSnapshot().wakeEnabled;
    const unsubscribe = engine.subscribe(() => {
      const enabled = engine.getSnapshot().wakeEnabled;
      if (wake !== enabled) write(WAKE, enabled ? 'on' : 'off');
      wake = enabled;
    });
    engine.init().then(() => { if (active && read(WAKE) === 'on') engine.setWakeEnabled(true); });
    return () => { active = false; unsubscribe(); engine.dispose(); };
  }, [engine]);

  function show(place: 'compact' | 'hero', intent?: ReaderIntent, button?: HTMLButtonElement) {
    if (!open) {
      opener.current = button ?? document.activeElement as HTMLElement;
      restoreTo.current = place === 'compact' ? 'compact' : intent === 'question' ? 'question' : 'claim';
    }
    setPlacement(place);
    if (intent) engine.startListening(intent);
  }

  function close() {
    write(WAKE, 'off');
    engine.stop();
    setPlacement(null);
    requestAnimationFrame(() => {
      const fallback = restoreTo.current === 'compact' ? compact.current :
        restoreTo.current === 'question' ? questionButton.current : heroButton.current;
      const target = opener.current?.isConnected && opener.current !== document.body ? opener.current : fallback ?? compact.current ?? heroButton.current;
      target?.focus();
    });
  }

  useEffect(() => { if (where) panel.current?.focus(); }, [where]);
  useEffect(() => {
    if (!open && busy) setPlacement(heroVisible ? 'hero' : 'compact');
  }, [busy, open, heroVisible]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === 'v' && !e.repeat) {
        e.preventDefault();
        show(heroVisible ? 'hero' : 'compact', 'auto');
      } else if (e.key === 'Escape' && (open || engine.getSnapshot().wakeEnabled || read(WAKE) === 'on')) {
        e.preventDefault();
        close();
      }
    };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  });

  useEffect(() => {
    const row = panel.current?.querySelector<HTMLElement>('li[aria-current=true]');
    const list = row?.parentElement;
    if (!row || !list || list.scrollHeight <= list.clientHeight) return;
    const delta = row.getBoundingClientRect().top - list.getBoundingClientRect().top;
    if (delta < 0 || delta + row.offsetHeight > list.clientHeight) list.scrollTop += delta;
  }, [snap.activeBlock]);
  const last = snap.turns.at(-1);
  const lastPrompt = last?.role === 'assistant' ? last.text : '';
  const reviewing = snap.state === 'confirming';
  const desk = (
    <section className={`reader-desk reader-${where}`} ref={panel} tabIndex={-1} aria-label="InfoTrust Reader">
      <header><div><BookOpen aria-hidden="true" /><h2>InfoTrust Reader</h2></div>
        <button type="button" onClick={close} aria-label="Close Reader and turn off voice"><X /></button></header>
      <div className="reader-content">
        <p className="reader-state"><span className={micOn ? 'mic-on' : ''} />{status}</p>
        {snap.state === 'listening' && <ReaderLevel />}
        {snap.message && <p className="reader-message">{snap.message}</p>}
        {engine.ready && <div className="reader-actions">
          <button type="button" className="reader-main" aria-keyshortcuts="Alt+V" onClick={() => busy ? engine.stop(false) : engine.startListening()}>
            {busy ? <Square /> : <Mic />}{busy ? 'Stop turn' : 'Talk'}
          </button>
          <button type="button" onClick={() => { engine.stop(); onType(snap.pendingQuestion ?? snap.transcript); setPlacement(null); }}>Type instead</button>
        </div>}
        {!engine.ready && <div className="reader-actions">
          {snap.state === 'needs_download' && <button type="button" onClick={() => engine.installLanguagePack()}>Download speech pack</button>}
          <button type="button" onClick={() => { onType(snap.transcript); setPlacement(null); }}>Type instead</button>
        </div>}
        {(snap.interim || snap.transcript) && !reviewing && <div className="reader-transcript">
          <h3>Your words</h3><p>{snap.interim || snap.transcript}</p></div>}
        {snap.state === 'choosing' && <div><p>{lastPrompt}</p><div className="reader-actions">
          <button type="button" onClick={() => engine.chooseIntent('claim')}>Check claim</button>
          <button type="button" onClick={() => engine.chooseIntent('question')}>Answer a question</button>
        </div></div>}
        {reviewing && <div className="reader-transcript"><label htmlFor="reader-draft">Your {snap.intent}</label>
          <textarea id="reader-draft" maxLength={1000} value={snap.pendingQuestion ?? ''}
            onFocus={e => engine.editQuestion(e.currentTarget.value)} onChange={e => engine.editQuestion(e.target.value)} />
          <div className="reader-actions"><button type="button" className="reader-main"
            disabled={(snap.pendingQuestion?.trim().length ?? 0) < 3 || (snap.pendingQuestion?.length ?? 0) > 1000}
            onClick={() => engine.confirmQuestion()}>{snap.intent === 'claim' ? 'Check claim' : 'Send question'}<ArrowUpRight /></button>
            <button type="button" onClick={() => engine.startListening(snap.intent)}>Say it again</button></div>
        </div>}
        {snap.savedNotice && <p className="reader-saved">{snap.savedNotice}</p>}
        {snap.blocks.length > 0 ? <div className="reader-answer"><h3>Checked answer</h3><ol>{snap.blocks.map((block, i) =>
          <li key={i} lang={block.lang} aria-current={i === snap.activeBlock || undefined}>
            {block.role === 'source' && <small>{i === snap.activeBlock ? 'Reading source' : 'Source'}</small>}
            {block.text}</li>)}</ol><div className="reader-actions">
            <button type="button" onClick={() => engine.replay()}>Replay</button>
            {snap.blocks.some(b => b.role === 'source') && <button type="button" onClick={() => engine.replay(true)}>Read sources</button>}
          </div></div> : !reviewing && snap.state !== 'choosing' && lastPrompt && <p>{lastPrompt}</p>}
        <div className="reader-settings">
          <label>Speech rate <select value={snap.rate} onChange={e => engine.setRate(Number(e.target.value))}>
            {SPEECH_RATES.map(rate => <option key={rate} value={rate}>{rate}×</option>)}</select></label>
          <label><input type="checkbox" checked={snap.muted} onChange={e => engine.setMuted(e.target.checked)} />Mute speech</label>
          {engine.ready && <label><input type="checkbox" checked={snap.wakeEnabled} onChange={e => engine.setWakeEnabled(e.target.checked)} />Wake on “InfoTrust” or “Hey InfoTrust”</label>}
        </div>
        {engine.ready && <p className="reader-hint">Say “read updates”, “faster” or “slower”. Say “turn off voice” to switch off the mic.</p>}
      </div>
    </section>
  );
  return <>
    <div className="sr-only" role="status" aria-atomic="true">{status}{snap.message ? '. ' + snap.message : ''}</div>
    {hero && createPortal(where === 'hero' ? desk : <div className="reader-entry">
      <button ref={heroButton} type="button" onClick={e => show('hero', 'claim', e.currentTarget)}><Mic aria-hidden="true" /><span>Speak a claim<small>InfoTrust Reader</small></span></button>
      <button ref={questionButton} type="button" onClick={e => show('hero', 'question', e.currentTarget)}>Ask a question<ArrowUpRight aria-hidden="true" /></button>
      <p>{status}</p>
    </div>, hero)}
    {where === 'compact' ? desk : !heroVisible && <button type="button" ref={compact} className="reader-launcher"
      onClick={e => show('compact', undefined, e.currentTarget)} aria-label={`Open InfoTrust Reader. ${status}`}>
      {micOn ? <Mic /> : <MicOff />}<span>InfoTrust Reader<small>{status}</small></span></button>}
  </>;
}
