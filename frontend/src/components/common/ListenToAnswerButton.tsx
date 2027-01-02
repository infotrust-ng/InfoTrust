import React, { useEffect, useRef, useState } from 'react';
import { Volume2, VolumeX, Loader2 } from 'lucide-react';
import { defaultApiClient } from '../../services/api';
import { Playback, VOICE_UNAVAILABLE_MESSAGE } from '../../services/voiceAssistant';
import { playAudio } from '../../services/voiceRecorder';
import type { QASpeechBinding } from '../../types/api';

/**
 * Plays InfoTrust's online speech of a validated QA answer. The backend only
 * speaks text bound by the answer's speech_token. No browser speech fallback:
 * if the service fails, the button shows that voice is unavailable.
 */
export const ListenToAnswerButton: React.FC<{ speech?: QASpeechBinding | null; label?: string; lang?: string }> = ({ speech, label, lang }) => {
  const [state, setState] = useState<'idle' | 'loading' | 'playing' | 'unavailable'>('idle');
  const playback = useRef<Playback | null>(null);
  const run = useRef(0);

  useEffect(() => {
    run.current++;
    playback.current?.stop();
    playback.current = null;
    setState('idle');
  }, [speech?.speech_token]);

  useEffect(() => () => playback.current?.stop(), []);

  if (!speech) return null;

  const onClick = async () => {
    if (state === 'loading' || state === 'playing') {
      run.current++;
      playback.current?.stop();
      playback.current = null;
      setState('idle');
      return;
    }
    const id = ++run.current;
    if (!navigator.onLine) {
      setState('unavailable');
      return;
    }
    setState('loading');
    try {
      const audio = await defaultApiClient.speakAnswer(speech);
      if (id !== run.current) return;
      playback.current = playAudio(audio);
      setState('playing');
      await playback.current.done;
      if (id === run.current) setState('idle');
    } catch {
      if (id === run.current) setState('unavailable');
    }
  };

  const active = state === 'loading' || state === 'playing';
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <button
        type="button"
        onClick={onClick}
        className={`px-2.5 py-1 rounded-lg border text-xs flex items-center gap-1.5 cursor-pointer transition-colors ${
          active ? 'bg-rose-50 text-rose-700 border-rose-300' : 'bg-white hover:bg-emerald-50 text-neutral-700 border-neutral-200'
        }`}
        aria-label={active ? 'Stop the spoken answer' : label ? undefined : 'Listen to this answer (online)'}
      >
        {state === 'loading' ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
        ) : active ? (
          <VolumeX className="w-3.5 h-3.5" aria-hidden="true" />
        ) : (
          <Volume2 className="w-3.5 h-3.5" aria-hidden="true" />
        )}
        <span lang={active ? undefined : lang}>{active ? 'Stop' : (label ?? 'Listen')}</span>
      </button>
      {state === 'unavailable' && (
        <span role="alert" className="text-[11px] text-amber-900">
          {VOICE_UNAVAILABLE_MESSAGE}
        </span>
      )}
    </div>
  );
};
