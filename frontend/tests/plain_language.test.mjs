import test from 'node:test';
import assert from 'node:assert';
import { readFileSync, readdirSync } from 'node:fs';
import { LABEL_MEANINGS, PLAIN, plainText, termsIn } from '../src/lib/plainLanguage.ts';

const root = new URL('../src/', import.meta.url);
const source = readdirSync(root, { recursive: true })
  .filter((name) => /\.tsx?$/.test(name) && !name.endsWith('plainLanguage.ts'))
  .map((name) => readFileSync(new URL(name, root), 'utf8'))
  .join('\n')
  .replaceAll("\\'", "'");

test('every simple text belongs to a text that a page still shows', () => {
  const templated = /^Blockchain (PENDING|SUBMITTED|CONFIRMED|FAILED|UNAVAILABLE)$/;
  const orphans = Object.keys(PLAIN).filter(
    (key) => !templated.test(key) && !source.includes(`'${key}'`) && !source.includes(`"${key}"`)
  );
  assert.deepStrictEqual(orphans, []);
});

test('every text passed to say() has a simple version', () => {
  const said = [...source.matchAll(/\bsay\((?:'([^\n]*?)'|"([^\n]*?)")\)/g)].map((m) => m[1] ?? m[2]);
  assert.ok(said.length > 50);
  assert.deepStrictEqual(said.filter((text) => !(text in PLAIN)), []);
});

test('simple texts contain no technical words', () => {
  const jargon = /cryptograph|\bhash|merkle|arbitrum|blockchain|RFC|SHA-|JSON|canonical|evidentiary|provenance|corroborat|multimodal|ingest|pipeline|jurisdiction|adjudicat|abstain|anchor|nonpartisan/i;
  const texts = [...Object.values(PLAIN), ...Object.values(LABEL_MEANINGS).flatMap((l) => [l.title, l.meaning])];
  assert.deepStrictEqual(texts.filter((text) => jargon.test(text)), []);
  const long = texts.flatMap((text) => text.split(/[.?!:]\s/)).filter((s) => s.split(/\s+/).length > 24);
  assert.deepStrictEqual(long, []);
});

test('the switch changes a known text and leaves everything else alone', () => {
  assert.strictEqual(plainText('Safe Abstention', true), 'We say when we do not know');
  assert.strictEqual(plainText('Safe Abstention', false), 'Safe Abstention');
  const finding = 'INEC fixed 16 January 2027 for the presidential election.';
  assert.strictEqual(plainText(finding, true), finding);
});

test('every result label has a meaning, and unproven is never called false', () => {
  const labels = [...source.matchAll(/^ {2}([A-Z_]+): \{\n {4}bg:/gm)].map((m) => m[1]).sort();
  assert.deepStrictEqual(Object.keys(LABEL_MEANINGS).sort(), labels);
  assert.match(LABEL_MEANINGS.INSUFFICIENT_EVIDENCE.meaning, /does not mean the claim is false/);
});

test('election words are explained in reading order, once each', () => {
  const terms = termsIn('Bring your PVC. The BVAS checks your PVC at the polling unit.').map((t) => t.term);
  assert.deepStrictEqual(terms, ['PVC', 'BVAS', 'Polling unit']);
  assert.deepStrictEqual(termsIn('Nothing to explain here.'), []);
});
