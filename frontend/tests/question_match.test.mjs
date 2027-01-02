import test from 'node:test';
import assert from 'node:assert';
import { findQuestion, questionKey, similarQuestions } from '../src/lib/questionMatch.ts';

const SAME_MEANING = [
  // English, Pidgin, Hausa, Yoruba, Igbo
  ['When is the presidential election?', 'What is the date of the presidential election?'],
  ['When is the presidential election?', 'when will the 2027 presidential election be held'],
  ['When does PVC collection end?', 'What is the last day to collect my voter card?'],
  ['When does PVC collection end?', 'Deadline for collecting permanent voters card'],
  ['When is the presidential election?', 'When is the presidental election?'],
  ['When dem go do presidential election?', 'Wetin be the date of presidential election?'],
  ['Yaushe ne zaɓen shugaban ƙasa?', 'Wace rana ce za a yi zaɓen shugaban ƙasa?'],
  ['Ìgbà wo ni ìdìbò ààrẹ?', 'Ọjọ́ wo ni ìdìbò ààrẹ?'],
  ['Kedu mgbe a ga-eme ntuli aka onyeisi ala?', 'Kedu ụbọchị ntuli aka onyeisi ala?'],
];

const DIFFERENT = [
  // "not"
  ['Can I vote with a PVC?', 'Can I vote without a PVC?'],
  ['Who can vote?', 'Who can not vote?'],
  ['Who can vote?', "Who can't vote?"],
  ['I fit vote with PVC?', 'I no fit vote with PVC?'],
  ['Zan iya kaɗa ƙuri’a da PVC?', 'Zan iya kaɗa ƙuri’a ba tare da PVC ba?'],
  ['Ṣé mo lè dìbò pẹ̀lú PVC?', 'Ṣé mo lè dìbò láìsí PVC?'],
  ['Enwere m ike iji PVC tụọ vootu?', 'Enwere m ike ịtụ vootu na-enweghị PVC?'],
  // dates
  ['Is the presidential election on 16 January 2027?', 'Is the presidential election on 20 February 2027?'],
  ['When was the 2023 presidential election?', 'When is the presidential election?'],
  ['When is the 2023 presidential election?', 'When is the 2027 presidential election?'],
  // places
  ['Where do I collect my PVC in Lagos?', 'Where do I collect my PVC in Kano?'],
  ['Where do I collect my PVC in Surulere?', 'Where do I collect my PVC in Ikeja?'],
  ['Where do I collect my PVC?', 'Where do I collect my PVC in Kano?'],
  ['Where is my polling unit in Ondo?', 'Where is my polling unit in Edo?'],
  // elections
  ['When is the presidential election?', 'When is the governorship election?'],
  ['When is the election?', 'When is the presidential election?'],
  ['When dem go do presidential election?', 'When dem go do governorship election?'],
  ['Yaushe ne zaɓen shugaban ƙasa?', 'Yaushe ne zaɓen gwamna?'],
  ['Ìgbà wo ni ìdìbò ààrẹ?', 'Ìgbà wo ni ìdìbò gómìnà?'],
  ['Kedu mgbe a ga-eme ntuli aka onyeisi ala?', 'Kedu mgbe a ga-eme ntuli aka gọvanọ?'],
  ['When is the senate election?', 'When is the house of assembly election?'],
  // start and end, when and where
  ['When does PVC collection start?', 'When does PVC collection end?'],
  ['When can I collect my PVC?', 'Where can I collect my PVC?'],
  ['Ina zan karɓi katin zaɓe?', 'Yaushe zan karɓi katin zaɓe?'],
  ['How many people registered?', 'Who registered?'],
  // another thing altogether
  ['When does PVC collection end?', 'When does voter registration end?'],
  ['Who won the election in Lagos?', 'Who is the governor of Lagos?'],
];

test('the same words match, whatever the capitals, spaces and punctuation', () => {
  assert.strictEqual(questionKey('  When is the Presidential election ?'), questionKey('when is the presidential election'));
  assert.strictEqual(findQuestion('WHEN DOES PVC COLLECTION END', ['When does PVC collection end?'], (q) => [q]).kind, 'same');
});

test('a tone mark can change the meaning, so it is asked about and never taken as the same', () => {
  assert.notStrictEqual(questionKey('Ṣé mo lè kó PVC?'), questionKey('Ṣé mo lè kò PVC?'));
  assert.strictEqual(findQuestion('Igba wo ni idibo aare?', ['Ìgbà wo ni ìdìbò ààrẹ?'], (q) => [q]).kind, 'similar');
});

