import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { defaultApiClient } from '../services/api';
import { savedAnswers, type SavedAnswer, type WaitingQuestion } from '../services/savedAnswers';
import { bringUpToDate } from '../services/savedAnswersUpkeep';

interface Saved {
  answers: SavedAnswer[];
  waiting: WaitingQuestion[];
  common: SavedAnswer[];
  saving: boolean;
}

/** What is saved on this device. `readAgain` also picks up changes made in another tab. */
export function useSavedAnswers(readAgain?: unknown): Saved {
  const version = useSyncExternalStore(savedAnswers.subscribe, savedAnswers.version);
  const [saved, setSaved] = useState<Saved>({ answers: [], waiting: [], common: [], saving: true });
  useEffect(() => {
    let live = true;
    void (async () => {
      const answers = await savedAnswers.list();
      const [waiting, common, saving] = await Promise.all([savedAnswers.waiting(), savedAnswers.common(), savedAnswers.savingOn()]);
      if (live) setSaved({ answers, waiting, common, saving });
    })();
    return () => {
      live = false;
    };
  }, [version, readAgain]);
  return saved;
}

const WAIT_MS = 3_000; // the page itself comes first
const GAP_MS = 60_000; // a connection that comes and goes does not ask each time

/** Checks the saved answers when InfoTrust opens online, and each time the connection returns. */
export function useSavedAnswersUpkeep(isOnline: boolean) {
  const last = useRef(-Infinity);
  useEffect(() => {
    if (!isOnline) return;
    const timer = window.setTimeout(() => {
      last.current = performance.now();
      void bringUpToDate({
        common: async () => (await defaultApiClient.getCommonAnswers()).data.answers,
        check: async (ids) => (await defaultApiClient.checkSavedSources(ids)).data,
        ask: async (text) => (await defaultApiClient.askQa({ text, entered_by: 'keyboard' })).data,
      });
    }, Math.max(WAIT_MS, last.current + GAP_MS - performance.now()));
    return () => window.clearTimeout(timer);
  }, [isOnline]);
}
