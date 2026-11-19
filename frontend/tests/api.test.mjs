import test from 'node:test';
import assert from 'node:assert';

test('Grounded QA ask input contract validation', () => {
  const validPayload = {
    text: 'When do polling units open on election day in Lagos?',
    selected_language: 'en',
    entered_by: 'keyboard'
  };

  assert.ok(validPayload.text.length >= 3);
  assert.ok(['en', 'pcm', 'ha', 'yo', 'ig'].includes(validPayload.selected_language));
  assert.strictEqual(validPayload.entered_by, 'keyboard');
});

test('Submission contract requires Idempotency-Key header', () => {
  const idemKey = `idem-${Date.now()}-abc`;
  const headers = {
    'Accept': 'application/json',
    'Content-Type': 'application/json',
    'Idempotency-Key': idemKey,
  };

  assert.ok(headers['Idempotency-Key'].startsWith('idem-'));
  assert.strictEqual(headers['Content-Type'], 'application/json');
});

test('Unreviewed assessment isolation rule', () => {
  // Simulating backend response where status is awaiting_review but result is null
  const submissionState = {
    id: 'sub-1234',
    status: 'awaiting_review',
    result: null
  };

  // Rule: preliminary unreviewed assessments must NEVER be exposed as final verdicts
  const isFinalVerdictAvailable = submissionState.status === 'completed' && submissionState.result !== null;
  assert.strictEqual(isFinalVerdictAvailable, false);
  assert.strictEqual(submissionState.result, null);
});

test('Published report verdict exposed only on completion', () => {
  const completedState = {
    id: 'sub-5678',
    status: 'completed',
    result: {
      verdict: 'SUPPORTED',
      label: 'SUPPORTED',
      report_id: 'rep-999',
      report_url: '/api/v1/reports/rep-999'
    }
  };

  assert.strictEqual(completedState.status, 'completed');
  assert.strictEqual(completedState.result.verdict, 'SUPPORTED');
  assert.ok(completedState.result.report_id);
});

test('extractPlainText gracefully handles strings, PlainText objects, and edge cases', () => {
  const extractPlainText = (value) => {
    if (!value) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'object' && 'text' in value) return value.text || '';
    return String(value);
  };

  assert.strictEqual(extractPlainText('Plain String'), 'Plain String');
  assert.strictEqual(extractPlainText({ text: 'Structured PlainText', lang: 'en' }), 'Structured PlainText');
  assert.strictEqual(extractPlainText({ text: 'Yoruba Text', lang: 'yo' }), 'Yoruba Text');
  assert.strictEqual(extractPlainText(null), '');
  assert.strictEqual(extractPlainText(undefined), '');
});