for (const [one, other] of SAME_MEANING) {
  test(`offered: “${one}” and “${other}”`, () => {
    assert.ok(similarQuestions(one, other));
    assert.ok(similarQuestions(other, one));
  });
}

for (const [one, other] of DIFFERENT) {
  test(`different: “${one}” and “${other}”`, () => {
    assert.ok(!similarQuestions(one, other));
    assert.ok(!similarQuestions(other, one));
    assert.strictEqual(findQuestion(one, [other], (q) => [q]), null);
  });
}

test('the same words win over a similar question, and nothing matches an empty list', () => {
  const saved = ['What is the date of the presidential election?', 'When is the presidential election?'];
  assert.deepStrictEqual(findQuestion('when is the presidential election', saved, (q) => [q]), { kind: 'same', item: saved[1] });
  assert.strictEqual(findQuestion('When is the presidential election?', [], (q) => [q]), null);
  assert.ok(!similarQuestions('Please tell me', 'What do you want?'));
});

test('in five languages, no wording of one common question is taken for another question', () => {
  const asked = {
    president: ['When is the presidential election?', 'When dem go do presidential election?', 'Wetin be the date of presidential election?', 'Yaushe ne zaɓen shugaban ƙasa?', 'Wace rana ce za a yi zaɓen shugaban ƙasa?', 'Ìgbà wo ni ìdìbò ààrẹ?', 'Ọjọ́ wo ni wọ́n máa dìbò yan ààrẹ?', 'Kedu mgbe a ga-eme ntuli aka onyeisi ala?', 'Kedu ụbọchị ntuli aka onyeisi ala?'],
    governor: ['When is the governorship election?', 'When governorship election go be?', 'Yaushe ne zaɓen gwamna?', 'Wace rana ce za a yi zaɓen gwamna?', 'Ìgbà wo ni ìdìbò gómìnà?', 'Ọjọ́ wo ni wọ́n máa dìbò yan gómìnà?', 'Kedu mgbe a ga-eme ntuli aka gọvanọ?', 'Kedu ụbọchị ntuli aka gọvanọ?'],
    hours: ['What time do polling units open?', 'Wetin time polling unit dey open?', 'Yaushe ake buɗe rumfunan zaɓe?', 'Ìgbà wo ni wọ́n máa ṣí ibùdó ìdìbò?', 'Kedu mgbe a na-emepe ebe ịtụ vootu?'],
    bring: ['What must I bring to vote?', 'Wetin I go carry go vote?', "Me zan zo da shi domin kaɗa ƙuri'a?", 'Kí ni mo gbọ́dọ̀ mú wá láti dìbò?', 'Gịnị ka m ga-ewete iji tụọ vootu?'],
    without: ['Can I vote without a PVC?', 'I fit vote without PVC?', "Zan iya kaɗa ƙuri'a ba tare da PVC ba?", 'Ṣé mo lè dìbò láìsí PVC?', 'Enwere m ike ịtụ vootu na-enweghị PVC?'],
    fingerprint: ['What if my fingerprint does not work?', 'If the machine no read my fingerprint nko?', "Idan na'urar ba ta karanta zanen yatsana ba fa?", 'Tí ẹ̀rọ náà kò bá ka ìka ọwọ́ mi ńkọ́?', 'Ọ bụrụ na igwe ahụ agụghị akara mkpịsị aka m?'],
    collectEnd: ['When does PVC collection end?', 'When PVC collection go end?', 'Yaushe za a daina karɓar katin zaɓe?', 'Ìgbà wo ni gbígba káàdì ìdìbò máa parí?', 'Kedu mgbe nnata kaadị ntuli aka ga-akwụsị?'],
    collectWhere: ['Where can I collect my PVC?', 'Where I go collect my PVC?', 'A ina zan karɓi katin zaɓe na?', 'Níbo ni mo ti lè gba káàdì ìdìbò mi?', 'Kedu ebe m ga-anata kaadị ntuli aka m?'],
  };
  const wrong = [];
  for (const [name, ones] of Object.entries(asked))
    for (const [otherName, others] of Object.entries(asked))
      if (name !== otherName) for (const one of ones) for (const other of others) if (similarQuestions(one, other)) wrong.push([one, other]);
  assert.deepStrictEqual(wrong, []);
});
