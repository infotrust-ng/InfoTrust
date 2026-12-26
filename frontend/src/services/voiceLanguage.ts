/** Which language a voice turn is in: chosen by the person, or heard. UI-free. */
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

/** Lower case, without tone marks or punctuation, so "Yorùbá." and "yoruba" are the same. */
export const plainWords = (text: string): string =>
  text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/[^\p{L}' ]+/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();

const NAMES: Record<string, QALanguage> = {
  english: 'en', turanci: 'en', bekee: 'en', oyinbo: 'en', geesi: 'en',
  pidgin: 'pcm', 'pidgin english': 'pcm', broken: 'pcm', naija: 'pcm',
  hausa: 'ha',
  yoruba: 'yo', yarbanci: 'yo',
  igbo: 'ig', ibo: 'ig',
};
const ASKING = /^(?:(?:i want|i would like|i'd like|i prefer|i wan|make we|let's|let us|please|abeg|can we|can you|speak|use|talk|to|in|for)\s+)*/;

/** "Yoruba", "Speak Hausa please" → the language; anything longer is a question. */
export function languageRequest(text: string): QALanguage | null {
  const said = plainWords(text).replace(ASKING, '').replace(/(?: language)?(?: please| abeg)?$/, '');
  return Object.hasOwn(NAMES, said) ? NAMES[said] : null;
}

/**
 * The language to answer in. Two or three words ("Lagos", "in Kano") are too little to
 * tell a language by, so they stay in the language the conversation is already in.
 */
export function turnLanguage(
  text: string,
  chosen: QALanguage | null,
  heard: QALanguage | null,
  previous: QALanguage | null
): QALanguage | null {
  if (chosen) return chosen;
  // Pidgin is reported only when its own words were heard, however short.
  if (previous && heard !== 'pcm' && text.split(/\s+/).filter(Boolean).length <= 3) return previous;
  return heard;
}
