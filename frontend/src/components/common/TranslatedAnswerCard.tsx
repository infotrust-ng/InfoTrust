import React from 'react';
import { ExternalLink, FileSearch } from 'lucide-react';
import { useSay } from '../../context/AccessibilityContext';
import { sayDate } from '../../lib/answerDates';
import type { AnswerContent } from '../../services/savedAnswers';
import type { AnswerLabels } from '../../types/api';
import { WordsExplained } from './WordsExplained';

interface TranslatedAnswerCardProps {
  answer: AnswerContent;
  question: string | null;
  /** The "Listen" button, if it speaks the language of this answer. */
  listen?: (label: string, lang?: string) => React.ReactNode;
  /** For a saved answer: its age and a passed date, which come before everything else. */
  before?: React.ReactNode;
  after?: React.ReactNode;
  /** Adds when InfoTrust read each source. */
  readDates?: boolean;
}

/**
 * An answer in Pidgin, Hausa, Yoruba or Igbo, online and saved. The translation is the largest and
 * boldest text; the English that was checked against the source always stands under it. Nothing
 * may be cut off: accent marks need the height of the lines, and long words may break.
 */
export const TranslatedAnswerCard: React.FC<TranslatedAnswerCardProps & React.HTMLAttributes<HTMLDivElement>> = ({
  answer, question, listen, before, after, readDates = false, ...rest
}) => {
  const say = useSay();
  const { language, local } = answer;
  const lang = local?.labels ? language : undefined;
  const label: AnswerLabels = local?.labels ?? {
    your_answer: say('Grounded Electoral Intelligence'),
    official_documents: say('Grounded in Official Records'),
    never_guess: say('Strict Evidence Guardrail'),
    answer_for: 'Answer for',
    words_meaning: 'What these words mean',
    where_from: say('Primary Document Citations'),
    official_source: 'Official Source',
    notice: 'Notice',
    listen: 'Listen',
  };
  const headline = local?.headline || answer.headline;
  const caveats = local?.caveats ?? answer.caveats;

  return (
    <div {...rest} className="bg-white border-2 border-emerald-600/30 rounded-2xl p-5 sm:p-6 shadow-sm space-y-3.5 text-left animate-in fade-in duration-200">
      {before}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-neutral-100">
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />
          <span lang={lang} className="text-xs font-mono font-bold uppercase tracking-wider text-emerald-900">{label.your_answer}</span>
          <span
            lang={answer.partial ? undefined : lang}
            className="text-[10px] bg-emerald-100 text-emerald-800 font-semibold px-2 py-0.5 rounded-full border border-emerald-300"
          >
            {answer.partial ? say('Partially Answered from Records') : label.official_documents}
          </span>
        </div>
        <div lang={lang} className="text-[11px] font-mono text-neutral-500">{label.never_guess}</div>
      </div>

      {question && (
        <p className="text-[11px] text-neutral-500">
          <span lang={lang}>{label.answer_for}</span>: <span lang={language} className="font-medium text-neutral-700">{question}</span>
        </p>
      )}
      {headline && (
        <p lang={local?.headline ? language : undefined} className="text-xs sm:text-sm font-medium text-neutral-700">{headline}</p>
      )}
      {listen?.(label.listen, lang)}

      <div className="space-y-2">
        {answer.statements.map((statement, index) => {
          const refs = statement.sourceIds.map((id) => answer.sources.findIndex((source) => source.evidence_id === id)).filter((at) => at >= 0);
          return (
            <div key={index} className="bg-neutral-50 p-3 rounded-xl border border-neutral-200/80 flex items-start gap-2">
              <span className="text-emerald-700 font-bold font-mono text-xs mt-2">[{index + 1}]</span>
              <div className="min-w-0 break-words">
                <span lang={language} data-testid="translated-text" className="text-lg sm:text-xl font-extrabold leading-relaxed text-neutral-950">
                  {statement.text}
                </span>
                {statement.outdated && (
                  <span className="ml-2 inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-800">
                    Outdated
                  </span>
                )}
                {refs.length > 0 && <span className="ml-1.5 font-mono text-[10px] text-emerald-700">{refs.map((at) => `[${at + 1}]`).join(' ')}</span>}
                <p lang="en" data-testid="english-text" className="mt-1.5 text-xs sm:text-sm leading-relaxed text-neutral-600">
                  <span className="font-medium">English:</span> {statement.english}
                </p>
              </div>
            </div>
          );
        })}
      </div>

      <WordsExplained
        text={[answer.headline, ...answer.statements.map((statement) => statement.english)].join(' ')}
        title={label.words_meaning}
        lang={lang}
      />

      {answer.sources.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-neutral-100">
          <div className="text-[11px] font-mono font-bold uppercase tracking-wider text-neutral-500 flex items-center gap-1.5">
            <FileSearch className="w-3.5 h-3.5 shrink-0 text-emerald-700" aria-hidden="true" />
            <span><span lang={lang}>{label.where_from}</span> ({answer.sources.length})</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {answer.sources.map((source, index) => (
              <a
                key={source.evidence_id || index}
                href={source.url}
                target="_blank"
                rel="noopener noreferrer"
                className="p-2.5 bg-neutral-50 hover:bg-emerald-50/50 border border-neutral-200 rounded-xl flex items-center justify-between text-xs transition-colors group"
              >
                <div className="min-w-0 pr-2 break-words">
                  <div className="font-mono text-[10px] text-emerald-700 font-bold">[{index + 1}]</div>
                  <div className="font-bold text-neutral-900 group-hover:text-emerald-800">{source.publisher || say('Official Electoral Registry')}</div>
                  <div className="text-[10px] text-neutral-500 font-mono">
                    {source.kind === 'official_source' ? <span lang={lang}>{label.official_source}</span> : say('Published Reviewed Report')}
                    {source.version_number ? ` · version ${source.version_number}` : ''}
                    {source.published_at ? ` · ${source.published_at}` : ''}
                    {readDates ? ` · read by InfoTrust on ${sayDate(source.retrieved_at)}` : ''}
                  </div>
                  {source.superseded && (
                    <div className="mt-1 inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-800">
                      {say('Superseded — shown for history only')}
                    </div>
                  )}
                </div>
                <ExternalLink className="w-3.5 h-3.5 text-neutral-500 group-hover:text-emerald-700 flex-shrink-0" aria-hidden="true" />
              </a>
            ))}
          </div>
        </div>
      )}

      {caveats.length > 0 && (
        <div className="p-3 bg-amber-50/80 border border-amber-200/80 rounded-xl text-amber-950 text-xs space-y-1">
          {caveats.map((caveat, index) => (
            <p key={index}>
              <span lang={lang} className="font-bold uppercase tracking-wider text-[10px] text-amber-800">{label.notice}:</span>{' '}
              <span lang={caveat === answer.caveats[index] ? 'en' : language}>{caveat}</span>
            </p>
          ))}
        </div>
      )}
      {after}
    </div>
  );
};
