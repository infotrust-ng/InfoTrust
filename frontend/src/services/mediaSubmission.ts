// Pure helpers for multimodal claim submission (validation, provenance
// formatting, polling schedule, stage mapping, error copy). Kept free of React
// and of runtime imports so node can unit-test them directly. The only
// browser-dependent helpers (`measureMediaDuration`, `readFileAsBase64`) touch
// the DOM lazily, inside the function body.
import type {
  AnalysedClaim,
  ClaimStructure,
  CreateSubmissionPayload,
  ClaimProvenance,
  EvidenceStance,
  PreliminaryAssessment,
  PreliminaryEvidence,
  PreliminaryValidation,
  MediaExtractionStatus,
  SubmissionResult,
  SubmissionStage,
  SubmissionStatus,
  SubmissionType,
} from '../types/api';

export type MediaKind = 'image' | 'pdf' | 'audio' | 'video';

const MiB = 1024 * 1024;

export interface MediaRule {
  label: string;
  maxBytes: number;
  maxDurationMs?: number;
  /** extension (no dot, lower case) -> canonical MIME type sent to the server */
  extensions: Record<string, string>;
  /** browser-reported MIME (without parameters) -> canonical MIME type */
  mimeAliases: Record<string, string>;
  formatsLabel: string;
}

// Mirrors backend settings media_max_* (server remains authoritative).
export const MEDIA_RULES: Record<MediaKind, MediaRule> = {
  image: {
    label: 'image',
    maxBytes: 10 * MiB,
    extensions: { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp' },
    mimeAliases: { 'image/png': 'image/png', 'image/jpeg': 'image/jpeg', 'image/jpg': 'image/jpeg', 'image/webp': 'image/webp' },
    formatsLabel: 'PNG, JPEG or WebP',
  },
  pdf: {
    label: 'PDF',
    maxBytes: 15 * MiB,
    extensions: { pdf: 'application/pdf' },
    mimeAliases: { 'application/pdf': 'application/pdf', 'application/x-pdf': 'application/pdf' },
    formatsLabel: 'PDF',
  },
  audio: {
    label: 'audio',
    maxBytes: 10 * MiB,
    maxDurationMs: 5 * 60 * 1000,
    extensions: {
      webm: 'audio/webm',
      weba: 'audio/webm',
      ogg: 'audio/ogg',
      oga: 'audio/ogg',
      opus: 'audio/ogg',
      mp3: 'audio/mpeg',
      wav: 'audio/wav',
      m4a: 'audio/mp4',
      aac: 'audio/aac',
      flac: 'audio/flac',
    },
    mimeAliases: {
      'audio/webm': 'audio/webm',
      'video/webm': 'audio/webm', // browsers often label .webm voice notes as video
      'audio/ogg': 'audio/ogg',
      'audio/opus': 'audio/ogg',
      'application/ogg': 'audio/ogg',
      'audio/mpeg': 'audio/mpeg',
      'audio/mp3': 'audio/mpeg',
      'audio/wav': 'audio/wav',
      'audio/x-wav': 'audio/wav',
      'audio/wave': 'audio/wav',
      'audio/vnd.wave': 'audio/wav',
      'audio/mp4': 'audio/mp4',
      'audio/x-m4a': 'audio/mp4',
      'audio/m4a': 'audio/mp4',
      'audio/aac': 'audio/aac',
      'audio/flac': 'audio/flac',
      'audio/x-flac': 'audio/flac',
    },
    formatsLabel: 'WebM, OGG/Opus, MP3, WAV, M4A or FLAC',
  },
  video: {
    label: 'video',
    maxBytes: 14 * MiB,
    maxDurationMs: 3 * 60 * 1000,
    extensions: { mp4: 'video/mp4', m4v: 'video/mp4', webm: 'video/webm', mov: 'video/quicktime' },
    mimeAliases: { 'video/mp4': 'video/mp4', 'video/webm': 'video/webm', 'video/quicktime': 'video/quicktime' },
    formatsLabel: 'MP4, WebM or MOV',
  },
};

export function isMediaKind(type: SubmissionType | string): type is MediaKind {
  return type === 'image' || type === 'pdf' || type === 'audio' || type === 'video';
}

/** Value for the file input's `accept` attribute (MIME types plus extensions). */
export function acceptAttribute(kind: MediaKind): string {
  const rule = MEDIA_RULES[kind];
  const mimes = Object.keys(rule.mimeAliases).filter((m) => !(kind === 'audio' && m === 'video/webm'));
  const exts = Object.keys(rule.extensions).map((e) => `.${e}`);
  return [...mimes, ...exts].join(',');
}

export function fileExtension(name: string): string {
  const idx = name.lastIndexOf('.');
  if (idx <= 0 || idx === name.length - 1) return '';
  return name.slice(idx + 1).toLowerCase();
}

/**
 * Canonical MIME type for a file of the given kind, or null when neither the
 * browser-reported type nor the extension is an accepted format.
 */
export function resolveMediaType(kind: MediaKind, name: string, browserType: string | null | undefined): string | null {
  const rule = MEDIA_RULES[kind];
  const base = (browserType || '').split(';')[0].trim().toLowerCase();
  if (base && rule.mimeAliases[base]) return rule.mimeAliases[base];
  const ext = fileExtension(name);
  if (ext && rule.extensions[ext]) {
    // A known-but-different browser type (e.g. "image/gif") is a mismatch, but
    // an empty or generic type is common for some formats; trust the extension.
    if (!base || base === 'application/octet-stream') return rule.extensions[ext];
    return null;
  }
  return null;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < MiB) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / MiB).toFixed(1)} MB`;
}

/** mm:ss (or h:mm:ss) for a millisecond offset. */
export function formatTimestamp(ms: number): string {
  const total = Math.max(0, Math.floor((Number.isFinite(ms) ? ms : 0) / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${String(m).padStart(2, '0')}:${ss}`;
}

