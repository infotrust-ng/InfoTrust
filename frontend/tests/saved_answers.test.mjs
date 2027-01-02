import test from 'node:test';
import assert from 'node:assert';
import { answerContent, changeSince, isTranslated, savedAnswers, toSaved, MAX_ANSWERS } from '../src/services/savedAnswers.ts';
import { bringUpToDate, MAX_ASKED } from '../src/services/savedAnswersUpkeep.ts';

// Node has no IndexedDB, so this is also how a browser with blocked storage behaves:
// everything works until the page is closed. Real storage is tested in e2e/offline-answers.spec.ts.

const source = (id = 's1', more = {}) => ({ evidence_id: id, kind: 'official_source', publisher: 'INEC', url: 'https://www.inecnigeria.org/x', published_at: null, retrieved_at: '2026-12-18T13:00:00Z', superseded: false, version_number: 1, series_key: 'not kept', ...more });
const reply = (text, more = {}) => ({
  schema_version: '1', question_id: 'q', original_question: 'x', original_language: 'en', language_source: 'detected', outcome: 'answered',
  headline: { text: 'From official documents', lang: 'en' }, statements: [{ text: { text, lang: 'en' }, translation: null, source_ids: ['s1'], outdated: false }],
  sources: [source()], caveats: [{ key: 'high_impact', text: { text: 'Check with INEC.', lang: 'en' } }], display: [], speech: { text, language: 'en', speech_token: 'secret' },
  diagnostics: { correlation_id: 'not kept' }, ...more,
});
const fresh = async () => { await savedAnswers.deleteAll(); await savedAnswers.keepCommon([]); await savedAnswers.setSaving(true); };
const questions = async () => (await savedAnswers.list()).map((answer) => answer.question);
const DATE = 'The presidential election is on 16 January 2027.';

test('an answer is kept with its question, language, English text, sources, caveats and time, and nothing else', async () => {
  const answer = toSaved(' Yaushe ne zaɓen shugaban ƙasa? ', reply(DATE, { original_language: 'ha', statements: [{ text: { text: DATE }, translation: { text: 'Za a gudanar da zaɓen ranar 16 ga Janairu, 2027.' }, source_ids: ['s1'], outdated: false }] }), new Date('2027-01-02T09:00:00Z'));
  assert.deepStrictEqual(answer, {
    key: 'yaushe ne zaɓen shugaban ƙasa', question: 'Yaushe ne zaɓen shugaban ƙasa?', wordings: [], language: 'ha', headline: 'From official documents', partial: false,
    statements: [{ text: 'Za a gudanar da zaɓen ranar 16 ga Janairu, 2027.', english: DATE, sourceIds: ['s1'], outdated: false }],
    sources: [{ evidence_id: 's1', kind: 'official_source', publisher: 'INEC', url: 'https://www.inecnigeria.org/x', published_at: null, retrieved_at: '2026-12-18T13:00:00Z', superseded: false, version_number: 1 }],
    caveats: ['Check with INEC.'], local: { headline: '', caveats: ['Check with INEC.'], labels: null }, savedAt: '2027-01-02T09:00:00.000Z', checkedAt: '2027-01-02T09:00:00.000Z',
  });
  assert.doesNotMatch(JSON.stringify(answer), /secret|not kept/);
});

test('a translated answer keeps its own labels and notices, and an English one has none', () => {
  const labels = { your_answer: 'Amsarku', notice: 'A lura' };
  const ha = (more = {}) => reply(DATE, {
    original_language: 'ha', statements: [{ text: { text: DATE }, translation: { text: 'Ranar 16 ga Janairu, 2027.' }, source_ids: ['s1'], outdated: false }],
    caveats: [{ key: 'high_impact', text: 'Check with INEC.' }, { key: 'machine_translation', text: 'A computer translated this.' }],
    local: { language: 'ha', headline: 'Ga abin da majiyoyinmu suka ce.', clarifications: [], caveats: ['A duba INEC.'], labels }, ...more,
  });
  const content = answerContent(ha());
  assert.ok(isTranslated(content));
  // A notice without wording in Hausa is shown in English, never left out.
  assert.deepStrictEqual(content.local, { headline: 'Ga abin da majiyoyinmu suka ce.', caveats: ['A duba INEC.', 'A computer translated this.'], labels });
  assert.strictEqual(content.statements[0].english, DATE);

  // No accepted translation: this is an English answer, whatever the language of the question.
  const english = answerContent(ha({ statements: [{ text: { text: DATE }, translation: null, source_ids: ['s1'], outdated: false }] }));
  assert.ok(!isTranslated(english) && !('local' in english));
  assert.ok(!isTranslated(answerContent(reply(DATE))));
});

