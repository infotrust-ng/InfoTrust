/** Short phrases about the conversation itself, which need no search. UI-free. */
import type { QALanguage } from '../types/api';
import { plainWords } from './voiceLanguage.ts';

/**
 * `stop`: be quiet. `wait`: be quiet and let me speak. `end`: stop listening too.
 * The Pidgin, Hausa, Yoruba and Igbo phrases still need a native speaker's review.
 */
export type VoiceCommand = 'repeat' | 'stop' | 'wait' | 'end' | 'thanks';

const POLITE = "(?:please |abeg |biko |don allah |jowo |e jowo |ejo |oya |okay |ok |no )*";
const AFTER = "(?: please| abeg| biko| don allah| jowo| o| now| first| fa| there| am)*";
const phrase = (body: string) => new RegExp(`^${POLITE}(?:${body})${AFTER}$`);

const COMMANDS: Array<[VoiceCommand, RegExp]> = [
  ['repeat', phrase(
    '(?:can you |could you )?(?:repeat(?: that| it| the answer)?|say (?:that|it) again|come again)'
    + '|(?:talk|say|yarn) am again|wetin you (?:talk|say)'
    + '|(?:ka |ki )?(?:sake fada|maimaita)|(?:e )?tun (?:un )?so|kwuo ya ozo|kwughachi(?: ya)?|kwuo ozo'
  )],
  ['end', phrase(
    "stop listening|(?:okay )?(?:that's all|that is all|that be all)|goodbye|bye(?: bye)?|i'm done|i am done|i don finish"
    + '|sai an jima|o dabo|ka o di'
  )],
  ['stop', phrase(
    "stop(?: it| that| talking| stop)*|be quiet|quiet|enough|shut up|e don do|keep quiet"
    + '|ya isa|yi shiru|ka daina|daina|o to|da(?:ke| a duro)|dake|kwusi|o zuola|o zugo'
  )],
  ['wait', phrase(
    '(?:wait|hold on|hang on|one moment|one second|just a (?:moment|second|minute))(?: wait| a (?:moment|minute|second))*'
    + '|make you wait|(?:dan )?jira|dakata|(?:ka |ki )?dan dakata|(?:e )?duro|chere(?: m)?|chetu'
  )],
  ['thanks', phrase(
    '(?:great |alright )?(?:i )?(?:thanks|thank you)(?: a lot| very much| so much)?'
    + '|na ?gode(?: sosai)?|(?:e|o) se(?: gan| pupo)?|e seun|daalu(?: rinne)?|imela'
  )],
];

/** The command this whole phrase is, or null. */
export function conversationCommand(text: string): VoiceCommand | null {
  const said = plainWords(text);
  const ending = /(?: thanks| thank you)$/;
  for (const words of [said, said.replace(ending, '')]) {
    const found = COMMANDS.find(([, pattern]) => pattern.test(words))?.[0];
    if (found) return found;
  }
  return null;
}

/**
 * How people say yes and no to "Did you mean…?". Only whole phrases, and no single sounds that a
 * cough could be written down as: nothing may be answered without a yes. These need native review.
 */
const YES_NO: Record<QALanguage, [yes: string, no: string]> = {
  en: ["yes|yeah|yep|correct|that's right|that is right|that's it", "no|nope|wrong|not that(?: one)?|that's not it"],
  pcm: ['na so|na him|na that(?: one)?|na im|ehen', 'no be (?:that(?: one)?|so|am|him|im)'],
  ha: ["eh|haka ne|na'am|kwarai", "a'a|a a|aa|ba haka(?: ne)? ba|ba (?:shi|wannan)(?: ne)? ba"],
  yo: ['bee ni|beeni|ooto ni', 'rara|bee ko|beeko|o ti|ko ri bee'],
  ig: ['ee+h?|o bu ya|eziokwu', 'mba|o bughi (?:ya|nke a)'],
};

