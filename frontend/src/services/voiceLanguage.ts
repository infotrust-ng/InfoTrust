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
const SPEAKING = new Set(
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

/** The languages that a text names, once each. */
export const languagesNamed = (text: string): QALanguage[] =>
  [...new Set(plainWords(text).split(' ').filter((word) => Object.hasOwn(NAMES, word)).map((word) => NAMES[word]))];

/** Whether a text asks for speech, and not only names a language: "speak", "talk". */
export const asksToSpeak = (text: string): boolean => plainWords(text).split(' ').some((word) => SPEAKING.has(word));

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

/** How many letters differ between two words. */
function lettersApart(a: string, b: string): number {
  let row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i += 1) {
    const next = [i];
    for (let k = 1; k <= b.length; k += 1) {
      next.push(Math.min(row[k] + 1, next[k - 1] + 1, row[k - 1] + (a[i - 1] === b[k - 1] ? 0 : 1)));
    }
    row = next;
  }
  return row[b.length];
}
const almostNamed = (word: string) =>
  ['english', 'pidgin', 'hausa', 'yoruba', 'igbo'].some((name) => lettersApart(word, name) <= (name.length > 4 ? 2 : 1));

/**
 * "Speak Igo", "talk Hausa or Yoruba": a language was asked for, but not one that can be made
 * out. While they are `choosing` a language, any short phrase that names one is a request too.
 */
export function unclearRequest(text: string, choosing: boolean): boolean {
  const words = plainWords(text).split(' ').filter(Boolean);
  const named = languagesNamed(text).length;
  if (choosing && named && words.length <= 6 && !text.includes('?')) return true;
  const others = words.filter((word) => !Object.hasOwn(NAMES, word) && !SPEAKING.has(word) && !AROUND.has(word) && word !== 'or');
  return asksToSpeak(text) && others.every(almostNamed) && (named > 1 || others.length > 0);
}

// "What languages do you speak?" These also need native review.
const ASKING = new Set(
  ("what what's whats which how wetin list tell show read name wane wadanne wace wanne mene menene wo ewo kini kedu olee gini").split(' ')
);
const LANGUAGE = new Set('language languages harshe harsuna harsunan yare yaruka ede asusu'.split(' '));
const CHOICE = new Set('available options option choices choice choose pick select have get got dey one ones offer'.split(' '));
const ABOUT_THEM = new Set(
  ('many the a all are is there of in me us i we my to can could do does you your una please abeg say speak talk speaking know '
    + 'support understand use hear fit sabi other else different and '
    + 'kuke kake ku ka ki ne na da shi su ji iya yi magana akwai suke nan zan zabi '
    + 'awon ni lo le e o so wa gbo ti mo yan '
    + 'ndi di asu nwere ike unu ga ahoro m puru').split(' ')
);

/** They want to know which languages there are. "What are the options?" only while they are `choosing` one. */
export function asksWhichLanguages(text: string, choosing: boolean): boolean {
  const words = plainWords(text).split(' ').filter(Boolean);
  return words.some((word) => ASKING.has(word))
    && words.some((word) => LANGUAGE.has(word) || (choosing && CHOICE.has(word)))
    && words.every((word) => ASKING.has(word) || LANGUAGE.has(word) || CHOICE.has(word) || ABOUT_THEM.has(word));
}

/**
 * The language to answer in. A clear sentence in another language switches; names, places,
 * numbers and a few unclear words stay in the language the conversation is already in.
 * `clear` comes with the transcript; an older API does not send it. Null if nobody can tell yet.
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
  return current;
}