test('questions back, "not found" and other replies without an answer are not kept', async () => {
  await fresh();
  for (const outcome of ['needs_clarification', 'insufficient_evidence', 'conflicting_evidence', 'under_review', 'out_of_scope', 'unavailable'])
    assert.strictEqual(await savedAnswers.keep('When is it?', reply('x', { outcome })), 'no-answer');
  assert.strictEqual(await savedAnswers.keep('When is it?', reply('x', { statements: [] })), 'no-answer');
  assert.deepStrictEqual(await questions(), []);
});

test('only the latest 50 are kept', async () => {
  await fresh();
  for (let i = 0; i < MAX_ANSWERS + 3; i++) {
    await savedAnswers.keep(`Question ${'x'.repeat(i)}?`, reply('Yes.'));
    await new Promise((resolve) => setTimeout(resolve, 1)); // another time of saving
  }
  const kept = await questions();
  assert.strictEqual(kept.length, MAX_ANSWERS);
  assert.ok(!kept.includes('Question ?') && kept.includes(`Question ${'x'.repeat(MAX_ANSWERS + 2)}?`));
});

test('the same question is kept once, with its newest answer', async () => {
  await fresh();
  await savedAnswers.keep('When is the election?', reply('Old.'));
  await savedAnswers.keep('when is the election', reply('New.'));
  const kept = await savedAnswers.list();
  assert.deepStrictEqual(kept.map((answer) => answer.statements[0].text), ['New.']);
});

test('nothing is saved with a phone number, NIN or voter card number, or while saving is off', async () => {
  await fresh();
  assert.strictEqual(await savedAnswers.keep('My NIN is 12345678901, can I vote?', reply('Yes.')), 'private');
  assert.strictEqual(await savedAnswers.keep('How do I call INEC?', reply('Call 0803 123 4567.')), 'private');
  assert.strictEqual(await savedAnswers.wait('Is 08031234567 on the register?'), 'private');
  await savedAnswers.setSaving(false);
  assert.strictEqual(await savedAnswers.keep('When is the election?', reply(DATE)), 'off');
  assert.strictEqual(await savedAnswers.wait('When is the election?'), 'off');
  assert.deepStrictEqual([await questions(), await savedAnswers.waiting()], [[], []]);
});

test('a number in the cited official page is kept, but never one that the person typed', async () => {
  await fresh();
  const line = (text, numbers) => reply(text, { statements: [{ text: { text }, translation: null, source_ids: ['s1'], outdated: false, source_numbers: numbers }] });
  const inec = line('You can call INEC on +234 908 444 4333.', ['2349084444333']);
  assert.strictEqual(await savedAnswers.keep('How do I call INEC?', inec), 'page');
  // The same page does not make another number in the answer safe.
  assert.strictEqual(await savedAnswers.keep('Who can help?', line('Call +234 908 444 4333 or 0803 123 4567.', ['2349084444333'])), 'private');
  // Typed in this question, or earlier in the conversation.
  assert.strictEqual(await savedAnswers.keep('Is +234 908 444 4333 the INEC line?', inec), 'private');
  assert.strictEqual(await savedAnswers.keep('Whose number is that?', inec, false, ['Who is 234-908-444-4333?']), 'private');
  assert.strictEqual(await savedAnswers.keep('Whose number is it?', { ...inec, understood_as: 'Whose number is 2349084444333?' }), 'private');
  assert.deepStrictEqual(await questions(), ['How do I call INEC?']);
});

