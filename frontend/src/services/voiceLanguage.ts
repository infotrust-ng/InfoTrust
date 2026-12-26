/** Which language a voice turn is in: asked for by the person, or heard. UI-free. */
import type { QALanguage } from '../types/api';

export const LANGUAGE_NAMES: Record<QALanguage, string> = {
  en: 'English',
  pcm: 'Pidgin',
  ha: 'Hausa',
  yo: 'Yorùbá',
  ig: 'Igbo',
};
export const LANGUAGES = Object.keys(LANGUAGE_NAMES) as QALanguage[];

export const asLanguage = (code: unknown): QALanguage | null =>
  LANGUAGES.includes(code as QALanguage) ? (code as QALanguage) : null;

/** Lower case, without tone marks, hooks or punctuation, so "Yorùbá." and "yoruba" are the same. */
export const plainWords = (text: string): string =>
  text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[ɗɓƙƴ]/g, (letter) => ({ ɗ: 'd', ɓ: 'b', ƙ: 'k', ƴ: 'y' })[letter]!)
    .replace(/[’‘ʼ]/g, "'")
    .replace(/[^\p{L}' ]+/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();

// The languages by the names people use, and as transcription often spells them.
const NAMES: Record<string, QALanguage> = {
  english: 'en', turanci: 'en', bekee: 'en', oyinbo: 'en', geesi: 'en',
  pidgin: 'pcm', pidgeon: 'pcm', pigeon: 'pcm', pidgen: 'pcm', pijin: 'pcm', broken: 'pcm', naija: 'pcm',
  hausa: 'ha', housa: 'ha', hawsa: 'ha', haussa: 'ha', hausanci: 'ha',
  yoruba: 'yo', yuroba: 'yo', euroba: 'yo', yarbanci: 'yo',
  igbo: 'ig', ibo: 'ig', ebo: 'ig', inyamuranci: 'ig',
};
// Words that ask for speech in a language. One of these must be there, unless the
// language name stands alone. Pidgin, Hausa, Yoruba and Igbo need native review.
export const SPEAKING = new Set(
  ('speak speaking talk use answer reply respond switch change continue tell explain say yarn prefer want wan like '
    + 'yi magana amsa koma so soro so fun da dahun lo sun suo asu zaa kwuo gwa').split(' ')
);
// Words that may stand around them without making it a question about something else.
const AROUND = new Set(
  ('i i\'d i\'ll would like me to in into the let\'s let us we make can could you please abeg now only instead back with for '
    + 'language am my it oya ok okay hey hello sorry actually no wait stop just '
    + 'mu ka ki ku ina son da a cikin min mini don allah yanzu harshen '
    + 'e je ka ni ede fun mi jowo ejowo mo fe ki o '
    + 'anyi n na biko asusu m choro ugbu a').split(' ')
);
const NOT = /\b(?:not|don't|dont|never|stop speaking|stop talking|no (?:speak|talk|use)|kada|kar|maa? so|asula|akwula)\b/;

export interface LanguageRequest {
  language: QALanguage;
  /** What else was said: "Speak Hausa. When is the election?" → the question. */
  rest: string;
}

/** The language that this one word names, as people or a transcript may spell it. */
export const languageNamed = (word: string): QALanguage | null => (Object.hasOwn(NAMES, word) ? NAMES[word] : null);

/** The language a whole short phrase asks for, or null. */
function requested(phrase: string): QALanguage | null {
  const said = plainWords(phrase);
  if (!said || NOT.test(said)) return null;
  const words = said.split(' ').flatMap((word) => word.split("'").length > 1 && word.startsWith("n'") ? [word.slice(2)] : [word]);
  const named = [...new Set(words.filter((word) => Object.hasOwn(NAMES, word)))];
  // "Pidgin English" and "broken English" are one language.
  const names = named.length === 2 && named.includes('english') ? named.filter((word) => word !== 'english') : named;
  if (names.length !== 1) return null;
  const others = words.filter((word) => !named.includes(word));
  if (!others.every((word) => SPEAKING.has(word) || AROUND.has(word))) return null;
  return NAMES[names[0]];
}

/**
 * "Yoruba", "Speak Hausa please", "Make we talk Pidgin", "Mu yi magana da Hausa" → the
 * language. A question about a language, or "don't speak Hausa", is not a request.
 */
export function languageRequest(text: string): LanguageRequest | null {
  const whole = requested(text);
  if (whole) return { language: whole, rest: '' };
  // A sentence of its own, before or after the question.
  const sentences = text.split(/(?<=[.?!;:])\s+/).filter((part) => plainWords(part));
  if (sentences.length > 1) {
    const at = sentences.findIndex((part) => requested(part) !== null);
    if (at >= 0) {
      return { language: requested(sentences[at])!, rest: sentences.filter((_, i) => i !== at).join(' ').trim() };
    }
  }
  // Or run together: "speak Hausa when is the election".
  const words = text.trim().split(/\s+/);
  for (let end = Math.min(words.length - 2, 9); end >= 2; end -= 1) {
    const start = words.slice(0, end);
    if (!Object.hasOwn(NAMES, plainWords(start[end - 1]))) continue;
    const language = requested(start.join(' '));
    if (language && plainWords(start.join(' ')).split(' ').some((word) => SPEAKING.has(word))) {
      return { language, rest: words.slice(end).join(' ').replace(/^(?:and|then|,)\s+/i, '') };
    }
  }
  return null;
}

/**
 * The language to answer in. A clear sentence in another language switches; names, places,
 * numbers and a few unclear words stay in the language the conversation is already in.
 * `clear` comes with the transcript; an older API does not send it.
 */
export function turnLanguage(
  text: string,
  heard: QALanguage | null,
  clear: boolean | null | undefined,
  current: QALanguage | null
): QALanguage | null {
  // Pidgin is reported only when its own words were heard, however short.
  const sure = clear ?? (heard === 'pcm' || text.split(/\s+/).filter(Boolean).length > 3);
  if (heard && sure) return heard;
  return current ?? (heard ? 'en' : null);
}