export function formatDurationLimit(ms: number): string {
  const minutes = ms / 60000;
  return Number.isInteger(minutes) ? `${minutes} minute${minutes === 1 ? '' : 's'}` : `${Math.round(ms / 1000)} seconds`;
}

export type ValidationResult = { ok: true; mediaType: string } | { ok: false; error: string };

/** Type and size checks. Duration is checked separately once it is measured. */
export function validateMediaFile(kind: MediaKind, file: { name: string; size: number; type?: string | null }): ValidationResult {
  const rule = MEDIA_RULES[kind];
  if (!file || file.size <= 0) {
    return { ok: false, error: `The selected ${rule.label} file is empty. Choose another file.` };
  }
  const mediaType = resolveMediaType(kind, file.name, file.type);
  if (!mediaType) {
    return {
      ok: false,
      error: `"${file.name}" is not a supported ${rule.label} format. Use ${rule.formatsLabel}.`,
    };
  }
  if (file.size > rule.maxBytes) {
    return {
      ok: false,
      error: `"${file.name}" is ${formatBytes(file.size)}. The ${rule.label} limit is ${formatBytes(rule.maxBytes)}.`,
    };
  }
  return { ok: true, mediaType };
}

/** Error message, or null when the duration is acceptable (or not applicable). */
export function validateDuration(kind: MediaKind, durationMs: number | null | undefined): string | null {
  const max = MEDIA_RULES[kind].maxDurationMs;
  if (!max) return null;
  if (durationMs == null || !Number.isFinite(durationMs) || durationMs <= 0) {
    return `We could not read the length of this ${kind} file in your browser. Try a different file or format.`;
  }
  if (durationMs > max) {
    return `This ${kind} is ${formatTimestamp(durationMs)} long. The limit is ${formatDurationLimit(max)}; trim it and try again.`;
  }
  return null;
}

export function formatProvenance(p: ClaimProvenance | null | undefined): string | null {
  if (!p) return null;
  if (p.kind === 'timestamp') {
    if (typeof p.start_ms !== 'number') return null;
    const range =
      typeof p.end_ms === 'number' && p.end_ms > p.start_ms
        ? `${formatTimestamp(p.start_ms)}–${formatTimestamp(p.end_ms)}`
        : formatTimestamp(p.start_ms);
    return `At ${range}${p.approximate === false ? '' : ' (approx.)'}`;
  }
  if (p.kind === 'region') {
    const parts: string[] = [];
    if (typeof p.page === 'number') parts.push(`Page ${p.page}`);
    if (p.description) parts.push(p.description);
    if (!parts.length) parts.push('Region of the image');
    return `${parts.join(': ')}${p.approximate === false ? '' : ' (approx.)'}`;
  }
  if (p.kind === 'text_span') {
    if (typeof p.start !== 'number' || typeof p.end !== 'number') return null;
    return `Characters ${p.start}–${p.end} of the submitted text`;
  }
  return null;
}

