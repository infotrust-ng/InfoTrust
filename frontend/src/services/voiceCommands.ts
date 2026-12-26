/** Short phrases about the conversation itself, which need no search. UI-free. */
import { languageRequest, plainWords } from './voiceLanguage.ts';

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

/** How many words at the start of `heard` are a stretch of `saying`, and whether it goes on. */
function ownStart(heard: string[], saying: string): { length: number; goesOn: boolean } {
  const own = plainWords(saying).split(' ');
  let length = 0;
  let goesOn = false;
  for (let from = 0; from < own.length; from += 1) {
    let same = 0;
    while (same < heard.length && own[from + same] === heard[same]) same += 1;
    if (same <= length) continue;
    length = same;
    // One word misheard, and the echo continues: "the presidential ELECTIONS is on".
    goesOn = heard.some((word, i) => i > same && own[from + i] === word);
  }
  return { length, goesOn };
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

/** "…which language would you" and then, from the person, "Igbo": a short command over the echo. */
export function commandOverOwnVoice(heard: string, saying: string): boolean {
  const words = heard.split(/\s+/).filter(Boolean);
  const { length, goesOn } = ownStart(words.map(plainWords), saying);
  if (length < 3 || length === words.length || goesOn) return false;
  const rest = withoutInterjection(words.slice(length).join(' '));
  return conversationCommand(rest) !== null || languageRequest(rest) !== null;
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
