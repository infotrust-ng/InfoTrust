import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronRight, Send, Trash2, X } from 'lucide-react';
import { useSay } from '../../context/AccessibilityContext';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { useSavedAnswers } from '../../hooks/useSavedAnswers';
import { daysThatPassed, sayDate } from '../../lib/answerDates';
import { englishTexts, savedAnswers, type SavedAnswer } from '../../services/savedAnswers';
import { SavedAnswerCard } from './SavedAnswerCard';

interface PastQuestionsProps {
  open: boolean;
  isOnline: boolean;
  onClose: () => void;
  onAsk: (question: string) => void;
}

const Row: React.FC<{ answer: SavedAnswer; onOpen: () => void }> = ({ answer, onOpen }) => {
  const passed = daysThatPassed(englishTexts(answer), answer.savedAt);
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="w-full min-h-11 flex items-center justify-between gap-3 rounded-xl border border-neutral-200 bg-white px-3 py-2.5 text-left hover:bg-emerald-50/50 cursor-pointer"
      >
        <span className="min-w-0">
          <span lang={answer.language} className="block text-sm font-semibold text-neutral-900 break-words">{answer.question}</span>
          <span className="block text-xs text-neutral-600">
            Saved on {sayDate(answer.savedAt)}
            {(passed.lastDay || passed.day) && <span className="font-semibold text-amber-800"> · Its date has passed</span>}
          </span>
        </span>
        <ChevronRight className="h-4 w-4 shrink-0 text-neutral-500" aria-hidden="true" />
      </button>
    </li>
  );
};