/** Only absolute http(s) URLs may be rendered as links. */
export function isSafeHttpUrl(value: unknown): value is string {
  if (typeof value !== 'string' || !value.trim()) return false;
  try {
    const u = new URL(value.trim());
    return (u.protocol === 'http:' || u.protocol === 'https:') && !!u.hostname;
  } catch {
    return false;
  }
}

// --- Polling ---------------------------------------------------------------

export const POLL_INITIAL_MS = 2000;
export const POLL_MAX_MS = 10000;
export const POLL_FACTOR = 1.5;
export const POLL_TOTAL_BUDGET_MS = 5 * 60 * 1000;

/** Delay before poll number `attempt` (0-based): 2s, 3s, 4.5s, 6.75s, 10s, 10s… */
export function pollDelayMs(attempt: number): number {
  const n = Math.max(0, Math.floor(attempt));
  return Math.min(POLL_MAX_MS, Math.round(POLL_INITIAL_MS * Math.pow(POLL_FACTOR, n)));
}

/** All delays that fit in the total budget. */
export function pollSchedule(budgetMs: number = POLL_TOTAL_BUDGET_MS): number[] {
  const out: number[] = [];
  let elapsed = 0;
  for (let i = 0; i < 1000; i++) {
    const d = pollDelayMs(i);
    if (elapsed + d > budgetMs) break;
    out.push(d);
    elapsed += d;
  }
  return out;
}

// --- Stages ----------------------------------------------------------------

export type StepId = 'queued' | 'extracting' | 'retrieving_evidence' | 'assessing' | 'awaiting_review' | 'done';

export const STAGE_STEPS: { id: StepId; label: string }[] = [
  { id: 'queued', label: 'Uploaded' },
  { id: 'extracting', label: 'Extracting claims' },
  { id: 'retrieving_evidence', label: 'Retrieving evidence' },
  { id: 'assessing', label: 'Assessing' },
  { id: 'awaiting_review', label: 'Awaiting human review' },
  { id: 'done', label: 'Completed' },
];

const STATUS_TO_STAGE: Record<string, SubmissionStage> = {
  received: 'queued',
  validating: 'queued',
  queued: 'queued',
  processing: 'extracting',
  awaiting_review: 'awaiting_review',
  completed: 'completed',
  failed: 'failed',
  rejected: 'failed',
};

const KNOWN_STAGES: SubmissionStage[] = [
  'queued',
  'extracting',
  'retrieving_evidence',
  'assessing',
  'awaiting_review',
  'completed',
  'failed',
];

/** Server `stage` when present and known, otherwise derived from `status`. */
export function resolveStage(stage: string | null | undefined, status: SubmissionStatus | string | null | undefined): SubmissionStage {
  if (stage && (KNOWN_STAGES as string[]).includes(stage)) return stage as SubmissionStage;
  return STATUS_TO_STAGE[status || ''] || 'queued';
}

export function stepIndexForStage(stage: SubmissionStage): number {
  if (stage === 'completed' || stage === 'failed') return STAGE_STEPS.length - 1;
  return STAGE_STEPS.findIndex((s) => s.id === stage);
}

export function stageAnnouncement(stage: SubmissionStage): string {
  switch (stage) {
    case 'queued':
      return 'Uploaded. Waiting to start.';
    case 'extracting':
      return 'Extracting claims from your submission.';
    case 'retrieving_evidence':
      return 'Retrieving evidence from approved sources.';
    case 'assessing':
      return 'Assessing claims against the evidence.';
    case 'awaiting_review':
      return 'Preliminary check ready. Awaiting human review.';
    case 'completed':
      return 'Completed.';
    case 'failed':
      return 'Processing failed.';
  }
}

export function isTerminalStage(stage: SubmissionStage): boolean {
  return stage === 'completed' || stage === 'failed';
}

/**
 * Keep polling until the stage is terminal, or until the item is waiting for
 * a human and every claim's preliminary assessment has settled.
 */
export function shouldKeepPolling(result: Pick<SubmissionResult, 'stage' | 'status' | 'analysis'> | null): boolean {
  if (!result) return true;
  const stage = resolveStage(result.stage, result.status);
  if (isTerminalStage(stage)) return false;
  if (stage === 'awaiting_review') {
    const claims: AnalysedClaim[] = result.analysis?.claims || [];
    return claims.some((c) => c.preliminary?.status === 'pending');
  }
  return true;
}

