import React, { useState, useSyncExternalStore } from 'react';
import { Cpu, History, Send, WifiOff } from 'lucide-react';
import { useSay } from '../../context/AccessibilityContext';
import { useSavedAnswers } from '../../hooks/useSavedAnswers';
import { sayDate } from '../../lib/answerDates';
import type { Match } from '../../lib/questionMatch';
import { savedAnswers, type Kept, type SavedAnswer } from '../../services/savedAnswers';
import { SavedAnswerCard } from './SavedAnswerCard';

const MAIN_BUTTON =
  'inline-flex min-h-11 items-center gap-1.5 rounded-xl bg-emerald-700 px-4 text-xs font-bold text-white hover:bg-emerald-800 disabled:bg-neutral-200 disabled:text-neutral-700 disabled:cursor-not-allowed cursor-pointer';
const SIDE_BUTTON =
  'inline-flex min-h-11 items-center gap-1.5 rounded-xl border border-neutral-300 bg-white px-4 text-xs font-semibold text-neutral-800 hover:bg-neutral-100 cursor-pointer';

/** Looks for a saved answer. With no match, the question is kept so that it can be sent later. */
export async function lookUpOffline(question: string): Promise<OfflineReply> {
  const match = await savedAnswers.find(question);
  return { question, match, kept: match ? null : await savedAnswers.wait(question), choice: null, state: navigator.onLine ? 'unreachable' : 'offline' };
}

export interface OfflineReply {
  question: string;
  match: Match<SavedAnswer> | null;
  kept: Kept | null;
  /** What the person said to "Is this what you asked before?". */
  choice: 'yes' | 'no' | null;
  /** The server is slow and still working; there was no internet; the server did not answer; or it had no answer to give. */
  state: 'checking' | 'offline' | 'unreachable' | 'no-news';
}

/** The saved answer that is on the screen: the same question, or a similar one after a yes. */
export const savedOnScreen = (reply: OfflineReply | null): SavedAnswer | null =>
  reply?.match && (reply.match.kind === 'same' || reply.choice === 'yes') ? reply.match.item : null;

interface OfflineAnswerProps {
  reply: OfflineReply;
  isOnline: boolean;
  /** The page already says above what went wrong, with "Try again". */
  explained: boolean;
  onChoose: (choice: 'yes' | 'no') => void;
  onAsk: (question: string) => void;
  onOpenPastQuestions: () => void;
}

/** Shown while an answer is late, or in its place when InfoTrust cannot be reached. It never makes an answer up. */
export const OfflineAnswer: React.FC<OfflineAnswerProps> = ({ reply, isOnline, explained, onChoose, onAsk, onOpenPastQuestions }) => {
  const say = useSay();
  const { question, match, kept, choice, state } = reply;
  const checking = state === 'checking';
  const saved = savedOnScreen(reply);
  const where = checking
    ? say('The answer is taking longer than usual. Still checking for a newer answer.')
    : state === 'no-news'
      ? say('InfoTrust has no newer answer right now.')
      : isOnline
        ? say('We could not reach InfoTrust.')
        : say('You are offline.');
  const Icon = checking ? Cpu : WifiOff;
  const sign = <Icon className={`w-4 h-4 shrink-0 ${checking ? 'animate-spin text-emerald-700' : ''}`} aria-hidden="true" />;

  if (saved) {
    return (
      <div role="status" data-testid="offline-answer" className="space-y-2">
        <p className="text-xs text-neutral-700 flex items-center gap-1.5">
          {sign}
          {where} {saved.common ? say('This is a saved common answer.') : say('This is an answer that you got before.')}
        </p>
        <SavedAnswerCard answer={saved} isOnline={isOnline} onAskAgain={checking ? undefined : () => onAsk(question)} />
      </div>
    );
  }

  return (
    <div role="status" data-testid="offline-answer" className="bg-amber-50/70 border border-amber-200 rounded-2xl p-5 shadow-sm space-y-3 text-sm text-neutral-900">
      {!explained && (
        <p className="text-xs text-neutral-700 flex items-center gap-1.5">
          {sign}
          {where}
        </p>
      )}
      {match && choice !== 'no' ? (
        <>
          <p className="font-bold">{match.item.common ? 'Is this what you want to know?' : 'Is this what you asked before?'}</p>
          <p lang={match.item.language} className="rounded-xl border border-neutral-200 bg-white p-3">“{match.item.question}”</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={MAIN_BUTTON} onClick={() => onChoose('yes')}>
              Yes, show the saved answer
            </button>
            <button type="button" className={SIDE_BUTTON} onClick={() => onChoose('no')}>
              No, my question is different
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="font-bold">{say('There is no saved answer to this question on this device. No answer was guessed.')}</p>
          <p className="rounded-xl border border-neutral-200 bg-white p-3">“{question}”</p>
          <p className="text-xs" data-testid="offline-kept">
            {kept === 'device'
              ? say('Your question is kept on this device. Once you are online again, one tap sends it.')
              : kept === 'private'
                ? say('Your question is not saved, because it seems to contain a phone number, NIN or voter card number. Keep this page open to send it later.')
                : say('Your question cannot be saved on this device. Keep this page open to send it later.')}
          </p>
          <div className="flex flex-wrap gap-2">
            {!explained && (
              <button type="button" className={MAIN_BUTTON} disabled={!isOnline} onClick={() => onAsk(question)}>
                <Send className="h-4 w-4" aria-hidden="true" />
                {isOnline ? 'Send my question now' : 'Send when you are back online'}
              </button>
            )}
            <button type="button" className={SIDE_BUTTON} onClick={onOpenPastQuestions}>
              <History className="h-4 w-4" aria-hidden="true" />
              My past questions
            </button>
          </div>
        </>
      )}
    </div>
  );
};