test('a new answer is compared with the saved one that the person has read', () => {
  const saved = (text) => toSaved('Q?', reply(text), new Date('2027-01-02T09:00:00Z'));
  const change = (before, after) => changeSince(saved(before), reply(after));
  assert.strictEqual(change(DATE, 'The presidential election is on 16 January 2027'), 'same');
  assert.strictEqual(change(DATE, 'INEC will hold the presidential election on January 16, 2027.'), 'words');
  assert.strictEqual(change(DATE, 'The presidential election is on 20 February 2027.'), 'facts');
  assert.strictEqual(change('Collection ends on 31 March 2027.', 'Collection was extended from 31 March 2027 to 7 April 2027.'), 'facts');
  assert.strictEqual(change('Voting starts at 8:30.', 'Voting starts at 9:30.'), 'facts');
  assert.strictEqual(change('You can vote without it.', 'You can vote with it.'), 'facts');
  assert.strictEqual(changeSince(saved(DATE), reply('', { outcome: 'insufficient_evidence', statements: [] })), 'gone');
});

test('a saved answer goes when InfoTrust no longer finds it, and stays after a question back', async () => {
  await fresh();
  await savedAnswers.keep('When is the election?', reply(DATE));
  for (const outcome of ['needs_clarification', 'unavailable']) await savedAnswers.keep('When is the election?', reply('', { outcome, statements: [] }));
  assert.strictEqual((await questions()).length, 1);
  await savedAnswers.keep('When is the election?', reply('', { outcome: 'insufficient_evidence', statements: [] }));
  assert.deepStrictEqual(await questions(), []);
});

test('the old last day for voter cards is never kept, also not in place of a good answer', async () => {
  await fresh();
  await savedAnswers.keep('When does PVC collection end?', reply('PVC collection ends on 7 January 2027.'));
  assert.strictEqual(await savedAnswers.keep('When does PVC collection end?', reply('PVC collection will end on Thursday, 31st December, 2026.')), 'old-date');
  assert.deepStrictEqual(await questions(), []);
});

test('a question is found again, and one that is waiting can be sent or removed', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  assert.strictEqual((await savedAnswers.find('when is the presidential election')).kind, 'same');
  assert.strictEqual((await savedAnswers.find('What is the date of the presidential election?')).kind, 'similar');
  assert.strictEqual(await savedAnswers.find('When is the governorship election?'), null);
  await savedAnswers.wait('When is the governorship election?');
  assert.deepStrictEqual((await savedAnswers.waiting()).map((w) => [w.question, w.reason]), [['When is the governorship election?', 'no-answer']]);
  await savedAnswers.stopWaiting('When is the governorship election?');
  assert.deepStrictEqual(await savedAnswers.waiting(), []);
});

test('deleting removes questions, answers and waiting questions, but not the common answers', async () => {
  await fresh();
  await savedAnswers.keepCommon([{ id: 'hours.en', language: 'en', questions: ['What time do polls open?'], text: '8:30', english: '8:30', sources: [source()], recording_url: null }]);
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  await savedAnswers.wait('Who can vote?');
  assert.ok(await savedAnswers.deleteAll());
  assert.deepStrictEqual([await questions(), await savedAnswers.waiting()], [[], []]);
  assert.strictEqual((await savedAnswers.common()).length, 1);
});

// --- Back online ---

const NOW = () => Date.now();
const api = (more = {}) => {
  const log = { asked: [], checked: [] };
  return {
    log, common: async () => [],
    check: async (ids) => { log.checked.push(ids); return { gone: [], changed_at: null, now: new Date().toISOString() }; },
    ask: async (question) => { log.asked.push(question); return reply('The presidential election is on 20 February 2027.'); },
    ...more,
  };
};
const later = (days) => () => Date.now() + days * 86_400_000;

test('online again with nothing changed: the sources are checked and no question is sent', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  const server = api();
  await bringUpToDate(server, NOW);
  assert.deepStrictEqual(server.log, { asked: [], checked: [['s1']] });
  assert.deepStrictEqual(await questions(), ['When is the presidential election?']);
});

test('after a new approval, answers with a date are asked again and others are left alone', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  await savedAnswers.keep('Who can vote?', reply('Registered voters.'));
  const server = api({ check: async () => ({ gone: [], changed_at: new Date().toISOString(), now: new Date().toISOString() }) });
  await bringUpToDate(server, NOW);
  assert.deepStrictEqual(server.log.asked, ['When is the presidential election?']);
  const texts = (await savedAnswers.list()).map((answer) => answer.statements[0].text).sort();
  assert.deepStrictEqual(texts, ['Registered voters.', 'The presidential election is on 20 February 2027.']);
});