// --- Copy --------------------------------------------------------------------

export const DEFAULT_AUTHENTICITY_NOTICE =
  'This check covers the factual claims only. It does not establish whether the media is genuine, edited or AI-generated.';

export const PRIVACY_NOTICE =
  'Your file stays private. It is used only to check the claims it contains, a human reviewer checks the result before anything is published, and uploads are deleted after at most 30 days.';

export function extractionStatusMessage(status: MediaExtractionStatus | string | null | undefined, note?: string | null): string | null {
  const suffix = note ? ` ${note}` : '';
  switch (status) {
    case 'no_claims':
      return `No checkable factual claims were found in this submission.${suffix}`;
    case 'abstained':
      return `The automated system could not reliably read claims from this submission, so it did not guess. It has been passed to a human reviewer.${suffix}`;
    case 'failed':
      return `Automated claim extraction failed for this submission. It has been passed to a human reviewer.${suffix}`;
    case 'unsupported':
      return `This kind of content cannot be checked automatically yet.${suffix}`;
    default:
      return null;
  }
}

export const REVIEW_REASON_LABELS: Record<string, string> = {
  high_impact: 'High-impact claim',
  insufficient_evidence: 'Not enough approved evidence',
  contradiction: 'Evidence conflicts',
  provider_unavailable: 'Automated assessment unavailable',
};

export function reviewReasonLabel(reason: string): string {
  return REVIEW_REASON_LABELS[reason] || reason.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
}

export function preliminaryLabelText(label: string | null | undefined): string {
  if (!label) return 'No label yet';
  return label.toLowerCase().replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
}

/** Seconds from a Retry-After header (delta-seconds or HTTP-date), or null. */
export function parseRetryAfter(value: string | null | undefined, now: number = Date.now()): number | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (/^\d+$/.test(trimmed)) return parseInt(trimmed, 10);
  const date = Date.parse(trimmed);
  if (Number.isNaN(date)) return null;
  return Math.max(0, Math.ceil((date - now) / 1000));
}

function waitPhrase(seconds: number): string {
  if (seconds < 60) return `${seconds} second${seconds === 1 ? '' : 's'}`;
  const minutes = Math.ceil(seconds / 60);
  return `${minutes} minute${minutes === 1 ? '' : 's'}`;
}

/** Human-readable message for a failed submission request. */
export function describeSubmissionError(err: {
  statusCode?: number;
  message?: string;
  retryAfter?: string | null;
}): string {
  const serverMsg = (err?.message || '').trim();
  const detail = serverMsg && serverMsg !== 'Request failed' ? ` (${serverMsg})` : '';
  switch (err?.statusCode) {
    case 413:
      return `The file is too large for the server${detail}. Choose a smaller file.`;
    case 415:
      return `The server does not accept this file format${detail}.`;
    case 422:
      return serverMsg && serverMsg !== 'Request failed'
        ? `The submission was not accepted: ${serverMsg}`
        : 'The submission was not accepted. Check the file and try again.';
    case 429: {
      const secs = parseRetryAfter(err.retryAfter);
      return secs != null
        ? `You have sent too many submissions. Please try again in ${waitPhrase(secs)}.`
        : 'You have sent too many submissions. Please wait a while and try again.';
    }
    case 503:
      return 'The checking service is temporarily unavailable. Your file was not stored. Please try again shortly.';
    case 0:
      return 'Could not reach the server. Check your connection and try again.';
    default:
      return serverMsg || 'Submission failed. Please try again.';
  }
}

// --- Fact-check result presentation -----------------------------------------
// Wording rules: a preliminary result is never called a "verdict", and never
// says "true" or "false"; only a human reviewer's published decision is final.

const FINDING_TEXT: Record<string, string> = {
  supported: 'Supported by the sources checked',
  false: 'Contradicted by the sources checked',
  misleading: 'Misleading or missing context',
  partially_true: 'Partly supported by the sources checked',
  outdated: 'Outdated: newer information exists',
  unverified: 'Not enough evidence found yet',
  conflicting: 'Sources disagree; a reviewer will decide',
  not_fact_checkable: 'Not fact-checkable',
};

/** Plain wording for a preliminary `verdict_category`, or null when absent. */
export function verdictCategoryText(category: string | null | undefined): string | null {
  if (!category) return null;
  return FINDING_TEXT[category.toLowerCase()] || 'Needs human review';
}

