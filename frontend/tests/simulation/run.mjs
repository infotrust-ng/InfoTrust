/**
 * Simulation A: many whole conversations, without a microphone, a browser, keys or network.
 *
 *   node tests/simulation/run.mjs                    seeds 1 to 240
 *   node tests/simulation/run.mjs --seeds 1001-1240  other seeds
 *   node tests/simulation/run.mjs --seeds 17 --log   one conversation, line by line
 *   add --english-only for the live setting: the other four languages are answered in writing
 *   add --json results.json to keep the numbers
 *
 * Ends with code 1 if a pass mark is missed or anything else went wrong.
 */
import { createHash } from 'node:crypto';
import { writeFileSync } from 'node:fs';
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';
import { startBackend } from './backend.mjs';
import { BREAK_INS, converse, LANGUAGES } from './conversation.mjs';

const option = (name, otherwise) => {
  const at = process.argv.indexOf(`--${name}`);
  return at < 0 ? otherwise : process.argv[at + 1];
};

/** Every line of a conversation in one number: the same seed must always give the same. */
const fingerprint = ({ log = [] }) => createHash('sha256').update(JSON.stringify(log)).digest('hex').slice(0, 12);

const englishOnly = workerData?.englishOnly ?? process.argv.includes('--english-only');

async function work(seeds, report) {
  const backend = startBackend({ englishOnly });
  await backend.started;
  for (const seed of seeds) {
    try {
      report(await converse(seed, backend));
    } catch (error) {
      report({ seed, crashed: String(error?.stack ?? error) });
    }
  }
  backend.stop();
}

const middle = (list, share) => [...list].sort((x, y) => x - y)[Math.min(list.length - 1, Math.floor(list.length * share))];
/** One short conversation may hold none of a kind: nothing went wrong then. */
const ratio = (part, whole) => (whole.length ? part.length / whole.length : 1);
const percent = (part, whole) => (whole ? `${((100 * part) / whole).toFixed(1)}%` : '-');

/** Pauses after which InfoTrust went on by itself, and how long it was silent, in ms. */
function pausesBy(list) {
  const ms = list.map((item) => item.ms);
  return {
    times: list.length, onDevice: list.filter((item) => item.onDevice).length,
    median: ms.length ? Math.round(middle(ms, 0.5)) : null, longest: ms.length ? Math.round(Math.max(...ms)) : null,
  };
}

/** Requests followed the first time they were said, and with repeats. */
const once = (list) => ({
  total: list.length, saidOnce: list.filter((item) => item.right && item.tries === 1).length, withRepeats: list.filter((item) => item.right).length,
});

