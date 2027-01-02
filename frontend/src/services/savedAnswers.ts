/**
 * The person's own questions and answers, kept on their device only, so that they can be read
 * without the internet. Nothing here is ever sent to InfoTrust, except a question that the
 * person asks, or one whose saved answer has to be brought up to date (see savedAnswersUpkeep.ts).
 *
 * What is kept: the latest 50 answers that came from approved sources. Never errors, questions
 * back, anything that looks like a phone number, NIN or voter card number, or an answer that
 * gives the old last day for collecting voter cards. A number that stands in the official page
 * behind the answer, such as INEC's own line, is allowed, unless the person typed it.
 *
 * When the browser does not let the site save (blocked or full), the list still works until
 * the page is closed, and the page says so.
 */
import type { AnswerLabels, CommonAnswer, QAAnswerSource, QAResponse, StringOrPlainText } from '../types/api';
import { answerStore, type AnswerStore } from './offlineCache.ts';
import { safeStorage } from '../lib/safeStorage.ts';
import { daysIn, givesOldCollectionDay, hasDay } from '../lib/answerDates.ts';
import { looksPrivate, withoutNumbers } from '../lib/privateNumbers.ts';
import { findQuestion, questionKey, type Match } from '../lib/questionMatch.ts';

export const MAX_ANSWERS = 50;
const MAX_WAITING = 20;

export interface SavedStatement {
  /** In the language of the question. */
  text: string;
  /** The English text that was checked against the source. */
  english: string;
  sourceIds: string[];
  outdated: boolean;
}

export type SavedSource = Pick<
  QAAnswerSource,
  'evidence_id' | 'kind' | 'publisher' | 'url' | 'published_at' | 'retrieved_at' | 'superseded' | 'version_number'
>;

export interface SavedAnswer {
  key: string;
  question: string;
  /** Other wordings that this answers: how it was understood, or how a common question is asked. */
  wordings: string[];
  language: string;
  headline: string;
  partial: boolean;
  statements: SavedStatement[];
  sources: SavedSource[];
  caveats: string[];
  /** For a translated answer: the fixed wording around it, in its language. */
  local?: { headline: string; caveats: string[]; labels: AnswerLabels | null };
  savedAt: string;
  /** When the sources were last found unchanged. */
  checkedAt: string;
  /** One of InfoTrust's common answers, not a question of this person. */
  common?: boolean;
  recordingUrl?: string | null;
}

/** What an answer's card shows, whether the answer has just arrived or was saved. */
export type AnswerContent = Pick<SavedAnswer, 'language' | 'headline' | 'partial' | 'statements' | 'sources' | 'caveats' | 'local'>;

/** The main text is in Pidgin, Hausa, Yoruba or Igbo. The server translates a whole answer, or nothing of it. */
export const isTranslated = ({ language, statements }: Pick<AnswerContent, 'language' | 'statements'>) =>
  language !== 'en' && statements.some((statement) => statement.text !== statement.english);

export interface WaitingQuestion {
  key: string;
  question: string;
  askedAt: string;
  /** "changed": there was an answer, but it was removed because it may be wrong now. */
  reason: 'no-answer' | 'changed';
}

/** What became of an answer: on the device, only until the page closes, or not saved at all. */
export type Kept = 'device' | 'page' | 'off' | 'private' | 'old-date' | 'no-answer';

const textOf = (value: StringOrPlainText | null | undefined) => (typeof value === 'string' ? value : (value?.text ?? ''));
export const englishTexts = (answer: Pick<SavedAnswer, 'statements'>) => answer.statements.map((statement) => statement.english);
export const containsDay = (answer: SavedAnswer) => hasDay(englishTexts(answer), answer.savedAt);

const listeners = new Set<() => void>();
let changes = 0;
function changed() {
  changes += 1;
  listeners.forEach((listener) => listener());
}

/** What could not be written, kept until the page is closed. */
const onPage = new Map<AnswerStore, Map<string, unknown>>();
const pageOf = (store: AnswerStore) => onPage.get(store) ?? onPage.set(store, new Map()).get(store)!;

async function put<T extends { key: string }>(store: AnswerStore, entry: T): Promise<'device' | 'page'> {
  const written = await answerStore.put(store, entry.key, entry);
  if (written) pageOf(store).delete(entry.key);
  else pageOf(store).set(entry.key, entry);
  return written ? 'device' : 'page';
}

async function all<T extends { key: string }>(store: AnswerStore): Promise<T[]> {
  const page = pageOf(store) as Map<string, T>;
  const saved = (await answerStore.all<T>(store)) ?? [];
  return [...saved.filter((entry) => !page.has(entry.key)), ...page.values()];
}

async function remove(store: AnswerStore, key: string): Promise<boolean> {
  pageOf(store).delete(key);
  return answerStore.remove(store, key);
}

