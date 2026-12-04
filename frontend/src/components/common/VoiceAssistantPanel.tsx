import { useEffect, useRef } from 'react';
import { Mic, Square, X } from 'lucide-react';
import { VoiceWave } from './VoiceWave';
import { useReader } from './ReaderContext';
import './reader.css';

export type { CheckClaim } from './ReaderContext';

const primary = 'inline-flex items-center justify-center gap-2 min-h-[44px] px-5 bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-xs sm:text-sm uppercase tracking-wider rounded-xl transition-all cursor-pointer disabled:opacity-60 disabled:cursor-default';
const secondary = 'inline-flex items-center justify-center gap-2 min-h-[44px] px-4 bg-neutral-100 hover:bg-emerald-50 text-neutral-800 hover:text-emerald-900 font-semibold text-xs sm:text-sm rounded-xl transition-all cursor-pointer';

/**
 * The InfoTrust Reader panel. It has no launcher and opens only for “read updates”.
 * Every other voice turn, including the wake word, runs in the homepage search field.
 * Bottom sheet on phones. Global keys: Alt+V starts voice in the search field; Esc stops.
 */
export function VoiceAssistantPanel() {
  const { engine, snap, busy, panelOpen, closePanel, tapFieldMic, typeInstead } = useReader();
  const panel = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (panelOpen) {
      if (!panel.current?.contains(document.activeElement)) opener.current = document.activeElement as HTMLElement;
      panel.current?.focus();
    }
  }, [panelOpen]);

  function close() {
    closePanel();
    requestAnimationFrame(() => {
      const target = opener.current?.isConnected && opener.current !== document.body ? opener.current : document.getElementById('search-input');
      target?.focus();
    });
  }

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === 'v' && !e.repeat) {
        e.preventDefault();
        const field = document.getElementById('search-input');
        field?.scrollIntoView({ block: 'center' });
        tapFieldMic();
      } else if (e.key === 'Escape' && (panelOpen || busy)) {
        // Esc stops the current turn. The background wake word stays as set in the accessibility menu.
        e.preventDefault();
        if (panelOpen) close();
        else engine.stop(false);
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

  if (!panelOpen) return null;
  const last = snap.turns.at(-1);
  const lastPrompt = last?.role === 'assistant' ? last.text : '';
  const reviewing = snap.state === 'confirming';
  const words = snap.interim || snap.transcript;

  return <section ref={panel} tabIndex={-1} aria-label="InfoTrust Reader"
    className="reader-panel fixed z-[60] inset-x-0 bottom-0 sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[26rem] max-h-[85dvh] sm:max-h-[calc(100dvh-3rem)] flex flex-col bg-white text-neutral-900 border border-neutral-200 rounded-t-3xl sm:rounded-2xl shadow-2xl font-sans">
    <div className="sm:hidden mx-auto mt-2 h-1 w-10 rounded-full bg-neutral-300" aria-hidden="true" />
    <header className="flex items-center justify-between gap-2 px-5 pt-3 pb-2">
      <h2 className="text-sm font-extrabold uppercase tracking-wider text-neutral-900">
        info<span className="text-emerald-700">Trust</span> Reader
      </h2>
      <div className="flex items-center gap-1">
        <button type="button" onClick={close} aria-label="Close Reader and turn off voice"
          className="p-2 rounded-full text-neutral-500 hover:text-neutral-800 hover:bg-neutral-100 transition-colors cursor-pointer">
          <X className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>
    </header>

    <div className="overflow-y-auto overscroll-contain px-5 pb-5 space-y-4 text-sm">
      {(snap.state === 'listening' || snap.talking) && <VoiceWave mode={snap.talking ? 'speak' : 'listen'} />}

      {words && !reviewing && <div className="bg-neutral-50 border border-neutral-200 rounded-xl px-4 py-3">
        <p className="text-[11px] font-bold uppercase tracking-wider text-neutral-500">Your words</p>
        <p className="font-semibold mt-1">{words}</p>
      </div>}

      {snap.state === 'choosing' && <div className="space-y-2">
        <p className="font-semibold">Check a claim or ask a question?</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={primary} onClick={() => engine.chooseIntent('claim')}>Check claim</button>
          <button type="button" className={secondary} onClick={() => engine.chooseIntent('question')}>Ask a question</button>
        </div>
      </div>}

      {reviewing && <div className="space-y-2">
        <label htmlFor="reader-draft" className="block text-[11px] font-bold uppercase tracking-wider text-neutral-500">Your {snap.intent}</label>
        <textarea id="reader-draft" maxLength={1000} value={snap.pendingQuestion ?? ''}
          onFocus={e => engine.editQuestion(e.currentTarget.value)} onChange={e => engine.editQuestion(e.target.value)}
          className="block w-full min-h-[4.5rem] bg-white border border-neutral-200 rounded-xl px-4 py-3 font-semibold focus:outline-none focus:border-emerald-600" />
        <div className="flex flex-wrap gap-2">
          <button type="button" className={primary}
            disabled={(snap.pendingQuestion?.trim().length ?? 0) < 3 || (snap.pendingQuestion?.length ?? 0) > 1000}
            onClick={() => engine.confirmQuestion()}>{snap.intent === 'claim' ? 'Check claim' : 'Ask'}</button>
          <button type="button" className={secondary} onClick={() => engine.startListening(snap.intent)}>Say it again</button>
        </div>
      </div>}

      {snap.savedNotice && <p className="bg-amber-50 border border-amber-200 text-amber-900 rounded-xl px-4 py-3 text-xs font-medium">{snap.savedNotice}</p>}

      {snap.blocks.length > 0 ? <div className="border-2 border-emerald-600/30 rounded-2xl p-4 space-y-2">
        <ol className="max-h-[36dvh] overflow-y-auto space-y-1">
          {snap.blocks.map((block, i) => <li key={i} lang={block.lang} aria-current={i === snap.activeBlock || undefined}
            className="reader-block rounded-lg px-3 py-2 text-neutral-800 leading-relaxed">
            {block.role === 'source' && <span className="block text-[11px] font-bold uppercase tracking-wider text-emerald-700">Source</span>}
            {block.text}
          </li>)}
        </ol>
        <div className="flex flex-wrap gap-2 pt-1">
          <button type="button" className={secondary} onClick={() => engine.replay()}>Listen again</button>
          {snap.blocks.some(b => b.role === 'source') && <button type="button" className={secondary} onClick={() => engine.replay(true)}>Read sources</button>}
        </div>
      </div> : !reviewing && snap.state !== 'choosing' && lastPrompt && <p className="text-neutral-700">{lastPrompt}</p>}

      <div className="flex flex-wrap gap-2 pt-1">
        {engine.ready && <button type="button" className={primary} aria-keyshortcuts="Alt+V"
          onClick={() => busy ? engine.stop(false) : engine.startListening()}>
          {busy ? <Square className="w-4 h-4" aria-hidden="true" /> : <Mic className="w-4 h-4" aria-hidden="true" />}
          {busy ? 'Stop' : 'Talk'}
        </button>}
        <button type="button" className={secondary} onClick={() => typeInstead(snap.pendingQuestion ?? snap.transcript)}>Type instead</button>
      </div>
    </div>
  </section>;
}