/** The newer answer has taken the place of the saved one that the person was reading. */
export interface NewerAnswer {
  savedAt: string;
  change: 'facts' | 'words' | 'same' | 'gone';
}

export const ChangeNote: React.FC<{ newer: NewerAnswer }> = ({ newer: { savedAt, change } }) => {
  const say = useSay();
  const warns = change === 'facts' || change === 'gone';
  return (
    <p
      role="status"
      data-testid="change-note"
      className={`rounded-xl border px-4 py-3 text-sm ${warns ? 'border-amber-300 bg-amber-50 text-amber-950 font-semibold' : 'border-emerald-200 bg-emerald-50 text-emerald-950'}`}
    >
      {change === 'facts'
        ? say('The answer has changed. Please use this new one.')
        : change === 'gone'
          ? say('The answer has changed: the approved sources no longer give the saved one. Please do not use it.')
          : change === 'words'
            ? say('The answer has changed in its wording. Its dates and numbers are the same.')
            : say('This is the newest answer. It has not changed.')}{' '}
      <span className="font-normal">The saved one was from {sayDate(savedAt)}.</span>
    </p>
  );
};

/** One line below an answer: whether it was saved on this device, and if not, why. */
export const SaveNote: React.FC<{ question: string | null; onOpenPastQuestions: () => void }> = ({ question, onOpenPastQuestions }) => {
  const say = useSay();
  useSyncExternalStore(savedAnswers.subscribe, savedAnswers.version);
  const last = savedAnswers.lastKept();
  if (!last || last.question !== question || last.kept === 'off' || last.kept === 'no-answer') return null;
  return (
    <p className="text-xs text-neutral-700" data-testid="save-note">
      {last.kept === 'device' ? (
        <>
          {say('Saved on this device, so you can also read it offline.')}{' '}
          <button type="button" onClick={onOpenPastQuestions} className="font-semibold text-emerald-800 underline cursor-pointer">
            My past questions
          </button>
        </>
      ) : last.kept === 'page' ? (
        say('Your browser did not allow saving. You can read this answer until you close the page.')
      ) : last.kept === 'private' ? (
        say('This was not saved, because it seems to contain a phone number, NIN or voter card number.')
      ) : (
        say('This answer was not saved, because its date may be out of date. Please check INEC.')
      )}
    </p>
  );
};

/** Online again: the newest question without an answer can be sent with one tap. */
export const WaitingNotice: React.FC<{ onAsk: (question: string) => void; onOpenPastQuestions: () => void }> = ({ onAsk, onOpenPastQuestions }) => {
  const say = useSay();
  const { waiting } = useSavedAnswers();
  const [hidden, setHidden] = useState<string | null>(null);
  const first = waiting[0];
  if (!first || hidden === first.key) return null;
  return (
    <div role="status" data-testid="waiting-question" className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-950 space-y-2">
      <p>
        {first.reason === 'changed'
          ? say('A saved answer was removed, because it may be wrong now. You can ask again:')
          : say('You have a question without an answer:')}{' '}
        <strong>“{first.question}”</strong>
      </p>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => onAsk(first.question)} className={MAIN_BUTTON}>
          <Send className="h-4 w-4" aria-hidden="true" />
          Send my question now
        </button>
        {waiting.length > 1 && (
          <button type="button" onClick={onOpenPastQuestions} className={SIDE_BUTTON}>
            See all {waiting.length}
          </button>
        )}
        <button type="button" onClick={() => setHidden(first.key)} className={SIDE_BUTTON}>
          Not now
        </button>
      </div>
    </div>
  );
};
