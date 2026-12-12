import test from 'node:test';
import assert from 'node:assert';
import {
  MEDIA_RULES,
  POLL_TOTAL_BUDGET_MS,
  STAGE_STEPS,
  accuracyLine,
  acceptAttribute,
  attributionCheckLine,
  attributionText,
  buildMediaPayload,
  checkedProposition,
  expectedDurationHint,
  formatElapsed,
  formatEvidenceDate,
  groupEvidenceByStance,
  nonFactualExplanation,
  preliminaryFindingText,
  stageProgressMessage,
  structureBadges,
  trackerPollDelayMs,
  validationSummary,
  verdictCategoryText,
  buildSubmissionPayload,
  describeSubmissionError,
  extractionStatusMessage,
  formatProvenance,
  formatTimestamp,
  isMediaKind,
  isSafeDownloadHref,
  isSafeHttpUrl,
  parseRetryAfter,
  pollDelayMs,
  pollSchedule,
  preliminaryLabelText,
  resolveMediaType,
  resolveStage,
  shouldKeepPolling,
  stepIndexForStage,
  submissionErrorMessage,
  validateDuration,
  validateMediaFile,
} from '../src/services/mediaSubmission.ts';

const MiB = 1024 * 1024;

test('size limits mirror the server settings', () => {
  assert.strictEqual(MEDIA_RULES.image.maxBytes, 10 * MiB);
  assert.strictEqual(MEDIA_RULES.pdf.maxBytes, 15 * MiB);
  assert.strictEqual(MEDIA_RULES.audio.maxBytes, 10 * MiB);
  assert.strictEqual(MEDIA_RULES.video.maxBytes, 14 * MiB);
  assert.strictEqual(MEDIA_RULES.audio.maxDurationMs, 300_000);
  assert.strictEqual(MEDIA_RULES.video.maxDurationMs, 180_000);
  assert.strictEqual(MEDIA_RULES.image.maxDurationMs, undefined);
});