/** What this whole phrase answers to "Did you mean…?", in that language or in English. */
export function yesOrNo(text: string, language: QALanguage): 'yes' | 'no' | null {
  const said = plainWords(text);
  const is = (which: 0 | 1) => {
    const word = `(?:${YES_NO.en[which]}|${YES_NO[language][which]})`;
    return new RegExp(`^${word}(?: ${word}){0,3}${AFTER}$`).test(said);
  };
  return is(0) ? 'yes' : is(1) ? 'no' : null;
}

/** "Wait, what about Lagos?" → "what about Lagos?" */
export function withoutInterjection(text: string): string {
  const rest = text.replace(
    /^(?:(?:abeg|please|sorry|oya|okay|ok|no)[\s,.!-]+)*(?:stop|wait|hold on|hang on|dakata|jira|dúró|duro|chere|kwụsị)(?:[\s,.!-]+(?:stop|wait|first|abeg|please))*[,.!;:—-]+\s*/iu,
    ''
  );
  return plainWords(rest).split(' ').length >= 2 || /\d/.test(rest) ? rest : text;
}

const NODS = new Set(
  ('mm mmm mhm hm hmm hmmm uh huh uhuh ah aha oh ooh eh ehn ehen en ok okay yes yeah yep right alright sure really wow '
    + 'to toh eh beeni be ee o di mma i see good nice').split(' ')
);

/** "Mm-hmm", "okay", "yes": said to show one is listening, not to take a turn. */
export function onlyNodding(text: string): boolean {
  if (/\d/.test(text)) return false;
  const words = plainWords(text).split(' ').filter(Boolean);
  return words.length <= 4 && words.every((word) => NODS.has(word));
}

/** One word, for comparing. `plainWords` drops numbers, and answers are full of dates. */
const plainWord = (word: string) => (/\d/.test(word) ? word.toLowerCase().replace(/[^a-z0-9]/g, '') : plainWords(word));
const wordsOf = (text: string) => text.split(/\s+/).flatMap((word) => plainWord(word).split(' ')).filter(Boolean);

/** How many words at the start of `heard` are a stretch of `saying`. */
function ownStart(heard: string[], saying: string): number {
  const own = wordsOf(saying);
  let length = 0;
  for (let from = 0; from < own.length; from += 1) {
    let same = 0;
    while (same < heard.length && from + same < own.length && own[from + same] === heard[same]) same += 1;
    length = Math.max(length, same);
  }
  return length;
}

/**
 * What a person said after the first words of a recording turned out to be InfoTrust's own,
 * picked up from the loudspeaker. Anyone may begin a question with words from the answer, so
 * fewer than `fewest` words are left alone.
 */
export function withoutOwnWords(heard: string, saying: string, fewest = 3): string {
  const words = heard.split(/\s+/).filter(Boolean);
  const length = ownStart(words.map(plainWord), saying);
  return length >= fewest ? words.slice(length).join(' ') : heard;
}

/** Only a hum: neither an answer nor a question, whoever's turn it is. */
export function onlyHumming(text: string): boolean {
  return /^(?:m+|m*h+m+|h+m+|u+h+|huh|uhuh|a+h+|o+h+)(?: (?:m+|m*h+m+|h+m+|u+h+|huh))*$/.test(plainWords(text));
}

/**
 * Whether what was heard is only a stretch of what InfoTrust itself was saying. A person may
 * well use the same words ("When is the governorship election?" after an answer about the
 * presidential one), so unless this phone is known to hear itself, every word has to match.
 */
export function isOwnVoice(heard: string, saying: string, hearsItself: boolean): boolean {
  const words = wordsOf(heard);
  if (words.length < 4) return false;
  const own = wordsOf(saying);
  let best = 0;
  for (let from = 0; from < own.length; from += 1) {
    let same = 0;
    for (let i = 0; i < words.length; i += 1) if (own[from + i] === words[i]) same += 1;
    best = Math.max(best, same);
  }
  return best / words.length >= (hearsItself ? 0.8 : 1);
}
