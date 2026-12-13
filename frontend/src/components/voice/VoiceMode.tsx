import React, { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { Mic, RotateCcw, X } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import { defaultApiClient } from '../../services/api';
import { loadVoiceStatus } from '../../services/voiceStatus';
import { createMicRecorder, playAudio } from '../../services/voiceRecorder';
import { makeCuePlayer } from '../../services/voiceCue';
import { VoiceSession, VoicePhase } from '../../services/voiceSession';
import type { VoiceAnswer } from '../../services/voiceAssistant';
import { VOICE_LANGUAGES, voiceLanguageLabel, type VoiceLanguage } from '../../services/voiceAssistant';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { VoiceOrb } from './VoiceOrb';

const CAPTION: Record<VoicePhase, string> = {
  checking: 'Checking the voice service…',
  idle: 'Ready when you are.',
  requesting: 'Waiting for microphone permission…',
  listening: 'Listening — ask your question, then pause.',
  thinking: 'Checking approved sources…',
  speaking: 'Speaking the verified answer…',
  error: 'Something needs your attention.',
  unavailable: 'Voice is unavailable on this deployment.',
};

interface VoiceModeProps {
  open: boolean;
  onClose: () => void;
}

/**
 * Full-screen voice-first interface: one orb, the live transcript and the
 * grounded answer. The normal text UI is hidden while this is open; closing it
 * (Escape, the End button, or "Type instead") restores it.
 */
export const VoiceMode: React.FC<VoiceModeProps> = ({ open, onClose }) => {
  const { askQaAction, isOnline, qaAvailable, qaMessage } = useApi();
  const live = useRef({ askQaAction, isOnline });
  useEffect(() => {
    live.current = { askQaAction, isOnline };
  });
  const panelRef = useRef<HTMLDivElement>(null);
  useFocusTrap(panelRef, open, onClose);

  const engine = useMemo(
    () =>
      new VoiceSession({
        checkStatus: () => loadVoiceStatus(),
        createRecorder: createMicRecorder,
        transcribe: async (recording, language) =>
          (await defaultApiClient.transcribeVoice(recording.audio, recording.mimeType, recording.durationMs, language)).data,
        ask: (text, language) =>
          live.current.askQaAction({
            text,
            selected_language: language,
            entered_by: 'voice',
            // The transcript is displayed live in this screen; the citizen hears
            // the answer spoken before it is applied to anything.
            transcript_confirmed: true,
          }) as unknown as Promise<VoiceAnswer>,
        synthesize: (binding) => defaultApiClient.speakAnswer(binding),
        play: playAudio,
        isOnline: () => live.current.isOnline && navigator.onLine,
        cue: makeCuePlayer(),
      }),
    []
  );

  const [micPermission, setMicPermission] = useState<'granted' | 'denied' | 'prompt' | 'unknown'>('unknown');

  const snap = useSyncExternalStore(engine.subscribe, engine.getSnapshot);
  const blocked = qaAvailable === false;
  const unavailable = snap.phase === 'unavailable';

  useEffect(() => {
    if (!open) engine.stop();
    // The capability check and microphone request both happen in start(), i.e.
    // after an explicit Start/click. Checking here would put an await before
    // getUserMedia and break Safari's gesture requirement.
    return () => {
      engine.stop();
    };
  }, [open, engine]);

  useEffect(() => {
    if (!open || !navigator.permissions?.query) return;
    let cancelled = false;
    void navigator.permissions
      .query({ name: 'microphone' as PermissionName })
      .then((status) => {
        if (!cancelled) setMicPermission(status.state);
      })
      .catch(() => {
        if (!cancelled) setMicPermission('unknown');
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const caption =
    snap.message ||
    (blocked
      ? qaMessage ||
        'Grounded question answering is not configured on this deployment, so voice answers are unavailable. Search and published reports still work.'
      : unavailable
        ? qaMessage || CAPTION.unavailable
        : CAPTION[snap.phase]);
  const listening = snap.phase === 'listening';
  const busy = snap.phase === 'thinking' || snap.phase === 'speaking' || snap.phase === 'requesting';

  return (
    <div
      className="voice-screen"
      role="dialog"
      aria-modal="true"
      aria-labelledby="voice-mode-title"
      ref={panelRef}
    >
      <header className="flex items-center justify-between px-5 py-4 sm:px-8">
        <div className="flex items-center gap-2 text-sm font-bold tracking-tight text-emerald-100">
          <span className="inline-flex h-2 w-2 rounded-full bg-emerald-300" aria-hidden="true" />
          <span id="voice-mode-title">InfoTrust Voice</span>
          {snap.provider && (
            <span className="rounded-full border border-emerald-300/30 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-emerald-200">
              {snap.provider}
            </span>
          )}
        </div>
        <button type="button" className="voice-control" onClick={onClose} aria-label="Close voice mode">
          <X className="h-4 w-4" aria-hidden="true" />
          <span>End voice</span>
        </button>
      </header>

      <main className="flex flex-1 flex-col items-center justify-center gap-5 px-5 pb-6 sm:px-8">
        <VoiceOrb
          phase={snap.phase}
          level={snap.level}
          onClick={() => {
            if (snap.phase === 'listening' || snap.phase === 'requesting') engine.stop();
            else if (snap.phase === 'thinking' || snap.phase === 'speaking') return;
            else void engine.start();
          }}
        />

        <p className="voice-caption" aria-live="polite">
          {caption}
        </p>

        <div className="w-full max-w-2xl space-y-3">
          {snap.transcript && (
            <p className="voice-transcript" aria-label="You said">
              “{snap.transcript}”
            </p>
          )}

          {snap.answer && (
            <div className="voice-answer" aria-live="polite">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300/80">Verified answer</p>
              <p className="mt-1.5 whitespace-pre-line">{snap.answer}</p>
              {snap.sources.length > 0 && (
                <div className="mt-3 flex flex-wrap">
                  {snap.sources.map((source, index) => (
                    <a
                      key={`${source.url}-${index}`}
                      className="voice-source"
                      href={source.url}
                      target="_blank"
                      rel="noreferrer noopener"
                    >
                      {source.publisher || 'Approved source'}
                    </a>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-center gap-2">
          {listening && (
            <button type="button" className="voice-control" onClick={() => engine.finish()}>
              <span>Send now</span>
            </button>
          )}
          <button
            type="button"
            className="voice-control"
            onClick={() => {
              if (snap.phase === 'listening' || snap.phase === 'requesting') engine.stop();
              else void engine.start();
            }}
            disabled={snap.phase === 'requesting' || snap.phase === 'thinking' || snap.phase === 'speaking'}
          >
            <Mic className="h-4 w-4" aria-hidden="true" />
            <span>
              {snap.phase === 'listening' || snap.phase === 'requesting'
                ? 'Stop listening'
                : 'Start listening'}
            </span>
          </button>

          {(blocked || unavailable) && (
            <button type="button" className="voice-control" onClick={() => window.location.reload()}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              <span>Reload page</span>
            </button>
          )}

          <button type="button" className="voice-control" onClick={() => void engine.retry()}>
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>{busy ? 'Restart' : 'Try again'}</span>
          </button>

          <label className="voice-control" aria-label="Answer language">
            <span className="sr-only">Answer language</span>
            <select
              className="bg-transparent text-emerald-50 outline-none"
              value={snap.language}
              onChange={(event) => engine.setLanguage(event.target.value as VoiceLanguage)}
            >
              {VOICE_LANGUAGES.map((language) => (
                <option key={language.code} value={language.code} className="text-neutral-900">
                  {voiceLanguageLabel(language)}
                </option>
              ))}
            </select>
          </label>

          <button type="button" className="voice-control" data-variant="danger" onClick={onClose}>
            <span>Type instead</span>
          </button>
        </div>

        <p className="max-w-lg text-center text-[11px] leading-relaxed text-emerald-200/60">
          Say “{snap.wakePhrase}” and your question, or just speak — the turn ends when you pause. Audio is
          transcribed by ElevenLabs; InfoTrust keeps no recording.
        </p>

        {micPermission === 'denied' && (
          <p className="max-w-lg text-center text-[11px] leading-relaxed text-amber-200/90" role="status">
            Microphone access is blocked for this site. Allow it in the browser’s site settings (the lock icon
            in the address bar), then reload this page.
          </p>
        )}
      </main>
    </div>
  );
};