test('accept attributes list the allowed formats only', () => {
  assert.match(acceptAttribute('image'), /image\/png/);
  assert.match(acceptAttribute('image'), /\.webp/);
  assert.doesNotMatch(acceptAttribute('image'), /gif|svg/);
  assert.match(acceptAttribute('pdf'), /application\/pdf/);
  for (const ext of ['.webm', '.ogg', '.mp3', '.wav', '.m4a', '.flac']) assert.ok(acceptAttribute('audio').includes(ext), ext);
  assert.doesNotMatch(acceptAttribute('audio'), /video\//);
  for (const ext of ['.mp4', '.webm', '.mov']) assert.ok(acceptAttribute('video').includes(ext), ext);
  assert.match(acceptAttribute('video'), /video\/quicktime/);
});

test('MIME/extension mapping normalises browser types', () => {
  assert.strictEqual(resolveMediaType('image', 'a.jpg', 'image/jpeg'), 'image/jpeg');
  assert.strictEqual(resolveMediaType('image', 'a.JPG', ''), 'image/jpeg');
  assert.strictEqual(resolveMediaType('image', 'a.gif', 'image/gif'), null);
  assert.strictEqual(resolveMediaType('image', 'a.png', 'image/gif'), null, 'known mismatching type rejected');
  assert.strictEqual(resolveMediaType('pdf', 'doc.pdf', 'application/octet-stream'), 'application/pdf');
  assert.strictEqual(resolveMediaType('audio', 'note.webm', 'audio/webm;codecs=opus'), 'audio/webm');
  assert.strictEqual(resolveMediaType('audio', 'note.webm', 'video/webm'), 'audio/webm');
  assert.strictEqual(resolveMediaType('audio', 'v.m4a', 'audio/x-m4a'), 'audio/mp4');
  assert.strictEqual(resolveMediaType('audio', 's.mp3', 'audio/mp3'), 'audio/mpeg');
  assert.strictEqual(resolveMediaType('audio', 's.wav', 'audio/x-wav'), 'audio/wav');
  assert.strictEqual(resolveMediaType('audio', 's.flac', ''), 'audio/flac');
  assert.strictEqual(resolveMediaType('video', 'clip.mov', 'video/quicktime'), 'video/quicktime');
  assert.strictEqual(resolveMediaType('video', 'clip.mp4', ''), 'video/mp4');
  assert.strictEqual(resolveMediaType('video', 'clip.avi', 'video/x-msvideo'), null);
});

test('validateMediaFile enforces type and size with clear messages', () => {
  const ok = validateMediaFile('image', { name: 'shot.png', size: 1000, type: 'image/png' });
  assert.deepStrictEqual(ok, { ok: true, mediaType: 'image/png' });

  const big = validateMediaFile('image', { name: 'big.png', size: 10 * MiB + 1, type: 'image/png' });
  assert.strictEqual(big.ok, false);
  assert.match(big.error, /10\.0 MB/);

  const vid = validateMediaFile('video', { name: 'v.mp4', size: 14 * MiB, type: 'video/mp4' });
  assert.strictEqual(vid.ok, true, 'exactly at the limit is allowed');
  assert.strictEqual(validateMediaFile('video', { name: 'v.mp4', size: 14 * MiB + 1, type: 'video/mp4' }).ok, false);
  assert.strictEqual(validateMediaFile('pdf', { name: 'p.pdf', size: 15 * MiB + 1, type: 'application/pdf' }).ok, false);

  const bad = validateMediaFile('audio', { name: 'x.exe', size: 10, type: 'application/x-msdownload' });
  assert.strictEqual(bad.ok, false);
  assert.match(bad.error, /not a supported audio format/);

  const empty = validateMediaFile('pdf', { name: 'p.pdf', size: 0, type: 'application/pdf' });
  assert.strictEqual(empty.ok, false);
  assert.match(empty.error, /empty/);
});

test('validateDuration applies audio 5 min and video 3 min limits', () => {
  assert.strictEqual(validateDuration('audio', 300_000), null);
  assert.match(validateDuration('audio', 300_001), /5 minutes/);
  assert.strictEqual(validateDuration('video', 180_000), null);
  assert.match(validateDuration('video', 181_000), /03:01.*3 minutes/);
  assert.match(validateDuration('video', null), /could not read the length/);
  assert.match(validateDuration('audio', Infinity), /could not read the length/);
  assert.strictEqual(validateDuration('image', null), null);
});

test('buildMediaPayload sends duration_ms only for audio/video', async () => {
  assert.deepStrictEqual(buildMediaPayload('audio', { name: 'n.webm', mediaType: 'audio/webm', durationMs: 1234.6 }, 'QUJD'), {
    type: 'audio',
    filename: 'n.webm',
    media_type: 'audio/webm',
    content_base64: 'QUJD',
    duration_ms: 1235,
  });
  const img = buildMediaPayload('image', { name: 'a.png', mediaType: 'image/png', durationMs: 5 }, 'QUJD');
  assert.strictEqual('duration_ms' in img, false);

  const media = { file: {}, name: 'v.mp4', size: 3, mediaType: 'video/mp4', durationMs: 9000, recorded: false };
  const body = await buildSubmissionPayload(
    { type: 'video', text: '', url: '', language: 'en', media },
    async () => 'Zm9v'
  );
  assert.strictEqual(body.type, 'video');
  assert.strictEqual(body.duration_ms, 9000);
  await assert.rejects(
    buildSubmissionPayload({ type: 'audio', text: '', url: '', language: 'en', media: null }, async () => ''),
    /Choose an audio file/
  );
  await assert.rejects(
    buildSubmissionPayload({ type: 'url', text: '', url: 'javascript:alert(1)', language: 'en', media: null }),
    /http/
  );
  assert.deepStrictEqual(
    await buildSubmissionPayload({ type: 'text', text: 'INEC said X', url: '', language: 'ha', media: null }),
    { type: 'text', text: 'INEC said X', language: 'ha' }
  );
});

test('provenance formatting', () => {
  assert.strictEqual(formatTimestamp(0), '00:00');
  assert.strictEqual(formatTimestamp(65_400), '01:05');
  assert.strictEqual(formatTimestamp(3_725_000), '1:02:05');
  assert.strictEqual(
    formatProvenance({ kind: 'timestamp', start_ms: 1200, end_ms: 5400, approximate: true }),
    'At 00:01–00:05 (approx.)'
  );
  assert.strictEqual(formatProvenance({ kind: 'timestamp', start_ms: 61_000 }), 'At 01:01 (approx.)');
  assert.strictEqual(
    formatProvenance({ kind: 'region', page: 2, box: [0, 0, 1, 1], description: 'caption under photo', approximate: true }),
    'Page 2: caption under photo (approx.)'
  );
  assert.strictEqual(formatProvenance({ kind: 'region', description: 'banner text' }), 'banner text (approx.)');
  assert.strictEqual(formatProvenance({ kind: 'text_span', start: 10, end: 80 }), 'Characters 10–80 of the submitted text');
  assert.strictEqual(formatProvenance(null), null);
  assert.strictEqual(formatProvenance({ kind: 'unknown' }), null);
});

test('only http/https URLs are treated as safe links', () => {
  assert.ok(isSafeHttpUrl('https://inecnigeria.org/x'));
  assert.ok(isSafeHttpUrl('http://example.org'));
  for (const bad of ['javascript:alert(1)', 'data:text/html,hi', 'ftp://x.org', '/relative', '', null, 42, 'vbscript:x']) {
    assert.strictEqual(isSafeHttpUrl(bad), false, String(bad));
  }
  assert.ok(isSafeDownloadHref('/api/v1/submissions/1/download'));
  assert.strictEqual(isSafeDownloadHref('//evil.example/x'), false);
  assert.strictEqual(isSafeDownloadHref('javascript:alert(1)'), false);
});

test('poll backoff goes 2s → 10s and fits a ~5 minute budget', () => {
  assert.deepStrictEqual([0, 1, 2, 3, 4, 5, 20].map(pollDelayMs), [2000, 3000, 4500, 6750, 10000, 10000, 10000]);
  const schedule = pollSchedule();
  const total = schedule.reduce((a, b) => a + b, 0);
  assert.ok(total <= POLL_TOTAL_BUDGET_MS);
  assert.ok(total > POLL_TOTAL_BUDGET_MS - 10000);
  assert.ok(schedule.every((d) => d >= 2000 && d <= 10000));
});

test('stage mapping prefers server stage and falls back to status', () => {
  assert.strictEqual(resolveStage('retrieving_evidence', 'processing'), 'retrieving_evidence');
  assert.strictEqual(resolveStage(undefined, 'processing'), 'extracting');
  assert.strictEqual(resolveStage(null, 'received'), 'queued');
  assert.strictEqual(resolveStage('bogus', 'rejected'), 'failed');
  assert.strictEqual(resolveStage(null, 'awaiting_review'), 'awaiting_review');
  assert.deepStrictEqual(
    STAGE_STEPS.map((s) => s.label),
    ['Uploaded', 'Extracting claims', 'Retrieving evidence', 'Assessing', 'Awaiting human review', 'Completed']
  );
  assert.strictEqual(stepIndexForStage('queued'), 0);
  assert.strictEqual(stepIndexForStage('assessing'), 3);
  assert.strictEqual(stepIndexForStage('completed'), 5);
  assert.strictEqual(stepIndexForStage('failed'), 5);
});

test('polling stops on terminal stages and once preliminary checks settle', () => {
  assert.strictEqual(shouldKeepPolling(null), true);
  assert.strictEqual(shouldKeepPolling({ status: 'processing', stage: 'assessing' }), true);
  assert.strictEqual(shouldKeepPolling({ status: 'failed', stage: 'failed' }), false);
  assert.strictEqual(shouldKeepPolling({ status: 'completed' }), false);
  const pending = { claims: [{ claim_id: 'c', claim_text: 't', preliminary: { status: 'pending' } }] };
  const done = { claims: [{ claim_id: 'c', claim_text: 't', preliminary: { status: 'available' } }] };
  assert.strictEqual(shouldKeepPolling({ status: 'awaiting_review', stage: 'awaiting_review', analysis: pending }), true);
  assert.strictEqual(shouldKeepPolling({ status: 'awaiting_review', stage: 'awaiting_review', analysis: done }), false);
});

test('server errors map to clear messages, including Retry-After', () => {
  assert.match(describeSubmissionError({ statusCode: 413 }), /too large/);
  assert.match(describeSubmissionError({ statusCode: 415, message: 'unsupported media' }), /format/);
  assert.match(describeSubmissionError({ statusCode: 422, message: 'audio exceeds the 300000 ms limit' }), /300000 ms/);
  assert.match(describeSubmissionError({ statusCode: 429, retryAfter: '120' }), /2 minutes/);
  assert.match(describeSubmissionError({ statusCode: 429, retryAfter: '30' }), /30 seconds/);
  assert.match(describeSubmissionError({ statusCode: 429 }), /wait/);
  assert.match(describeSubmissionError({ statusCode: 503 }), /temporarily unavailable/);
  assert.strictEqual(parseRetryAfter('7'), 7);
  assert.strictEqual(parseRetryAfter(new Date(10_000 + 5_000).toUTCString(), 10_000), 5);
  assert.strictEqual(parseRetryAfter('soon'), null);
  assert.match(submissionErrorMessage(new Error('Choose a file')), /Choose a file/);
  assert.match(submissionErrorMessage({ statusCode: 429, message: 'x', retryAfter: '1' }), /1 second\b/);
});

test('extraction outcomes are described honestly and labels are never final', () => {
  assert.match(extractionStatusMessage('no_claims'), /No checkable factual claims/);
  assert.match(extractionStatusMessage('abstained'), /did not guess/);
  assert.match(extractionStatusMessage('failed', 'Provider timeout.'), /failed.*Provider timeout\./);
  assert.match(extractionStatusMessage('unsupported'), /cannot be checked automatically/);
  assert.strictEqual(extractionStatusMessage('ok'), null);
  assert.strictEqual(preliminaryLabelText('INSUFFICIENT_EVIDENCE'), 'Insufficient evidence');
  assert.strictEqual(preliminaryLabelText(null), 'No label yet');
  assert.ok(isMediaKind('video') && isMediaKind('audio') && !isMediaKind('text') && !isMediaKind('url'));
});

// --- Fact-check result presentation (FE-FC) ---------------------------------

const CATEGORIES = [
  'supported',
  'false',
  'misleading',
  'partially_true',
  'outdated',
  'unverified',
  'conflicting',
  'not_fact_checkable',
  'something_new',
];

test('preliminary finding wording never claims a final verdict, true or false', () => {
  for (const c of CATEGORIES) {
    const text = preliminaryFindingText(c);
    assert.ok(text.startsWith('Preliminary finding: '), text);
    assert.doesNotMatch(text, /verdict|\btrue\b|\bfalse\b/i, `${c}: ${text}`);
    assert.doesNotMatch(accuracyLine({ status: 'available', verdict_category: c }), /verdict|\btrue\b|\bfalse\b/i);
  }
  assert.strictEqual(verdictCategoryText('false'), 'Contradicted by the sources checked');
  assert.strictEqual(preliminaryFindingText(null), null);
  assert.strictEqual(preliminaryFindingText(''), null);
});

test('evidence is grouped by stance in a fixed order, unknown stance becomes context', () => {
  const groups = groupEvidenceByStance([
    { title: 'A', stance: 'context' },
    { title: 'B', stance: 'contradicts' },
    { title: 'C', stance: 'supports' },
    { title: 'D', stance: 'weird' },
    { title: 'E', stance: 'outdated' },
    { title: 'F', stance: 'SUPPORTS' },
    { title: 'G', stance: 'partial' },
    null,
  ]);
  assert.deepStrictEqual(
    groups.map((g) => [g.label, g.items.map((i) => i.title)]),
    [
      ['Supports', ['C', 'F']],
      ['Contradicts', ['B']],
      ['Partial', ['G']],
      ['Context', ['A', 'D']],
      ['Outdated', ['E']],
    ]
  );
  assert.deepStrictEqual(groupEvidenceByStance(undefined), []);
  assert.deepStrictEqual(groupEvidenceByStance([{ title: 'x', stance: 'supports' }]).map((g) => g.stance), ['supports']);
});

test('evidence dates are shown only when valid', () => {
  assert.strictEqual(formatEvidenceDate('2026-12-11T09:30:00Z'), '11 Dec 2026');
  assert.strictEqual(formatEvidenceDate('2027-02-01'), '1 Feb 2027');
  assert.strictEqual(formatEvidenceDate(null), null);
  assert.strictEqual(formatEvidenceDate('not a date'), null);
});

test('validation summary counts verified and rejected quotes', () => {
  assert.strictEqual(validationSummary({ quotes_verified: 2, quotes_rejected: 0 }), '2 quotes verified against sources');
  assert.strictEqual(
    validationSummary({ quotes_verified: 1, quotes_rejected: 1, grounding: 'disagrees' }),
    '1 quote verified against sources · 1 quote rejected (not found in the source) · Official record data disagrees; sent to a reviewer'
  );
  assert.strictEqual(validationSummary({ grounding: 'agrees' }), 'Official record data agrees');
  assert.strictEqual(validationSummary({ grounding: 'not_applicable' }), null);
  assert.strictEqual(validationSummary(null), null);
});

test('attribution line is separate from the accuracy line', () => {
  assert.strictEqual(
    attributionCheckLine('INEC', 'statement_found_in_source'),
    'Did INEC say this? — Found in an INEC source'
  );
  assert.strictEqual(attributionCheckLine('Senate', 'statement_found_in_source'), 'Did Senate say this? — Found in a Senate source');
  assert.strictEqual(attributionCheckLine('INEC', 'not_found'), 'Did INEC say this? — Not found in the INEC sources checked');
  assert.strictEqual(attributionCheckLine('INEC', null), 'Did INEC say this? — Not checked');
  assert.strictEqual(attributionCheckLine('INEC', 'whatever'), 'Did INEC say this? — Not checked');
  assert.strictEqual(attributionCheckLine(null, 'not_found'), null);
  assert.strictEqual(attributionCheckLine('  ', 'not_found'), null);
  assert.strictEqual(
    accuracyLine({ status: 'available', verdict_category: 'unverified' }),
    'Is it accurate? — Not enough evidence found yet (preliminary)'
  );
  assert.strictEqual(accuracyLine({ status: 'pending' }), 'Is it accurate? — Still being checked');
  assert.match(accuracyLine({ status: 'unavailable' }), /reviewer will assess/);
});

test('claim structure: attribution, proposition, badges and non-factual explanation', () => {
  assert.strictEqual(attributionText({ speaker: 'INEC', attribution: 'reported_speech' }), 'Statement attributed to INEC');
  assert.strictEqual(attributionText({ speaker: 'INEC', attribution: 'direct_quote' }), 'Direct quote attributed to INEC');
  assert.strictEqual(attributionText({ speaker: null }), null);
  assert.strictEqual(
    checkedProposition('INEC says the election is on 20 Feb.', { proposition: 'The election is on 20 Feb' }),
    'The election is on 20 Feb'
  );
  assert.strictEqual(checkedProposition('The election is on 20 Feb.', { proposition: 'the election is on 20 Feb' }), null);
  assert.strictEqual(checkedProposition('x', null), null);
  assert.deepStrictEqual(structureBadges({ negated: true, modality: 'conditional' }), ['Negative statement ("not")', 'Conditional']);
  assert.deepStrictEqual(structureBadges({ negated: false, modality: 'asserted' }), []);
  for (const s of [{ kind: 'opinion' }, { kind: 'prediction' }, { kind: 'factual', modality: 'conditional' }]) {
    const msg = nonFactualExplanation({ modality: 'asserted', ...s });
    assert.match(msg, /^Not fact-checkable/);
    assert.match(msg, /opinion|prediction|conditional/);
  }
  assert.strictEqual(nonFactualExplanation({ kind: 'factual', modality: 'asserted' }), null);
  assert.strictEqual(nonFactualExplanation(null), null);
});

test('elapsed time formatting', () => {
  assert.strictEqual(formatElapsed(0), '0 s');
  assert.strictEqual(formatElapsed(7_900), '7 s');
  assert.strictEqual(formatElapsed(65_000), '1 min 05 s');
  assert.strictEqual(formatElapsed(-5), '0 s');
  assert.strictEqual(formatElapsed(Number.NaN), '0 s');
});

test('progress messages exist for every stage and the hint depends on the type', () => {
  for (const st of ['queued', 'extracting', 'retrieving_evidence', 'assessing', 'awaiting_review', 'completed', 'failed']) {
    const msg = stageProgressMessage(st);
    assert.ok(typeof msg === 'string' && msg.length > 10, st);
    assert.doesNotMatch(msg, /verdict/i);
  }
  assert.match(stageProgressMessage('extracting'), /claims/);
  assert.match(stageProgressMessage('awaiting_review'), /reviewer/);
  assert.strictEqual(expectedDurationHint('video'), 'Media checks usually take 10–30 seconds.');
  assert.match(expectedDurationHint('text'), /few seconds/);
});

test('polling stays at or under 2 s while processing in the first 60 s', () => {
  for (let a = 0; a < 30; a++) {
    assert.ok(trackerPollDelayMs(a, 'extracting', 10_000) <= 2000);
    assert.ok(trackerPollDelayMs(a, 'assessing', 59_000) <= 2000);
  }
  assert.strictEqual(trackerPollDelayMs(10, 'assessing', 61_000), 10_000);
  assert.strictEqual(trackerPollDelayMs(10, 'awaiting_review', 5_000), 10_000);
  assert.strictEqual(trackerPollDelayMs(1, 'awaiting_review', 5_000), 3000);
});