const SWITCH = 'infotrust:save-my-questions';
let savingHere: boolean | null = null; // the switch, when it cannot be stored

/** Stored in two places; "off" in either of them means off. */
async function savingStored(): Promise<boolean> {
  return (await answerStore.get<boolean>('settings', 'save')) !== false && safeStorage.get(SWITCH) !== 'off';
}

const savingOn = async () => savingHere ?? (await savingStored());

const isAnswer = (response: QAResponse) =>
  ['answered', 'partially_answered'].includes(response.outcome) && Boolean(response.statements?.length);

/** False for a question back and for "the service is down": they say nothing about an older answer. */
export const saysSomethingNew = (response: QAResponse) =>
  !['needs_clarification', 'clarification_needed', 'unavailable'].includes(response.outcome);

const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const facts = (text: string, near: Date) =>
  JSON.stringify([
    [...new Set(daysIn(text, near))].sort(),
    [...new Set(text.match(/\d+(?::\d+)?/g)?.filter((number) => !/^20\d\d$/.test(number)))].sort(),
    (text.match(/\b(?:not?|never|nobody|cannot|can't|without)\b/gi) ?? []).length,
  ]);

/**
 * How a new answer differs from the saved one that the person has just read: in its dates,
 * numbers or a "not"; only in its words; not at all; or there is no answer any more.
 */
export function changeSince(saved: SavedAnswer, response: QAResponse): 'facts' | 'words' | 'same' | 'gone' {
  if (!isAnswer(response)) return 'gone';
  const before = englishTexts(saved).join(' ');
  const after = response.statements!.map((statement) => textOf(statement.text)).join(' ');
  if (plain(before) === plain(after)) return 'same';
  const near = new Date(saved.savedAt);
  return facts(before, near) === facts(after, near) ? 'words' : 'facts';
}

export function answerContent(response: QAResponse): AnswerContent {
  const content: AnswerContent = {
    language: response.original_language,
    headline: textOf(response.headline),
    partial: response.outcome === 'partially_answered',
    statements: (response.statements ?? []).map((statement) => ({
      text: textOf(statement.translation) || textOf(statement.text),
      english: textOf(statement.text),
      sourceIds: statement.source_ids ?? [],
      outdated: Boolean(statement.outdated),
    })),
    sources: (response.sources ?? []).map(({ evidence_id, kind, publisher, url, published_at, retrieved_at, superseded, version_number }) => ({
      evidence_id, kind, publisher, url, published_at, retrieved_at, superseded, version_number,
    })),
    caveats: (response.caveats ?? []).map((caveat) => textOf(caveat.text)),
  };
  if (!isTranslated(content)) return content;
  const { headline, caveats, labels } = response.local ?? {};
  return { ...content, local: { headline: headline ?? '', caveats: content.caveats.map((caveat, i) => caveats?.[i] ?? caveat), labels: labels ?? null } };
}

/**
 * Turns an answer into what may be kept of it, or says why it may not. `typed`: what the person
 * has asked before in this conversation; a number in it is theirs, also when a page has it too.
 */
export function toSaved(question: string, response: QAResponse, now: Date, typed: readonly string[] = []): SavedAnswer | 'private' | 'old-date' | 'no-answer' {
  if (!isAnswer(response)) return 'no-answer';
  const answer: SavedAnswer = {
    key: questionKey(question),
    question: question.trim(),
    wordings: response.understood_as ? [response.understood_as] : [],
    ...answerContent(response),
    savedAt: now.toISOString(),
    checkedAt: now.toISOString(),
  };
  const asked = [answer.question, ...answer.wordings];
  const official = response.statements!.flatMap((statement) => statement.source_numbers ?? [])
    .filter((digits) => ![...asked, ...typed].some((text) => withoutNumbers(text, [digits]) !== text.normalize('NFKC')));
  const answered = [answer.headline, ...answer.caveats, ...answer.statements.flatMap((s) => [s.text, s.english])];
  if (!answer.key || [...asked, ...answered.map((text) => withoutNumbers(text, official))].some(looksPrivate)) return 'private';
  return isOld(answer) ? 'old-date' : answer;
}

const isOld = (answer: SavedAnswer) =>
  givesOldCollectionDay([answer.question, ...answer.wordings].join(' '), [answer.headline, ...answer.statements.flatMap((s) => [s.english, s.text])]);

let lastKept: { question: string; kept: Kept } | null = null;

/** False when the person deleted the question while its answer was being brought up to date. */
const stillWanted = async (key: string) =>
  [...(await all<SavedAnswer>('answers')), ...(await all<WaitingQuestion>('waiting'))].some((entry) => entry.key === key);

/** `update`: a new answer to a question that is already saved, whatever the switch says. */
async function keep(question: string, response: QAResponse, update = false, typed: readonly string[] = []): Promise<Kept> {
  const answer = toSaved(question, response, new Date(), typed);
  let kept: Kept;
  if (typeof answer === 'string') {
    kept = answer;
    // An earlier answer to the same question is now known to be out of date, or has lost its source.
    if (answer === 'old-date' || (answer === 'no-answer' && saysSomethingNew(response))) await remove('answers', questionKey(question));
  } else if (update ? !(await stillWanted(answer.key)) : !(await savingOn())) {
    kept = 'off';
  } else {
    kept = await put('answers', answer);
    await remove('waiting', answer.key);
    for (const old of (await list()).slice(MAX_ANSWERS)) await remove('answers', old.key);
  }
  if (!update) lastKept = { question, kept };
  changed();
  return kept;
}

/** Saved answers, newest first. An answer with the old last day for voter cards is removed here. */
async function list(): Promise<SavedAnswer[]> {
  const answers = await all<SavedAnswer>('answers');
  const good: SavedAnswer[] = [];
  for (const answer of answers) {
    if (isOld(answer)) await replaceByQuestion(answer);
    else good.push(answer);
  }
  return good.sort((a, b) => b.savedAt.localeCompare(a.savedAt));
}

/** Removes an answer that may be wrong now, and keeps its question so that it can be asked again. */
async function replaceByQuestion(answer: SavedAnswer): Promise<void> {
  await remove('answers', answer.key);
  await wait(answer.question, 'changed');
}

async function common(): Promise<SavedAnswer[]> {
  return (await all<SavedAnswer>('common')).filter((answer) => !isOld(answer));
}

/** Replaces the common answers by the list that the server gives now. */
async function keepCommon(answers: CommonAnswer[]): Promise<void> {
  const now = new Date().toISOString();
  await answerStore.clear('common');
  pageOf('common').clear();
  for (const item of answers) {
    await put<SavedAnswer>('common', {
      key: `common:${item.id}`, question: item.questions[0], wordings: item.questions.slice(1), language: item.language,
      headline: '', partial: false, caveats: [], sources: item.sources, savedAt: now, checkedAt: now, common: true,
      statements: [{ text: item.text, english: item.english, sourceIds: item.sources.map((s) => s.evidence_id), outdated: false }],
      recordingUrl: item.recording_url,
      ...(item.labels ? { local: { headline: '', caveats: [], labels: item.labels } } : {}),
    });
  }
  changed();
}

/** The person's own answers come first; "same" always wins over "similar". */
async function find(question: string): Promise<Match<SavedAnswer> | null> {
  const answers = [...(await list()), ...(await common())];
  return findQuestion(question, answers, (answer) => [answer.question, ...answer.wordings]);
}

async function wait(question: string, reason: WaitingQuestion['reason'] = 'no-answer'): Promise<Kept> {
  const key = questionKey(question);
  if (!key) return 'no-answer';
  let kept: Kept;
  const entry: WaitingQuestion = { key, question: question.trim(), askedAt: new Date().toISOString(), reason };
  if (looksPrivate(question)) kept = 'private';
  else if (reason === 'no-answer' && !(await savingOn())) kept = 'off';
  else {
    kept = await put('waiting', entry);
    for (const old of (await waiting()).slice(MAX_WAITING)) await remove('waiting', old.key);
  }
  changed();
  return kept;
}

async function waiting(): Promise<WaitingQuestion[]> {
  return (await all<WaitingQuestion>('waiting')).sort((a, b) => b.askedAt.localeCompare(a.askedAt));
}

async function stopWaiting(question: string): Promise<void> {
  await remove('waiting', questionKey(question));
  changed();
}

/** Deletes every question and answer of this person. True when nothing is left. */
async function deleteAll(): Promise<boolean> {
  for (const store of ['answers', 'waiting'] as const) {
    pageOf(store).clear();
    await answerStore.clear(store);
  }
  lastKept = null;
  changed();
  const left = [...((await answerStore.all('answers')) ?? []), ...((await answerStore.all('waiting')) ?? [])];
  return left.length === 0;
}

/** False when the choice holds only until the page is closed. */
async function setSaving(on: boolean): Promise<boolean> {
  savingHere = on;
  await answerStore.put('settings', 'save', on);
  safeStorage.set(SWITCH, on ? 'on' : 'off');
  const stored = safeStorage.get(SWITCH) !== null && (await savingStored()) === on;
  if (stored) savingHere = null;
  changed();
  return stored;
}

export const savedAnswers = {
  keep, list, common, keepCommon, find, wait, waiting, stopWaiting, deleteAll, savingOn, setSaving,
  forget: replaceByQuestion,
  markChecked: (answer: SavedAnswer, at: Date) => put('answers', { ...answer, checkedAt: at.toISOString() }),
  /** True when something could not be written and is lost when the page closes. */
  onlyOnPage: () => [...onPage.values()].some((entries) => entries.size > 0),
  /** What became of the last answer, for the line below it. */
  lastKept: () => lastKept,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
  version: () => changes,
};