/** "Preliminary finding: …" line, or null when there is no category. */
export function preliminaryFindingText(category: string | null | undefined): string | null {
  const text = verdictCategoryText(category);
  return text ? `Preliminary finding: ${text}` : null;
}

export const STANCE_ORDER: EvidenceStance[] = ['supports', 'contradicts', 'partial', 'context', 'outdated'];

export const STANCE_LABELS: Record<EvidenceStance, string> = {
  supports: 'Supports',
  contradicts: 'Contradicts',
  partial: 'Partial',
  context: 'Context',
  outdated: 'Outdated',
};

export function normaliseStance(stance: string | null | undefined): EvidenceStance {
  const s = (stance || '').trim().toLowerCase();
  if (s === 'supports' || s === 'support' || s === 'supporting') return 'supports';
  if (s === 'contradicts' || s === 'contradict' || s === 'contradicting' || s === 'refutes') return 'contradicts';
  if (s === 'partial' || s === 'partially_supports' || s === 'partly') return 'partial';
  if (s === 'outdated' || s === 'superseded') return 'outdated';
  return 'context';
}

export interface EvidenceGroup {
  stance: EvidenceStance;
  label: string;
  items: PreliminaryEvidence[];
}

/** Evidence grouped by stance in a fixed order; empty groups are omitted. */
export function groupEvidenceByStance(evidence: PreliminaryEvidence[] | null | undefined): EvidenceGroup[] {
  const buckets = new Map<EvidenceStance, PreliminaryEvidence[]>();
  for (const item of evidence || []) {
    if (!item) continue;
    const stance = normaliseStance(item.stance);
    const list = buckets.get(stance) || [];
    list.push(item);
    buckets.set(stance, list);
  }
  return STANCE_ORDER.filter((st) => buckets.has(st)).map((st) => ({
    stance: st,
    label: STANCE_LABELS[st],
    items: buckets.get(st) as PreliminaryEvidence[],
  }));
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "11 Dec 2026" (UTC) for an ISO date/time, or null when missing/invalid. */
export function formatEvidenceDate(value: string | null | undefined): string | null {
  if (!value || typeof value !== 'string') return null;
  const t = Date.parse(value);
  if (Number.isNaN(t)) return null;
  const d = new Date(t);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

/** e.g. "2 quotes verified against sources · 1 quote rejected (not found in the source)". */
export function validationSummary(v: PreliminaryValidation | null | undefined): string | null {
  if (!v) return null;
  const parts: string[] = [];
  const ok = typeof v.quotes_verified === 'number' ? v.quotes_verified : null;
  const bad = typeof v.quotes_rejected === 'number' ? v.quotes_rejected : null;
  if (ok != null) parts.push(`${plural(ok, 'quote')} verified against sources`);
  if (bad) parts.push(`${plural(bad, 'quote')} rejected (not found in the source)`);
  if (v.grounding === 'agrees') parts.push('Official record data agrees');
  else if (v.grounding === 'disagrees') parts.push('Official record data disagrees; sent to a reviewer');
  return parts.length ? parts.join(' · ') : null;
}

function article(word: string): string {
  return /^[aeiou]/i.test(word) ? 'an' : 'a';
}

/** "Statement attributed to INEC" / "Direct quote attributed to INEC", or null. */
export function attributionText(structure: ClaimStructure | null | undefined): string | null {
  const speaker = structure?.speaker?.trim();
  if (!speaker) return null;
  return structure?.attribution === 'direct_quote'
    ? `Direct quote attributed to ${speaker}`
    : `Statement attributed to ${speaker}`;
}

/** "Did INEC say this? — …" line (statement check), or null when no speaker. */
export function attributionCheckLine(speaker: string | null | undefined, check: string | null | undefined): string | null {
  const who = (speaker || '').trim();
  if (!who) return null;
  const q = `Did ${who} say this?`;
  if (check === 'statement_found_in_source') return `${q} — Found in ${article(who)} ${who} source`;
  if (check === 'not_found') return `${q} — Not found in the ${who} sources checked`;
  return `${q} — Not checked`;
}

/** "Is it accurate? — Preliminary finding …" line (fact check). */
export function accuracyLine(prelim: Pick<PreliminaryAssessment, 'status' | 'verdict_category'> | null | undefined): string {
  const q = 'Is it accurate?';
  if (!prelim || prelim.status === 'pending') return `${q} — Still being checked`;
  const text = verdictCategoryText(prelim.verdict_category);
  if (text) return `${q} — ${text} (preliminary)`;
  return `${q} — Not assessed automatically; a reviewer will assess it`;
}

const NON_FACTUAL: Record<string, string> = {
  opinion: 'an opinion',
  prediction: 'a prediction about the future',
  conditional: 'a conditional ("if …") statement',
  hypothetical: 'a hypothetical statement',
  question: 'a question rather than a statement',
  satire: 'satire',
};

/** Explanation when the claim cannot be fact-checked, or null for factual claims. */
export function nonFactualExplanation(structure: ClaimStructure | null | undefined): string | null {
  if (!structure) return null;
  const modality = (structure.modality || '').toLowerCase();
  const kind = (structure.kind || '').toLowerCase();
  const desc = (modality && modality !== 'asserted' && NON_FACTUAL[modality]) || NON_FACTUAL[kind];
  if (!desc) return null;
  return `Not fact-checkable: this is ${desc}. Opinions, predictions and conditional statements cannot be checked against evidence.`;
}

const MODALITY_BADGES: Record<string, string> = {
  conditional: 'Conditional',
  hypothetical: 'Hypothetical',
  question: 'Question',
  prediction: 'Prediction',
  opinion: 'Opinion',
};

/** Short badges: negation and any non-asserted modality. */
export function structureBadges(structure: ClaimStructure | null | undefined): string[] {
  if (!structure) return [];
  const out: string[] = [];
  if (structure.negated) out.push('Negative statement ("not")');
  const m = (structure.modality || '').toLowerCase();
  if (MODALITY_BADGES[m]) out.push(MODALITY_BADGES[m]);
  return out;
}

/** The proposition being checked, when it differs from the claim text. */
export function checkedProposition(claimText: string, structure: ClaimStructure | null | undefined): string | null {
  const prop = structure?.proposition?.trim();
  if (!prop) return null;
  const norm = (x: string) => x.toLowerCase().replace(/[\s"“”'‘’.]+/g, ' ').trim();
  return norm(prop) === norm(claimText || '') ? null : prop;
}

// --- Progress ----------------------------------------------------------------

/** "7 s", "1 min 05 s". */
export function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor((Number.isFinite(ms) ? ms : 0) / 1000));
  if (total < 60) return `${total} s`;
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m} min ${String(s).padStart(2, '0')} s`;
}

/** Plain-language description of what is happening in each stage. */
export function stageProgressMessage(stage: SubmissionStage): string {
  switch (stage) {
    case 'queued':
      return 'Uploaded. Waiting for the checker to start.';
    case 'extracting':
      return 'Reading your submission and picking out the factual claims it makes.';
    case 'retrieving_evidence':
      return 'Searching approved official sources for evidence about each claim.';
    case 'assessing':
      return 'Comparing each claim with the evidence found. Any result is preliminary.';
    case 'awaiting_review':
      return 'Preliminary check ready. An authorised InfoTrust reviewer will check it before anything is published.';
    case 'completed':
      return 'Finished. A reviewer has made a decision.';
    case 'failed':
      return 'Processing failed. Nothing has been published.';
  }
}

export function isActiveProcessingStage(stage: SubmissionStage): boolean {
  return stage === 'queued' || stage === 'extracting' || stage === 'retrieving_evidence' || stage === 'assessing';
}

export function expectedDurationHint(kind: SubmissionType | string | null | undefined): string {
  return isMediaKind(kind || '')
    ? 'Media checks usually take 10–30 seconds.'
    : 'Text and link checks usually take a few seconds.';
}

export const FAST_POLL_MS = 2000;
export const FAST_POLL_WINDOW_MS = 60_000;

/**
 * Delay before the next poll: normal backoff, but at most 2 s while the
 * submission is actively being processed during the first 60 s.
 */
export function trackerPollDelayMs(attempt: number, stage: SubmissionStage, elapsedMs: number): number {
  const base = pollDelayMs(attempt);
  if (isActiveProcessingStage(stage) && elapsedMs < FAST_POLL_WINDOW_MS) return Math.min(base, FAST_POLL_MS);
  return base;
}

// --- Browser-only helpers ---------------------------------------------------

/** Duration in ms read from the media element's metadata; revokes the object URL. */
export function measureMediaDuration(file: Blob, kind: 'audio' | 'video', timeoutMs = 10000): Promise<number | null> {
  return new Promise((resolve) => {
    if (typeof document === 'undefined' || typeof URL === 'undefined') {
      resolve(null);
      return;
    }
    const url = URL.createObjectURL(file);
    const el = document.createElement(kind);
    el.preload = 'metadata';
    let settled = false;
    const finish = (value: number | null) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      el.removeAttribute('src');
      el.load();
      URL.revokeObjectURL(url);
      resolve(value);
    };
    const timer = setTimeout(() => finish(null), timeoutMs);
    el.onloadedmetadata = () => {
      if (Number.isFinite(el.duration) && el.duration > 0) {
        finish(Math.round(el.duration * 1000));
        return;
      }
      // Chrome reports Infinity for MediaRecorder WebM until it seeks to the end.
      el.ontimeupdate = () => {
        el.ontimeupdate = null;
        finish(Number.isFinite(el.duration) && el.duration > 0 ? Math.round(el.duration * 1000) : null);
      };
      try {
        el.currentTime = Number.MAX_SAFE_INTEGER;
      } catch {
        finish(null);
      }
    };
    el.onerror = () => finish(null);
    el.src = url;
  });
}

export function readFileAsBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || '');
      const commaIdx = res.indexOf(',');
      resolve(commaIdx >= 0 ? res.substring(commaIdx + 1) : res);
    };
    reader.onerror = () => reject(new Error('Could not read the selected file.'));
    reader.readAsDataURL(file);
  });
}

export function extensionForRecordedMime(mime: string): string {
  const base = mime.split(';')[0].trim().toLowerCase();
  if (base === 'audio/ogg') return 'ogg';
  if (base === 'audio/mp4') return 'm4a';
  return 'webm';
}

export interface PickedMediaMeta {
  name: string;
  mediaType: string;
  durationMs: number | null;
}

/** JSON body for POST /api/v1/submissions for a media upload. */
export function buildMediaPayload(kind: MediaKind, picked: PickedMediaMeta, contentBase64: string) {
  const payload: {
    type: MediaKind;
    filename: string;
    media_type: string;
    content_base64: string;
    duration_ms?: number;
  } = {
    type: kind,
    filename: picked.name,
    media_type: picked.mediaType,
    content_base64: contentBase64,
  };
  if ((kind === 'audio' || kind === 'video') && picked.durationMs != null && Number.isFinite(picked.durationMs)) {
    payload.duration_ms = Math.max(1, Math.round(picked.durationMs));
  }
  return payload;
}

export interface PickedMedia extends PickedMediaMeta {
  file: Blob;
  size: number;
  recorded: boolean;
}

/** Builds the POST body for any submission type; throws a user-facing Error when incomplete. */
export async function buildSubmissionPayload(
  input: { type: SubmissionType; text: string; url: string; language: string; media: PickedMedia | null },
  readBase64: (file: Blob) => Promise<string> = readFileAsBase64
): Promise<CreateSubmissionPayload> {
  if (input.type === 'text') {
    if (!input.text.trim()) throw new Error('Enter the statement or claim text.');
    return { type: 'text', text: input.text, language: input.language };
  }
  if (input.type === 'url') {
    if (!isSafeHttpUrl(input.url)) throw new Error('Enter a full web link starting with http:// or https://.');
    return { type: 'url', url: input.url.trim() };
  }
  if (!isMediaKind(input.type)) throw new Error('Unsupported submission type.');
  if (!input.media) {
    const label = MEDIA_RULES[input.type].label;
    throw new Error(`Choose ${/^[aeiou]/i.test(label) ? 'an' : 'a'} ${label} file to upload first.`);
  }
  return buildMediaPayload(input.type, input.media, await readBase64(input.media.file));
}

/** User-facing message for any error thrown while submitting. */
export function submissionErrorMessage(err: unknown): string {
  const e = err as { statusCode?: unknown; message?: string; retryAfter?: string | null } | null;
  if (e && typeof e.statusCode === 'number') {
    return describeSubmissionError({ statusCode: e.statusCode, message: e.message, retryAfter: e.retryAfter });
  }
  return e?.message || 'Submission failed. Please try again.';
}

/** Same-origin absolute path (not protocol-relative) or an http(s) URL. */
export function isSafeDownloadHref(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  if (value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/\\')) return true;
  return isSafeHttpUrl(value);
}