/** The person's own questions and answers on this device, and InfoTrust's common answers. Works offline. */
export const PastQuestions: React.FC<PastQuestionsProps> = ({ open, isOnline, onClose, onAsk }) => {
  const say = useSay();
  const panel = useRef<HTMLDivElement>(null);
  const { answers, waiting, common, saving } = useSavedAnswers(open);
  const [shown, setShown] = useState<SavedAnswer | null>(null);
  const [asking, setAsking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  useFocusTrap(panel, open, onClose);

  useEffect(() => {
    if (open) return;
    setShown(null);
    setAsking(false);
    setMessage(null);
  }, [open]);

  if (!open) return null;

  const heading = 'text-xs font-bold text-neutral-700 uppercase tracking-wider';
  const nothing = !answers.length && !waiting.length;

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="past-questions-title" className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-neutral-950/70 backdrop-blur-xs">
      <div ref={panel} className="bg-neutral-50 rounded-3xl shadow-2xl border border-neutral-200 max-w-2xl w-full max-h-[92vh] flex flex-col overflow-hidden text-neutral-900">
        <div className="flex items-center justify-between gap-2 p-4 sm:px-6 border-b border-neutral-200 bg-white">
          <h2 id="past-questions-title" className="text-base font-bold">My past questions</h2>
          <button type="button" onClick={onClose} aria-label="Close my past questions" className="h-11 w-11 inline-flex items-center justify-center rounded-xl text-neutral-600 hover:bg-neutral-100 cursor-pointer">
            <X className="w-5 h-5" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 sm:px-6 space-y-5">
          {shown ? (
            <>
              <button type="button" onClick={() => setShown(null)} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-emerald-800 cursor-pointer">
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                Back to the list
              </button>
              <SavedAnswerCard answer={shown} isOnline={isOnline} onAskAgain={onAsk} />
            </>
          ) : (
            <>
              {savedAnswers.onlyOnPage() && (
                <p className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950">
                  {say('Your browser does not allow saving, or its storage is full. This list is lost when you close the page.')}
                </p>
              )}

              {waiting.length > 0 && (
                <section aria-labelledby="past-waiting" className="space-y-2">
                  <h3 id="past-waiting" className={heading}>Without an answer</h3>
                  <ul className="space-y-2">
                    {waiting.map((item) => (
                      <li key={item.key} className="rounded-xl border border-neutral-200 bg-white px-3 py-2.5 flex flex-wrap items-center justify-between gap-2">
                        <span className="min-w-0 flex-1 basis-48">
                          <span className="block text-sm font-semibold break-words">{item.question}</span>
                          {item.reason === 'changed' && (
                            <span className="block text-xs text-amber-800">{say('The old answer was removed, because it may be wrong now.')}</span>
                          )}
                        </span>
                        <button
                          type="button"
                          disabled={!isOnline}
                          onClick={() => onAsk(item.question)}
                          className="inline-flex min-h-11 items-center gap-1.5 rounded-xl bg-emerald-700 px-4 text-xs font-bold text-white hover:bg-emerald-800 disabled:bg-neutral-200 disabled:text-neutral-700 disabled:cursor-not-allowed cursor-pointer"
                        >
                          <Send className="h-4 w-4" aria-hidden="true" />
                          {isOnline ? 'Send' : 'Send when online'}
                          <span className="sr-only">: {item.question}</span>
                        </button>
                        <button type="button" onClick={() => void savedAnswers.stopWaiting(item.question)} aria-label={`Remove: ${item.question}`} className="h-11 w-11 inline-flex items-center justify-center rounded-xl text-neutral-600 hover:bg-neutral-100 cursor-pointer">
                          <X className="h-4 w-4" aria-hidden="true" />
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {answers.length > 0 && (
                <section aria-labelledby="past-answers" className="space-y-2">
                  <h3 id="past-answers" className={heading}>Your saved answers</h3>
                  <ul className="space-y-2">
                    {answers.map((answer) => <Row key={answer.key} answer={answer} onOpen={() => setShown(answer)} />)}
                  </ul>
                </section>
              )}

              {nothing && (
                <p className="text-sm text-neutral-700">
                  {saving
                    ? say('You have no saved questions yet. When you get an answer, it is saved here, and you can read it offline.')
                    : say('Saving is off, so new questions are not listed here.')}
                </p>
              )}

              {common.length > 0 && (
                <section aria-labelledby="past-common" className="space-y-2">
                  <h3 id="past-common" className={heading}>Common questions</h3>
                  <ul className="space-y-2">
                    {common.map((answer) => <Row key={answer.key} answer={answer} onOpen={() => setShown(answer)} />)}
                  </ul>
                </section>
              )}

              <section aria-labelledby="past-privacy" className="space-y-3 border-t border-neutral-200 pt-4">
                <h3 id="past-privacy" className={heading}>Your privacy</h3>
                <p className="text-xs text-neutral-700">
                  {say('This list is stored on this device only. Anyone who uses this device can read it.')}
                </p>
                <label className="flex min-h-11 items-center gap-3 text-sm font-semibold cursor-pointer">
                  <input
                    type="checkbox"
                    role="switch"
                    checked={saving}
                    onChange={(event) => {
                      const on = event.target.checked;
                      void savedAnswers.setSaving(on).then((stored) =>
                        setMessage(
                          !stored
                            ? say('Your choice could not be stored. It counts until you close the page.')
                            : on
                              ? null
                              : say('New questions are not saved. The ones in this list stay until you delete them.'),
                        ),
                      );
                    }}
                    className="h-5 w-5 accent-emerald-700"
                  />
                  Save my questions on this device
                </label>
                {!asking ? (
                  <button type="button" disabled={nothing} onClick={() => setAsking(true)} className="inline-flex min-h-11 items-center gap-1.5 rounded-xl border border-red-300 bg-white px-4 text-xs font-bold text-red-800 hover:bg-red-50 disabled:border-neutral-200 disabled:text-neutral-600 disabled:cursor-not-allowed cursor-pointer">
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                    Delete my saved questions
                  </button>
                ) : (
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="font-semibold">Delete all your questions and answers from this device?</span>
                    <button
                      type="button"
                      onClick={() =>
                        void savedAnswers.deleteAll().then((done) => {
                          setAsking(false);
                          setMessage(done ? say('Your saved questions and answers were deleted.') : say('Deleting did not work. Please delete the site data in your browser settings.'));
                        })
                      }
                      className="min-h-11 rounded-xl bg-red-700 px-4 text-xs font-bold text-white hover:bg-red-800 cursor-pointer"
                    >
                      Yes, delete them
                    </button>
                    <button type="button" onClick={() => setAsking(false)} className="min-h-11 rounded-xl border border-neutral-300 bg-white px-4 text-xs font-semibold hover:bg-neutral-100 cursor-pointer">
                      Keep them
                    </button>
                  </div>
                )}
                <p role="status" className="text-xs font-semibold text-neutral-800">{message}</p>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