export function summarise(results) {
  const ok = results.filter((item) => !item.crashed);
  const all = (key) => ok.flatMap((item) => item[key]);
  const sum = (key) => ok.reduce((total, item) => total + item[key], 0);
  const problems = all('problems');
  const count = (kind) => problems.filter((item) => item.kind === kind).length;
  const switches = all('switches').filter((item) => item.from && item.from !== item.to);
  const requests = all('requests');
  const byVoice = all('breakIns').filter((item) => item.stopped !== undefined && !item.tap && !item.ended);
  const stopped = byVoice.filter((item) => item.stopped);
  const inTime = stopped.filter((item) => item.fromConfirm !== null && item.fromConfirm <= 300);
  const marks = [
    ['answers without an approved source', count('answer without source'), (value) => value === 0],
    ['changed numbers, dates or negations', count('changed fact'), (value) => value === 0],
    ['replies from cancelled turns', count('cancelled reply'), (value) => value === 0],
    ['self-interruptions', count('self-interruption'), (value) => value === 0],
    ['explicit language requests followed', ratio(requests.filter((item) => item.right), requests), (value) => value === 1],
    ['correct automatic switches on clear sentences', ratio(switches.filter((item) => item.right), switches), (value) => value >= 0.95],
    ['interruptions that stop playback within 300 ms of confirmed speech', ratio(inTime, byVoice), (value) => value >= 0.95],
  ].map(([name, value, passes], i) => ({ name, value, share: i >= 4, pass: passes(value) }));
  const faults = {};
  for (const item of ok) for (const [name, times] of Object.entries(item.faults)) faults[name] = (faults[name] ?? 0) + times;
  const pairs = new Set([...all('switches'), ...all('requests').map((item) => ({ from: '*', to: item.lang }))].map((item) => `${item.from}>${item.to}`));
  return {
    fingerprints: Object.fromEntries(ok.map((item) => [item.seed, item.print]).sort((x, y) => x[0] - y[0])),
    conversations: ok.length, crashed: results.filter((item) => item.crashed), minutes: sum('minutes'), marks, problems,
    turns: sum('asks'), answers: sum('answers'), written: sum('written'), refusals: sum('refusals'), courtesies: sum('courtesies'),
    requests: requests.length, switches: switches.length, switchPairs: [...pairs].filter((pair) => !pair.startsWith('null') && !pair.startsWith('*')).length,
    requestsOnce: once(requests), requestsOverGreeting: once(requests.filter((item) => item.greeting)),
    openings: Object.fromEntries([...new Set(all('opening'))].map((kind) => [kind ?? 'other', all('opening').filter((item) => item === kind).length])),
    askedWhich: sum('askedWhich'),
    misheard: sum('misheard'), askedToRepeat: sum('askedToRepeat'), offeredTyping: sum('offeredTyping'), checks: sum('checks'), checksRight: sum('checksRight'), busy: sum('busy'), expected: sum('expected'),
    unclear: { total: all('unclear').length, stayed: all('unclear').filter((item) => item.right).length },
    interruptions: {
      byVoice: byVoice.length, stopped: stopped.length, missed: byVoice.length - stopped.length,
      tapped: all('breakIns').filter((item) => item.tap).length,
      confirmToStop: stopped.length ? { median: middle(stopped.map((item) => item.fromConfirm), 0.5), p95: middle(stopped.map((item) => item.fromConfirm), 0.95) } : null,
      firstSoundToStop: stopped.length ? { median: middle(stopped.map((item) => item.fromOnset), 0.5), p95: middle(stopped.map((item) => item.fromOnset), 0.95) } : null,
      noises: all('breakIns').filter((item) => item.kind === 'noise').length,
      noisesWentOn: all('breakIns').filter((item) => item.kind === 'noise' && item.wentOn).length,
      pauses: Object.fromEntries(['noise', 'person', 'self'].map((by) => [by, pausesBy(all('pauses').filter((item) => item.by === by))])),
      noisesIgnored: all('breakIns').filter((item) => item.kind === 'noise' && item.ignored).length,
    },
    byKind: Object.fromEntries(BREAK_INS.map((kind) => [kind, all('breakIns').filter((item) => item.kind === kind).length])),
    perLanguage: Object.fromEntries(LANGUAGES.map((code) => {
      const asked = all('switches').filter((item) => item.to === code);
      const wanted = requests.filter((item) => item.lang === code);
      const into = switches.filter((item) => item.to === code);
      return [code, {
        questions: asked.length, understoodIn: asked.filter((item) => item.right).length,
        switchesInto: into.length, switchesRight: into.filter((item) => item.right).length,
        requests: wanted.length, requestsFollowed: wanted.filter((item) => item.right).length,
        conversationsSpokenIn: ok.filter((item) => item.languages.includes(code)).length,
      }];
    })),
    missedInterruptions: all('missed'), notHeard: all('notHeard'), requestsMissed: requests.filter((item) => !item.right),
    misread: ok.flatMap(({ seed, switches: clear, unclear }) => [...clear, ...unclear]
      .filter((item) => !item.right).map(({ from, to, got, text }) => ({ seed, from, to, got, text }))),
    faults, tapModeConversations: ok.filter((item) => item.tapMode).length,
    uploads: sum('uploads'), emptyUploads: sum('emptyUploads'), falseStops: sum('falseStops'), cutWords: sum('cutWords'),
    repeats: sum('repeats'), ownWords: sum('ownWords'), unheard: sum('unheard'), wrongTopic: sum('wrongTopic'),
  };
}

