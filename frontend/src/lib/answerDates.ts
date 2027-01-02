/**
 * Dates in a saved answer, so that an old answer does not mislead. An answer always holds
 * its English text, as checked against the source, so only English dates are read.
 */
const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
const MONTH = `(${MONTHS.map((name) => `${name}|${name.slice(0, 3)}`).join('|')}|sept)\\.?`;
const YEAR = '(?:,?\\s*(?:of\\s+)?(20\\d{2}))?';
const FORMS: Array<{ re: RegExp; read: (m: RegExpMatchArray) => [string | undefined, number, number] }> = [
  { re: /\b(20\d{2})-(\d{2})-(\d{2})\b/g, read: (m) => [m[1], Number(m[2]), Number(m[3])] },
  { re: /\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})\b/g, read: (m) => [m[3], Number(m[2]), Number(m[1])] },
  { re: new RegExp(`\\b(\\d{1,2})(?:st|nd|rd|th)?\\s+(?:day\\s+)?(?:of\\s+)?${MONTH}${YEAR}(?!\\w)`, 'gi'), read: (m) => [m[3], monthOf(m[2]), Number(m[1])] },
  { re: new RegExp(`\\b${MONTH}\\s+(\\d{1,2})(?:st|nd|rd|th)?(?!\\d)${YEAR}(?!\\w)`, 'gi'), read: (m) => [m[3], monthOf(m[1]), Number(m[2])] },
  // "ends in January 2027", "until the end of December 2026": the last day of that month.
  { re: new RegExp(`\\b(?:in|until|by|before|end of)\\s+${MONTH}\\s+(20\\d{2})\\b`, 'gi'), read: (m) => [m[2], monthOf(m[1]), 0] },
];

const monthOf = (name: string) => MONTHS.findIndex((month) => month.startsWith(name.toLowerCase().slice(0, 3))) + 1;
const iso = (year: number, month: number, day: number) => new Date(Date.UTC(year, month - 1, day)).toISOString().slice(0, 10);

/** Days in the text as "2027-01-07". A day without a year is the one nearest to `near`. */
export function daysIn(text: string, near: Date = new Date()): string[] {
  const found = new Set<string>();
  for (const { re, read } of FORMS) {
    for (const match of text.matchAll(re)) {
      const [year, month, day] = read(match);
      if (month < 1 || month > 12 || day > 31) continue;
      if (!year && /\b(?:may|march|mar)\b/.test(match[0])) continue; // "you may 5" is not a day
      if (day === 0) {
        found.add(iso(Number(year), month + 1, 0));
        continue;
      }
      const years = year ? [Number(year)] : [-1, 0, 1].map((step) => near.getUTCFullYear() + step);
      const distance = (y: number) => Math.abs(Date.UTC(y, month - 1, day) - near.getTime());
      const days = iso(years.reduce((a, b) => (distance(b) < distance(a) ? b : a)), month, day);
      if (Number(days.slice(8)) === day) found.add(days); // no 31 February
    }
  }
  return [...found].sort();
}

const LAST_DAY =
  /\b(until|till|by|before|deadline|last (?:day|date)|final (?:day|date)|end(?:s|ed|ing)?|clos(?:e|es|ed|ing)|expir(?:e|es|ed|y)|no[t]? later than|latest|extend(?:s|ed)?|extension|up to|through|from\b.*\bto|between)\b/i;
const EVENT = /\b(elections?|polls?|voting|vote|hold|held|holds|take place|takes place|start(?:s|ing)?|begin(?:s|ning)?|open(?:s|ing)?)\b/i;

/** Today in Nigeria, whatever the phone's time zone is. */
export const todayInNigeria = (now: Date = new Date()) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now);

export const sayDay = (day: string) =>
  new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(`${day}T00:00:00Z`));

export const sayDate = (isoTime: string) =>
  new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(isoTime));

const sentences = (text: string) => text.split(/(?<=[.!?])\s+(?=[A-Z0-9“"])/);

export const hasDay = (texts: string[], savedAt: string) => texts.some((text) => daysIn(text, new Date(savedAt)).length > 0);

/**
 * The days in an answer that are over: last days first ("until 7 January 2027"), and days
 * on which something was to happen. In "from 31 December to 7 January" only the later counts.
 */
export function daysThatPassed(texts: string[], savedAt: string, now: Date = new Date()): { lastDay: string | null; day: string | null } {
  const today = todayInNigeria(now);
  const over = { lastDay: [] as string[], day: [] as string[] };
  for (const sentence of texts.flatMap(sentences)) {
    const latest = daysIn(sentence, new Date(savedAt)).at(-1);
    if (!latest || latest >= today) continue;
    if (LAST_DAY.test(sentence)) over.lastDay.push(latest);
    else if (EVENT.test(sentence)) over.day.push(latest);
  }
  return { lastDay: over.lastDay.sort().at(-1) ?? null, day: over.day.sort().at(-1) ?? null };
}

const VOTER_CARD =
  /\bpvcs?\b|voter'?s?'? cards?|permanent voter|\bcollect|katin zabe|katin zaben|katunan zabe|kaadi idibo|kaadi oludibo|kaadi ntuli|kaadi vootu|kaadi votu/i;
const OLD_LAST_DAY = '2026-12-31';
const NEW_LAST_DAY = '2027-01-07';
const plain = (text: string) =>
  text.normalize('NFD').replace(/\p{M}/gu, '').replace(/ɓ/gi, 'b').replace(/ɗ/gi, 'd').replace(/ƙ/gi, 'k').replace(/[‘’]/g, "'");

/**
 * INEC extended the collection of voter cards from 31 December 2026 to 7 January 2027. An
 * answer about it that gives only the old day is wrong, and is never kept.
 */
export function givesOldCollectionDay(question: string, texts: string[]): boolean {
  const all = [question, ...texts].map(plain);
  if (!all.some((text) => VOTER_CARD.test(text))) return false;
  const near = new Date('2026-12-31T12:00:00Z');
  const days = all.slice(1).flatMap((text) => daysIn(text, near));
  const named = all.slice(1).some((text) => /\bend of (?:the year|december|2026)\b/i.test(text));
  return (days.includes(OLD_LAST_DAY) || named) && !days.includes(NEW_LAST_DAY);
}