test('an answer with a date is asked again after a week, and after a day when the server cannot check', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  const weekly = api({ check: async () => ({ gone: [], changed_at: null, now: new Date(later(8)()).toISOString() }) });
  await bringUpToDate(weekly, later(8));
  assert.strictEqual(weekly.log.asked.length, 1);
  const missing = async () => { throw { statusCode: 404 }; };
  const old = api({ common: missing, check: missing });
  await bringUpToDate(old, NOW);
  assert.strictEqual(old.log.asked.length, 0);
  await bringUpToDate(old, later(2));
  assert.strictEqual(old.log.asked.length, 1);
});

test('a withdrawn or replaced source removes the answer and keeps the question', async () => {
  await fresh();
  await savedAnswers.keep('Who can vote?', reply('Registered voters.'));
  const server = api({ check: async () => ({ gone: ['s1'], changed_at: null, now: new Date().toISOString() }) });
  await bringUpToDate(server, NOW);
  assert.deepStrictEqual(await questions(), []);
  assert.deepStrictEqual((await savedAnswers.waiting()).map((w) => [w.question, w.reason]), [['Who can vote?', 'changed']]);
  assert.deepStrictEqual(server.log.asked, []);
});

test('a withdrawn source of an answer with a date: removed first, then replaced by the new answer', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  const check = async () => ({ gone: ['s1'], changed_at: null, now: new Date().toISOString() });
  await bringUpToDate(api({ check, ask: async () => { throw { statusCode: 503 }; } }), NOW);
  assert.deepStrictEqual(await questions(), []); // the old answer is gone although no new one came
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  await bringUpToDate(api({ check }), NOW);
  assert.deepStrictEqual((await savedAnswers.list()).map((a) => a.statements[0].text), ['The presidential election is on 20 February 2027.']);
  assert.deepStrictEqual(await savedAnswers.waiting(), []);
});

test('no answer any more removes the old one; a question back or a busy service does not', async () => {
  const check = async () => ({ gone: [], changed_at: new Date().toISOString(), now: new Date().toISOString() });
  for (const [outcome, left] of [['insufficient_evidence', 0], ['conflicting_evidence', 0], ['needs_clarification', 1], ['unavailable', 1]]) {
    await fresh();
    await savedAnswers.keep('When is the presidential election?', reply(DATE));
    await bringUpToDate(api({ check, ask: async () => reply('', { outcome, statements: [] }) }), NOW);
    assert.strictEqual((await questions()).length, left, outcome);
  }
});

test('at most five questions are asked each time, and none after the first failure', async () => {
  await fresh();
  for (let i = 0; i < 9; i++) await savedAnswers.keep(`When is election ${'x'.repeat(i + 1)}?`, reply(DATE));
  const check = async () => ({ gone: [], changed_at: new Date().toISOString(), now: new Date().toISOString() });
  const server = api({ check });
  await bringUpToDate(server, NOW);
  assert.strictEqual(server.log.asked.length, MAX_ASKED);
  let tried = 0;
  await bringUpToDate(api({ check, ask: async () => { tried += 1; throw { statusCode: 429 }; } }), NOW);
  assert.strictEqual(tried, 1);
  assert.strictEqual((await questions()).length, 9);
});

test('a question that is deleted while it is being asked again does not come back', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  const check = async () => ({ gone: [], changed_at: new Date().toISOString(), now: new Date().toISOString() });
  await bringUpToDate(api({ check, ask: async () => { await savedAnswers.deleteAll(); return reply('New. 20 February 2027.'); } }), NOW);
  assert.deepStrictEqual([await questions(), await savedAnswers.waiting()], [[], []]);
});

test('when the server cannot be reached, nothing changes', async () => {
  await fresh();
  await savedAnswers.keep('When is the presidential election?', reply(DATE));
  await bringUpToDate(api({ common: async () => { throw { statusCode: 0 }; } }), later(30));
  assert.deepStrictEqual(await questions(), ['When is the presidential election?']);
});
