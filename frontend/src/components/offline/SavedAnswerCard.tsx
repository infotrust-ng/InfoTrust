import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, ExternalLink, FileSearch, RotateCcw, Square, Volume2 } from 'lucide-react';
import { useSay } from '../../context/AccessibilityContext';
import { daysThatPassed, sayDate, sayDay } from '../../lib/answerDates';
import { answerStore } from '../../services/offlineCache';
import { englishTexts, isTranslated, type SavedAnswer } from '../../services/savedAnswers';
import { playAudio } from '../../services/voiceRecorder';
import type { Playback } from '../../services/voiceAssistant';
import { TranslatedAnswerCard } from '../common/TranslatedAnswerCard';

const INEC = 'https://www.inecnigeria.org/';

/**
 * A native speaker's approved recording. It is saved on the device when it is first played,
 * and from then on it also plays offline. It is not downloaded unasked: many people pay for data.
 */
const Recording: React.FC<{ url: string; isOnline: boolean; label?: string; lang?: string }> = ({ url, isOnline, label = 'Listen', lang }) => {
  const [saved, setSaved] = useState<Blob | null>(null);
  const [playing, setPlaying] = useState(false);
  const playback = useRef<Playback | null>(null);

  useEffect(() => {
    let live = true;
    void answerStore.get<Blob>('recordings', url).then((blob) => live && setSaved(blob));
    return () => {
      live = false;
      playback.current?.stop();
    };
  }, [url]);

  if (!saved && !isOnline) return null;

  const onClick = async () => {
    if (playing) {
      playback.current?.stop();
      setPlaying(false);
      return;
    }
    setPlaying(true);
    try {
      let sound = saved;
      if (!sound) {
        const response = await fetch(url);
        if (!response.ok) throw new Error(String(response.status));
        sound = await response.blob();
        setSaved(sound);
        void answerStore.put('recordings', url, sound);
      }
      playback.current = playAudio(sound);
      await playback.current.done;
    } catch {
      // The text stays on the screen.
    }
    setPlaying(false);
  };

  return (
    <button
      type="button"
      onClick={() => void onClick()}
      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 text-xs text-neutral-700 hover:bg-emerald-50 cursor-pointer"
    >
      {playing ? <Square className="h-3.5 w-3.5" aria-hidden="true" /> : <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />}
      <span lang={playing ? undefined : lang}>{playing ? 'Stop' : label}</span>
    </button>
  );
};

/** A saved answer. Its age, and a last day that has passed, always come before the answer itself. */
export const SavedAnswerCard: React.FC<{ answer: SavedAnswer; isOnline: boolean; onAskAgain?: (question: string) => void }> = ({
  answer,
  isOnline,
  onAskAgain,
}) => {
  const say = useSay();
  const passed = daysThatPassed(englishTexts(answer), answer.savedAt);
  const over = passed.lastDay ?? passed.day;
  const age = (
    <>
      {over && (
        <div data-testid="saved-answer-passed" className="p-3 bg-amber-50 border border-amber-300 rounded-xl text-amber-950 text-sm flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0 text-amber-700" aria-hidden="true" />
          <p>
            <strong>
              {passed.lastDay ? say('The last day in this answer has passed:') : say('The date in this answer has passed:')} {sayDay(over)}.
            </strong>{' '}
            {say('Please check INEC for new information.')}{' '}
            <a href={INEC} target="_blank" rel="noopener noreferrer" className="font-semibold underline">
              INEC’s website
            </a>
          </p>
        </div>
      )}
      <p className="text-sm font-semibold text-amber-950" data-testid="saved-answer-age">
        Saved on {sayDate(answer.savedAt)}. This may have changed.
      </p>
    </>
  );
  const again = onAskAgain && isOnline && (
    <button
      type="button"
      onClick={() => onAskAgain(answer.question)}
      className="inline-flex min-h-11 items-center gap-1.5 rounded-xl bg-emerald-700 px-4 text-xs font-bold text-white hover:bg-emerald-800 cursor-pointer"
    >
      <RotateCcw className="h-4 w-4" aria-hidden="true" />
      Ask again for the newest answer
    </button>
  );

  if (isTranslated(answer)) {
    const { recordingUrl } = answer;
    return (
      <TranslatedAnswerCard
        data-testid="saved-answer"
        answer={answer}
        question={answer.question}
        listen={(label, lang) => recordingUrl && <Recording url={recordingUrl} isOnline={isOnline} label={label} lang={lang} />}
        before={age}
        after={again}
        readDates
      />
    );
  }
  return (
    <div data-testid="saved-answer" className="bg-white border-2 border-emerald-600/30 rounded-2xl p-5 sm:p-6 shadow-sm space-y-3.5 text-left">
      {age}
      <p className="text-xs text-neutral-600">
        {answer.common ? 'Common question: ' : 'You asked: '}
        <span lang={answer.language} className="font-medium text-neutral-800">{answer.question}</span>
      </p>
      {answer.partial && <p className="text-xs font-semibold text-neutral-700">{say('Partially Answered from Records')}</p>}

      <div className="space-y-2">
        {answer.statements.map((statement, index) => {
          const refs = statement.sourceIds.map((id) => answer.sources.findIndex((source) => source.evidence_id === id)).filter((at) => at >= 0);
          return (
            <div key={index} className="text-sm text-neutral-900 leading-relaxed bg-neutral-50 p-3 rounded-xl border border-neutral-200/80">
              <span lang={answer.language}>{statement.text}</span>
              {statement.outdated && (
                <span className="ml-2 inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-800">
                  Outdated
                </span>
              )}
              {refs.length > 0 && <span className="ml-1.5 font-mono text-[10px] text-emerald-700">{refs.map((at) => `[${at + 1}]`).join(' ')}</span>}
            </div>
          );
        })}
      </div>

      {answer.recordingUrl && <Recording url={answer.recordingUrl} isOnline={isOnline} />}

      {answer.caveats.length > 0 && (
        <div className="p-3 bg-amber-50/80 border border-amber-200/80 rounded-xl text-amber-950 text-xs space-y-1">
          {answer.caveats.map((caveat, index) => (
            <p key={index}>
              <span className="font-bold uppercase tracking-wider text-[10px] text-amber-800">Notice:</span> {caveat}
            </p>
          ))}
        </div>
      )}

      {answer.sources.length > 0 && (
        <div className="space-y-1.5 pt-2 border-t border-neutral-100">
          <p className="text-[11px] font-mono font-bold uppercase tracking-wider text-neutral-600 flex items-center gap-1.5">
            <FileSearch className="w-3.5 h-3.5 text-emerald-700" aria-hidden="true" />
            {say('Primary Document Citations')}
          </p>
          <ol className="space-y-1">
            {answer.sources.map((source, index) => (
              <li key={source.evidence_id || index} className="text-xs">
                <a href={source.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-semibold text-emerald-800 underline break-all">
                  [{index + 1}] {source.publisher || say('Official Electoral Registry')}
                  <ExternalLink className="w-3 h-3 shrink-0" aria-hidden="true" />
                </a>{' '}
                <span className="text-neutral-600">read by InfoTrust on {sayDate(source.retrieved_at)}</span>
                {source.superseded && <span className="text-amber-800"> · {say('Superseded — shown for history only')}</span>}
              </li>
            ))}
          </ol>
        </div>
      )}

      {again}
    </div>
  );
};
