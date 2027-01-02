import React, { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { History, Mic, RotateCcw, X } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import { useSay } from '../../context/AccessibilityContext';
import { defaultApiClient } from '../../services/api';
import { loadVoiceStatus } from '../../services/voiceStatus';
import { createMicRecorder, playAudio } from '../../services/voiceRecorder';
import { makeCuePlayer } from '../../services/voiceCue';
import { VoiceSession, VoicePhase } from '../../services/voiceSession';
import { VOICE_NEEDS_INTERNET, type VoiceAnswer } from '../../services/voiceAssistant';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { VoiceOrb } from './VoiceOrb';
import { HandsFreeSwitch } from './HandsFreeSwitch';
import type { HandsFree } from '../../services/wake/handsFree';

const CAPTION: Record<VoicePhase, string> = {
  checking: 'Checking the voice service…',
  idle: 'Ready when you are.',
  requesting: 'Waiting for microphone permission…',
  listening: 'Listening — ask your question, then pause.',
  thinking: '',
  speaking: 'Speaking the verified answer…',
  error: 'Something needs your attention.',
  unavailable: 'Voice is unavailable on this deployment.',
};

interface VoiceModeProps {
  open: boolean;
  onClose: () => void;
  /** Opened by saying "InfoTrust": greet, then listen; the microphone is already allowed. */
  autoStart?: boolean;
  handsFree?: HandsFree;
  onOpenPastQuestions?: () => void;
}

/**
 * Full-screen voice-first interface: one orb, the live transcript and the
 * grounded answer. The normal text UI is hidden while this is open; closing it
 * (Escape, the End button, or "Type instead") restores it.
 */
export const VoiceMode: React.FC<VoiceModeProps> = ({ open, onClose, autoStart = false, handsFree, onOpenPastQuestions }) => {
  const say = useSay();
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
        ask: (text, language, earlier) =>
          live.current.askQaAction({
            text,
            selected_language: language,
            entered_by: 'voice',
            // The transcript is displayed live in this screen; the citizen hears
            // the answer spoken before it is applied to anything.
            transcript_confirmed: true,
            ...(earlier.length ? { earlier_questions: earlier } : {}),
          }) as unknown as Promise<VoiceAnswer>,
        synthesize: (binding) => defaultApiClient.speakAnswer(binding),
        play: playAudio,
        isOnline: () => live.current.isOnline && navigator.onLine,
        cue: makeCuePlayer(),
      }),
    []
  );

  useEffect(() => {
    if (open && autoStart) void engine.greet();
  }, [open, autoStart, engine]);

  const [micPermission, setMicPermission] = useState<'granted' | 'denied' | 'prompt' | 'unknown'>('unknown');

  const snap = useSyncExternalStore(engine.subscribe, engine.getSnapshot);
  const blocked = qaAvailable === false;
  const unavailable = snap.phase === 'unavailable';

  useEffect(() => {
    if (!open) engine.endConversation();
    // The capability check and microphone request both happen in start(), i.e.
    // after an explicit Start/click. Checking here would put an await before
    // getUserMedia and break Safari's gesture requirement.
    return () => {
      engine.endConversation();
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

  const caption = !isOnline
    ? say(VOICE_NEEDS_INTERNET)
    : snap.message ||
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
            if (!isOnline) return;
            if (snap.phase === 'listening' || snap.phase === 'requesting') engine.stop();
            else if (snap.phase === 'thinking' || snap.phase === 'speaking') return;
            else void engine.start();
          }}
        />

        <p className="voice-caption" aria-live="polite">
          {/* The orb shows this phase by itself; only screen readers need the words. */}
          {caption || <span className="sr-only">Checking</span>}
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
          {isOnline && (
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
          )}

          {isOnline && (blocked || unavailable) && (
            <button type="button" className="voice-control" onClick={() => window.location.reload()}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              <span>Reload page</span>
            </button>
          )}

          {isOnline && (
          <button type="button" className="voice-control" onClick={() => void engine.retry()}>
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>{busy ? 'Restart' : 'Try again'}</span>
          </button>
          )}

          {onOpenPastQuestions && (!isOnline || unavailable) && (
            <button type="button" className="voice-control" onClick={onOpenPastQuestions}>
              <History className="h-4 w-4" aria-hidden="true" />
              <span>My past questions</span>
            </button>
          )}

          <button type="button" className="voice-control" data-variant="danger" onClick={onClose}>
            <span>Type instead</span>
          </button>
        </div>


        {handsFree && <HandsFreeSwitch handsFree={handsFree} />}

        {/* Kept one tap away instead of on screen: the voice screen shows only the orb, the
            conversation and the controls. */}
        <details className="voice-privacy">
          <summary>Privacy</summary>
          <p>
            Your recording is sent to InfoTrust’s online speech service to be transcribed. InfoTrust does not
            store it; the speech service may keep it under its own terms. Your last three questions are
            used to understand the next one until you close this screen.
          </p>
          <p>
            Your questions and their answers, as text, are saved on this device only. You can delete them, or
            switch saving off, in “My past questions”.
          </p>
          <p>
            With Hands-free on, the microphone stays open while InfoTrust is on screen. The sound is checked on
            this device only, and nothing is sent until voice opens.
          </p>
        </details>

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