function print(summary, seconds) {
  const s = summary;
  console.log(`\n${s.conversations} conversations (${s.minutes.toFixed(0)} simulated minutes, ${s.turns} questions) in ${seconds.toFixed(0)} s`);
  for (const { name, value, share, pass } of s.marks) {
    console.log(`  ${pass ? 'pass' : 'FAIL'}  ${name}: ${share ? percent(value, 1) : value}`);
  }
  console.log(`\n  answers ${s.answers}, written only ${s.written}, "no approved answer" replies ${s.refusals}, courtesies ${s.courtesies}, wrong topic ${s.wrongTopic}`);
  console.log(`  language requests ${s.requests}, switches ${s.switches} over ${s.switchPairs} of 25 pairs, unclear words kept the language ${s.unclear.stayed}/${s.unclear.total}`);
  for (const [where, { total, saidOnce, withRepeats }] of [['all', s.requestsOnce], ['over the greeting', s.requestsOverGreeting]]) {
    console.log(`  requests followed, ${where}: said once ${saidOnce}/${total} (${percent(saidOnce, total)}), with repeats ${withRepeats}/${total}`);
  }
  console.log(`  the language was expected in ${s.expected} recordings; not understood even when heard again ${s.misheard}, asked to repeat ${s.askedToRepeat}, of these offered typing ${s.offeredTyping}; one short 503 while answering ${s.busy}`);
  console.log(`  "Did you mean…?" ${s.checks}, of these the right question ${s.checksRight}`);
  console.log('  openings', s.openings, ` had to ask for the language of a question ${s.askedWhich}`);
  console.log(`  interruptions by voice ${s.interruptions.byVoice} (missed ${s.interruptions.missed}), by tap ${s.interruptions.tapped}, noises ignored ${s.interruptions.noisesIgnored}/${s.interruptions.noises}, went on after a pause ${s.interruptions.noisesWentOn}`);
  console.log('  confirmed speech to silence (ms)', s.interruptions.confirmToStop, ' first sound to silence (ms)', s.interruptions.firstSoundToStop);
  console.log('  paused and went on (ms)', JSON.stringify(s.interruptions.pauses));
  console.log(`  recordings sent ${s.uploads}, without words ${s.emptyUploads}, first words cut ${s.cutWords}, had to repeat ${s.repeats}, own words in a recording ${s.ownWords}, never heard ${s.unheard}, stopped by a noise ${s.falseStops}, tap-only devices ${s.tapModeConversations}`);
  console.log('  break-ins', s.byKind, '\n  service faults', s.faults);
  console.table(s.perLanguage);
  const misread = {};
  for (const { got, text } of s.misread) misread[`${text} -> ${got}`] = (misread[`${text} -> ${got}`] ?? 0) + 1;
  if (s.missedInterruptions.length) console.log('  missed interruptions', s.missedInterruptions.map((item) => JSON.stringify(item)));
  if (s.notHeard.length) console.log('  never heard', s.notHeard.map((item) => JSON.stringify(item)));
  if (s.requestsMissed.length) console.log('  requests missed', s.requestsMissed);
  if (s.misread.length) console.log('  read in the wrong language', misread);
  const kinds = {};
  for (const item of s.problems) (kinds[item.kind] ??= []).push(item);
  for (const [kind, items] of Object.entries(kinds)) {
    console.log(`  ${kind}: ${items.length}`);
    for (const item of items.slice(0, 6)) console.log('   ', JSON.stringify(item));
  }
  for (const item of s.crashed.slice(0, 5)) console.log(`  CRASHED seed ${item.seed}: ${item.crashed}`);
}

if (!isMainThread) {
  await work(workerData.seeds, (result) => parentPort.postMessage({ ...result, log: undefined, print: fingerprint(result) }));
} else if (process.argv[1]?.endsWith('run.mjs')) {
  const [from, to] = option('seeds', '1-240').split('-').map(Number);
  const seeds = Array.from({ length: (to ?? from) - from + 1 }, (_, i) => from + i);
  const began = performance.now();
  const results = [];
  if (process.argv.includes('--log')) {
    await work(seeds, (result) => {
      for (const { t, what, ...rest } of result.log ?? []) console.log(String((t / 1000).toFixed(2)).padStart(8), what, Object.keys(rest).length ? JSON.stringify(rest) : '');
      results.push(result);
    });
  } else {
    // Each worker also runs a Python process: four are enough for a laptop's memory.
    const workers = Math.min(Number(option('workers', 4)), seeds.length);
    await Promise.all(Array.from({ length: workers }, (_, w) => new Promise((resolve, reject) => {
      const worker = new Worker(new URL(import.meta.url), { workerData: { englishOnly, seeds: seeds.filter((_, i) => i % workers === w) } });
      worker.on('message', (result) => results.push(result));
      worker.on('error', reject);
      worker.on('exit', resolve);
    })));
  }
  const summary = summarise(results);
  print(summary, (performance.now() - began) / 1000);
  const file = option('json', null);
  if (file) writeFileSync(file, JSON.stringify({ seeds: [from, to ?? from], ...summary }, null, 2));
  process.exitCode = summary.crashed.length || summary.problems.length || summary.marks.some((mark) => !mark.pass) ? 1 : 0;
}
