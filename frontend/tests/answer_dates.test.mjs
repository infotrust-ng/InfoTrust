import test from 'node:test';
import assert from 'node:assert';
import { daysIn, daysThatPassed, givesOldCollectionDay, sayDate, sayDay, todayInNigeria } from '../src/lib/answerDates.ts';
import { looksPrivate } from '../src/lib/privateNumbers.ts';

const SAVED = '2026-12-30T10:00:00Z';
const passed = (text, now) => daysThatPassed([text], SAVED, new Date(now));

test('dates are read however INEC or the answer writes them', () => {
  for (const text of ['on 7 January 2027', 'Thursday, the 7th of January 2027', 'Thursday, 7th January, 2027', 'January 7, 2027', 'January 7th 2027', '2027-01-07', '07/01/2027', '7 Jan 2027', 'on 7 January'])
    assert.deepStrictEqual(daysIn(text, new Date(SAVED)), ['2027-01-07'], text);
  assert.deepStrictEqual(daysIn('registration ends in January 2027'), ['2027-01-31']);
  assert.deepStrictEqual(daysIn('31 February 2027, 8:30 in the morning, 2027, 93,469,008 voters, you may 5 times'), []);
});

test('the last day counts until midnight in Nigeria', () => {
  const text = 'PVC collection ends on 7 January 2027.';
  assert.deepStrictEqual(passed(text, '2027-01-07T22:30:00Z'), { lastDay: null, day: null }); // 23:30 in Lagos
  assert.deepStrictEqual(passed(text, '2027-01-07T23:30:00Z'), { lastDay: '2027-01-07', day: null }); // 00:30 on the 8th
  assert.strictEqual(todayInNigeria(new Date('2027-01-07T23:30:00Z')), '2027-01-08');
});

test('in an extension only the new last day counts', () => {
  const text = 'INEC extended PVC collection from Thursday, 31 December 2026 to Thursday, 7 January 2027.';
  assert.strictEqual(passed(text, '2027-01-03T12:00:00Z').lastDay, null);
  assert.strictEqual(passed(text, '2027-01-08T12:00:00Z').lastDay, '2027-01-07');
});

test('an election that is over is said, and a date about the past is not a deadline', () => {
  assert.deepStrictEqual(passed('The presidential election is on 16 January 2027.', '2027-01-17T09:00:00Z'), { lastDay: null, day: '2027-01-16' });
  assert.deepStrictEqual(passed('The Electoral Act was signed on 18 February 2026.', '2027-01-17T09:00:00Z'), { lastDay: null, day: null });
  assert.deepStrictEqual(passed('The presidential election is on 16 January 2027. The governorship election is on 6 February 2027.', '2027-01-20T09:00:00Z'), { lastDay: null, day: '2027-01-16' });
});

test('days are written out plainly', () => {
  assert.strictEqual(sayDay('2027-01-07'), '7 January 2027');
  assert.strictEqual(sayDate('2027-01-01T23:30:00Z'), '2 January 2027');
});

test('an answer that gives 31 December as the last day to collect a voter card is never kept', () => {
  const old = [
    ['When does PVC collection end?', 'PVC collection will end on Thursday, 31st December, 2026.'],
    ['When does PVC collection end?', 'The last day is December 31, 2026.'],
    ['When does PVC collection end?', 'It ends at the end of December.'],
    ['Where can I collect my PVC?', "You can collect it at INEC's local government office until 31/12/2026."],
    ['When PVC collection go end?', 'It will end on 31 December.'],
    ['Yaushe za a daina karɓar katin zaɓe?', 'It ends on 31 December 2026.'],
    ['Ìgbà wo ni gbígba káàdì ìdìbò máa parí?', 'It ends on 31 December 2026.'],
    ['Kedu mgbe nnata kaadị ntuli aka ga-akwụsị?', 'It ends on 31 December 2026.'],
    ['What is the deadline?', 'Collection of voter cards closes on 31 Dec 2026.'],
  ];
  for (const [question, text] of old) assert.ok(givesOldCollectionDay(question, [text]), `${question} ${text}`);
  assert.ok(!givesOldCollectionDay('When does PVC collection end?', ['It was extended from 31 December 2026 to 7 January 2027.']));
  assert.ok(!givesOldCollectionDay('When does PVC collection end?', ['It ends on 7 January 2027.']));
  assert.ok(!givesOldCollectionDay('When do parties submit accounts?', ['By 31 December 2026.']));
});

test('phone numbers, NINs and voter card numbers are spotted', () => {
  for (const text of ['My number is 08031234567', 'call 0803 123 4567', '+234 803-123-4567', '(0803) 123 4567', 'NIN 12345678901 is it valid?', '123 4567 8901', 'my nin is 12345', 'VIN: 90F5B0C71A295637482', 'card 90F5 B0C7 1A29 5637 482', '90f5-b0c7-1a29-5637-482', 'my voter card number 123456', 'zero eight zero three one two three four five six seven', '０８０３１２３４５６７'])
    assert.ok(looksPrivate(text), text);
});

test('ordinary election questions and answers are not taken for private numbers', () => {
  for (const text of ['When is the 2027 presidential election?', 'Do I need my NIN for the 2027 election?', 'Is my phone allowed on 16 January 2027?', 'From 2026-12-14 to 2026-12-31', 'from 14/12/2026 to 31/12/2026', 'There are 93,469,008 registered voters and 176,846 polling units.', 'Voting starts at 8:30 and ends at 2:30.', 'Polling unit 25-11-04-021', 'What does this that with from 2027 mean for voter card numbers?', 'one two three'])
    assert.ok(!looksPrivate(text), text);
});
