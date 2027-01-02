/**
 * Finds a saved question for a new one, on the device and without AI.
 *
 * "same": the same words; only capitals, spaces and punctuation may differ.
 * "similar": the same meaning in other words, by the lists below. The person is always asked
 *   first, and sees the saved question. Every word that is not in a list must be the same in
 *   both, so another place, date, number, election, "not", or "start" for "end" never matches.
 *
 * The word lists for Pidgin, Hausa, Yoruba and Igbo have not been checked by native speakers.
 * They only decide which saved question is offered, never what an answer says.
 */
export type Match<T> = { kind: 'same' | 'similar'; item: T };

/** Same words, whatever the capitals, spaces and punctuation. Tone marks count: they change meaning. */
export const questionKey = (text: string) =>
  text.normalize('NFC').toLowerCase().replace(/[‘’ʼ`]/g, "'").replace(/[^\p{L}\p{M}\p{N}']+/gu, ' ').trim();

const fold = (text: string) =>
  ` ${questionKey(text)
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/ɓ/g, 'b').replace(/ɗ/g, 'd').replace(/ƙ/g, 'k')
    .replace(/'/g, '')
    .replace(/\s+/g, ' ')} `;

// Longer wordings first. English, Pidgin, Hausa, Yoruba, Igbo; written without tone marks.
const PHRASES: Array<[string, string]> = [
  // Ways to ask
  ['WHEN', 'what time|what date|what day|which date|which day|wetin time|which time|wetin be the date|what is the date|whats the date|wace rana|wane lokaci|da karfe nawa|karfe nawa|igba wo|ojo wo|aago meloo|kedu mgbe|kedu ubochi|kedu elekere|when|yaushe'],
  ['WHERE', 'which place|which side|a ina|ni ibo|kedu ebe|ebe ole|where|ina|nibo|ebee|ibo'],
  ['HOWMANY', 'how many|how much|guda nawa|nawa|meloo|ole'],
  ['HOW', 'ta yaya|kedu ka|kedu otu|kedu uzo|how|yaya|bawo'],
  ['WHO', 'wane ne|wanene|ta ni|tani|kedu onye|onye|who|wa'],
  ['WHY', 'me ya sa|kilode|gini mere|why'],
  // Elections
  ['REPS', 'house of representatives|house of reps|majalisar wakilai|ile igbimo asoju|representatives|reps'],
  ['STATEHOUSE', 'state houses of assembly|state house of assembly|houses of assembly|house of assembly|state assembly|majalisar dokokin jiha|majalisar jiha'],
  ['NASS', 'national assembly|majalisar tarayya|majalisar dokoki ta kasa'],
  ['SENATE', 'majalisar dattawa|senatorial|senators|senator|senate|sanata|sineti'],
  ['PRESIDENT', 'shugaban kasa|onyeisi ala|onye isi ala|presidential|president|aare'],
  ['GOVERNOR', 'governorship|gubernatorial|governors|governor|gwamnoni|gwamna|gomina|govano|gọvanọ'],
  ['LOCAL', 'local government|karamar hukuma|ijoba ibile|ochichi ime obodo|okpuru ochichi|chairmanship|councillors|councillor'],
  ['BYE', 'bye election|by election|bye elections|run off|runoff|rerun|re run|supplementary'],
  // Things and actions
  ['PVC', 'permanent voters cards|permanent voters card|permanent voter cards|permanent voter card|voters cards|voters card|voter cards|voter card|katin zabe na dindindin|katin zabena|katin zaben|katin zabe|kaadi idibo alalope|kaadi idibo|kaadi ntuli aka|kaadi vootu|kaadi votu|pvcs|pvc|my card'],
  ['UNIT', 'polling units|polling unit|polling stations|polling station|polling booth|polling place|rumfunan zabe|rumfar zabe|rumfa zabe|ibudo idibo|ebe itu vootu|ebe a na atu vootu|ebe ntuli aka'],
  ['REGISTER', 'voter registration|registration|registering|registered|register|rajista|rijista|iforukosile|foruko sile|forukosile|ndebanye aha|debanye aha|ideba aha'],
  ['COLLECT', 'collection|collecting|collected|collect|picking up|pick up|karbar|karba|karbi|amsa|gba|gbigba|inweta|nweta|iwere|were|inata|nata'],
  ['END', 'last day|last date|final day|deadline|closing|closes|closed|close|ending|ends|ended|end|finishes|finish|stops|stop|za a daina|daina|kare|karewa|rufe|rufewa|pari|yoo pari|dopin|akwusi|kwusi|kwusiri|mechie|mechi|njedebe|ikpeazu'],
  ['START', 'starting|starts|started|start|beginning|begins|begin|opening|opens|opened|open|commence|fara|bude|buda|bere|malite|amalite|mepee|emepe'],
  ['BRING', 'bring|carry|zo da|mu wa|ewete|weta'],
  ['FINGER', 'fingerprints|fingerprint|thumbprint|zanen yatsa|zanen yatsana|yatsa|ika owo|akara mkpisi aka|mkpisi aka'],
  ['VOTING', 'voting|vote|votes|voted|kada kuria|jefa kuria|dibo|itu vootu|tuo vootu|tuo votu|vootu|votu'],
  ['ELECTION', 'elections|election|zaben|zabe|idibo|ntuli aka|ntuliaka'],
];
const NOT =
  / (?:not|no|never|neva|nor|without|cannot|cant|dont|doesnt|didnt|isnt|arent|wont|wouldnt|shouldnt|ba|babu|kada|banda|ko|kii|ki i|laisi|lai|ma) | \p{L}{2,}ghi /u;
const SMALL = new Set(
  (
    'a an the is are was were be been do does did done will would shall should can could may might must i me my mine we us our you your they them their it its this that these those of for in on at to from with and or as by about please pls kindly tell know want need what which if exactly actually now still again ever s held hold holding happen happens take taking place ' +
    'inec nigeria nigerian nigerians people person somebody someone anybody everybody one ' +
    'wetin dem dey don go wey abi na fit una e say am make nko ' +
    'ne ce nake take ake ya ta su mu ku ni shi ita zan za iya in idan da don domin a me mene menene wane wace wadanne yi yin yan ga wa ' +
    'ni ti si mo o won maa n le lati fun wo kini ki ohun se nibi emi a awon naa ' +
    'ka m nke na ga eme ime ike nwere iji bu o i ihe gini kedu onwe anyi ha ahu'
  ).split(' '),
);
const ELECTION_YEAR = '2027'; // "the 2027 election" is the coming one
const MONTHS = /^(?:jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december|janairu|fabrairu|disamba|jenuwari|febuwari|disemba)$/;

interface Meaning {
  not: boolean;
  ask: string;
  ideas: string;
  numbers: string;
  others: string;
}

const SINGLE = new Map(
  PHRASES.flatMap(([idea, words]) => words.split('|').filter((word) => !word.includes(' ') && word.length >= 6).map((word) => [word, idea] as const)),
);

/** One letter wrong, missing or too many in a long known word: "presidental". */
function misspelt(word: string): string | null {
  if (word.length < 6) return null;
  for (const [known, idea] of SINGLE) {
    if (Math.abs(known.length - word.length) > 1) continue;
    let i = 0;
    while (i < word.length && word[i] === known[i]) i++;
    const [a, b] = [word.slice(i), known.slice(i)];
    if (a.slice(1) === b || a === b.slice(1) || a.slice(1) === b.slice(1)) return idea;
    if (a[0] === b[1] && a[1] === b[0] && a.slice(2) === b.slice(2)) return idea;
  }
  return null;
}

function read(question: string): Meaning {
  let text = fold(question);
  const not = NOT.test(text);
  const ideas = new Set<string>();
  let ask = '';
  for (const [idea, words] of PHRASES) {
    const re = new RegExp(` (?:${words.normalize('NFD').replace(/\p{M}/gu, '')})(?= )`, 'g');
    if (!re.test(text)) continue;
    text = text.replace(re, ' ');
    if (['WHEN', 'WHERE', 'HOWMANY', 'HOW', 'WHO', 'WHY'].includes(idea)) ask ||= idea;
    else ideas.add(idea);
  }
  const numbers: string[] = [];
  const others: string[] = [];
  for (const word of text.trim().split(/\s+/)) {
    if (!word || SMALL.has(word)) continue;
    if (/\d/.test(word) || MONTHS.test(word)) numbers.push(word);
    else if (word === 'date' || word === 'time' || word === 'lokaci' || word === 'rana') ask ||= 'WHEN';
    else {
      const idea = misspelt(word);
      if (idea) ideas.add(idea);
      else if (!NOT.test(` ${word} `)) others.push(word);
    }
  }
  if (!ask && ideas.has('END')) ask = 'WHEN';
  // "Voting" and "the election" are used for each other, but only beside something else.
  if (ideas.has('ELECTION') && ideas.size > 1) ideas.delete('ELECTION');
  return { not, ask, ideas: [...ideas].sort().join(' '), numbers: numbers.sort().join(' '), others: others.sort().join(' ') };
}

const withoutYear = (numbers: string) => numbers.split(' ').filter((word) => word !== ELECTION_YEAR).join(' ');

export function similarQuestions(one: string, other: string): boolean {
  const [a, b] = [read(one), read(other)];
  if (!a.ideas && !a.others) return false;
  return (
    a.not === b.not &&
    a.ideas === b.ideas &&
    a.others === b.others &&
    withoutYear(a.numbers) === withoutYear(b.numbers) &&
    (a.ask === b.ask || !a.ask || !b.ask)
  );
}

/** The best saved question for this one. Same words come first, then the newest similar one. */
export function findQuestion<T>(asked: string, items: T[], wordings: (item: T) => string[]): Match<T> | null {
  const key = questionKey(asked);
  const same = items.find((item) => wordings(item).some((wording) => questionKey(wording) === key));
  if (same) return { kind: 'same', item: same };
  const similar = items.find((item) => wordings(item).some((wording) => similarQuestions(asked, wording)));
  return similar ? { kind: 'similar', item: similar } : null;
}
