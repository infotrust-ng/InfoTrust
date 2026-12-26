/** Short phrases about the conversation itself, which need no search. UI-free. */
import { languageNamed, languageRequest, plainWords, SPEAKING } from './voiceLanguage.ts';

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

/** No voice that InfoTrust uses gets through more characters in a second; about 15 is usual. */
const MOST_PER_SECOND = 22;

/** How many words of `saying` may have been spoken aloud after this long. Nobody hears the rest from InfoTrust. */
export function wordsReached(saying: string, ms: number): number {
  return plainWords(saying.slice(0, Math.ceil((ms / 1000) * MOST_PER_SECOND))).split(' ').filter(Boolean).length;
}

/** How many words at the start of `heard` are a stretch of `saying`, where it ends there, and whether it goes on. */
function ownStart(heard: string[], saying: string): { length: number; goesOn: boolean; end: number } {
  const own = plainWords(saying).split(' ');
  // "Pigeon" and "Pidgin" are one word to a speech service.
  const alike = (a: string, b: string) => a === b || (languageNamed(a) !== null && languageNamed(a) === languageNamed(b));
  let length = 0;
  let goesOn = false;
  let end = 0;
  for (let from = 0; from < own.length; from += 1) {
    let same = 0;
    while (same < heard.length && from + same < own.length && alike(own[from + same], heard[same])) same += 1;
    if (same <= length) continue;
    length = same;
    end = from + same;
    // One word misheard, and the echo continues: "the presidential ELECTIONS is on".
    goesOn = heard.some((word, i) => i > same && own[from + i] === word);
  }
  return { length, goesOn, end };
}

/**
 * What a person said after the first words of a recording turned out to be InfoTrust's own,
 * picked up from the loudspeaker. Only for a phone that is known to do that: anyone may
 * begin a question with words from the answer.
 */
export function withoutOwnWords(heard: string, saying: string): string {
  const words = heard.split(/\s+/).filter(Boolean);
  const { length } = ownStart(words.map(plainWords), saying);
  return length >= 3 ? words.slice(length).join(' ') : heard;
}

/** Voiced frames that InfoTrust's own voice does not explain. Every name of a language has this many, */
const A_VOICE = 3;
/** nearly every one this many, */
const A_WORD = 5;
/** and no cough this many. */
const SURELY_A_WORD = 8;

/**
 * The short command at the end of a recording that began with InfoTrust's own voice: "…which
 * language would you" and then, from a person, "Igbo". Null if it may all be InfoTrust.
 *
 * The greeting names the languages, so a person's "Hausa" can fall in step with its own
 * "Pidgin, Hausa". "Speak", or two words InfoTrust was not saying, are a person's. So is a
 * language that InfoTrust was not about to name, or had not `reached`, if there was a voice at
 * all. If it was about to, only the sound can tell: `voiced`.
 */
export function commandOverOwnVoice(
  heard: string, saying: string, voiced: number, hearsItself: boolean, reached = Infinity
): string | null {
  const words = heard.split(/\s+/).filter(Boolean);
  const { length, goesOn, end } = ownStart(words.map(plainWords), saying);
  // Three of its words are no accident. Fewer may be the person's, unless this phone hears itself.
  if (length < (hearsItself ? 1 : 3)) return null;
  const its = plainWords(saying).split(' ');
  const own = new Set(its);
  const all = length === words.length;
  // When all of it is in the list, somebody can only have joined in with the last word.
  const rest = withoutInterjection(words.slice(all ? length - 1 : length).join(' '));
  const theirs = plainWords(rest).split(' ').filter((word) => !own.has(word) && !languageNamed(word));
  const request = languageRequest(rest);
  if (request) {
    if (theirs.length > 1 || theirs.some((word) => SPEAKING.has(word))) return rest;
    const skipped = all ? 0 : its.slice(end).findIndex((word) => languageNamed(word) === request.language);
    const came = (all ? end - 1 : end + skipped) < reached;
    // One word of its own may have been lost: "English, … Hausa".
    const needed = came && skipped === 0 ? SURELY_A_WORD : came && skipped === 1 ? A_WORD : A_VOICE;
    return voiced >= needed ? rest : null;
  }
  return hearsItself && length >= 3 && !goesOn && theirs.length && conversationCommand(rest) ? rest : null;
}

/**
 * "Hausa", or "Which language", while InfoTrust says just that, and too little sound to be sure
 * of a person. One or two words are a person's on a phone where InfoTrust's voice never `echoes`.
 */
export function onlyItsWords(heard: string, saying: string, voiced: number, echoes: boolean, reached = Infinity): boolean {
  const words = plainWords(heard).split(' ').filter(Boolean);
  const { length, end } = ownStart(words, saying);
  return words.length >= (echoes ? 1 : 3) && voiced < (words.length > 1 ? SURELY_A_WORD : A_WORD)
    && length === words.length && end <= reached;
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
  const words = plainWords(heard).split(' ').filter(Boolean);
  if (words.length < 4) return false;
  const own = plainWords(saying).split(' ');
  let best = 0;
  for (let from = 0; from < own.length; from += 1) {
    let same = 0;
    for (let i = 0; i < words.length; i += 1) if (own[from + i] === words[i]) same += 1;
    best = Math.max(best, same);
  }
  return best / words.length >= (hearsItself ? 0.8 : 1);
}
