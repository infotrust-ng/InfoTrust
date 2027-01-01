/**
 * Keeps saved answers honest whenever the device is online again.
 *
 * 1. The common answers are replaced by the server's present list.
 * 2. Only the numbers of the sources are sent. An answer whose source was withdrawn or
 *    replaced is removed at once; its question is kept, so that it can be asked again.
 * 3. An answer with a date is asked again if InfoTrust's approved sources have changed since
 *    it was saved, or if nobody has looked for a week. Asking uses the AI services, which are
 *    limited, so at most five questions are asked each time, the newest first.
 */
import type { CommonAnswer, QAResponse, SavedSourcesCheck } from '../types/api';
import { containsDay, savedAnswers, type SavedAnswer } from './savedAnswers.ts';

export const MAX_ASKED = 5;
const HOUR = 3_600_000;
const WEEK = 7 * 24 * HOUR;
const MARGIN = 5 * 60_000;

export interface UpkeepApi {
  common(): Promise<CommonAnswer[]>;
  check(evidenceIds: string[]): Promise<SavedSourcesCheck>;
  ask(question: string): Promise<QAResponse>;
}

const statusOf = (err: unknown) => (err as { statusCode?: number } | null)?.statusCode;

async function run(api: UpkeepApi, now: () => number): Promise<void> {
  try {
    await savedAnswers.keepCommon(await api.common());
  } catch (err) {
    if (statusOf(err) !== 404) return; // not reachable after all: change nothing
  }

  const answers = await savedAnswers.list();
  if (!answers.length) return;
  let check: SavedSourcesCheck | null = null;
  try {
    // A source that was already marked as replaced belongs to an answer about the past.
    const ids = answers.flatMap((answer) => answer.sources.filter((source) => !source.superseded).map((source) => source.evidence_id));
    check = await api.check([...new Set(ids)].slice(0, 500));
  } catch (err) {
    if (statusOf(err) !== 404) return; // an older server does not know this check
  }

  const gone = new Set(check?.gone);
  const lead = check ? Date.parse(check.now) - now() : 0; // how far the server's clock is ahead
  const again: SavedAnswer[] = [];
  for (const answer of answers) {
    if (answer.sources.some((source) => !source.superseded && gone.has(source.evidence_id))) {
      await savedAnswers.forget(answer);
      if (containsDay(answer)) again.push(answer);
      continue;
    }
    const age = now() - Date.parse(answer.checkedAt);
    const old = check
      ? age > WEEK || (check.changed_at !== null && Date.parse(check.changed_at) > Date.parse(answer.checkedAt) + lead - MARGIN)
      : age > 24 * HOUR;
    if (containsDay(answer) && old) again.push(answer);
    else if (check && !old) await savedAnswers.markChecked(answer, new Date(now()));
  }

  for (const answer of again.slice(0, MAX_ASKED)) {
    let response: QAResponse;
    try {
      response = await api.ask(answer.question);
    } catch {
      return; // busy or offline again: the rest waits for the next time
    }
    if (['answered', 'partially_answered'].includes(response.outcome)) await savedAnswers.keep(answer.question, response, true);
    // A question back, or "the service is down", says nothing about the old answer.
    else if (!['needs_clarification', 'clarification_needed', 'unavailable'].includes(response.outcome)) await savedAnswers.forget(answer);
  }
}

let running: Promise<void> | null = null;

/** One run at a time, also when InfoTrust is open in several tabs. Never throws. */
export function bringUpToDate(api: UpkeepApi, now: () => number = Date.now): Promise<void> {
  running ??= (async () => {
    try {
      const locks = typeof navigator === 'undefined' ? undefined : navigator.locks;
      if (locks) await locks.request('infotrust-saved-answers', { ifAvailable: true }, (lock) => (lock ? run(api, now) : undefined));
      else await run(api, now);
    } catch {
      // Storage or the connection failed: what is saved stays as it is, with its date.
    } finally {
      running = null;
    }
  })();
  return running;
}
