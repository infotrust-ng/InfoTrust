import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import {
  AnalysedClaim,
  PreliminaryEvidence,
  SubmissionAccepted,
  SubmissionStage,
  SubmissionDetail,
  SubmissionResult,
  SubmissionType,
  VerificationLabel,
} from '../../types/api';
import { StatusBadge } from '../common/StatusBadge';
import { LabelBadge } from '../common/LabelBadge';
import { EndpointPill } from '../common/EndpointPill';
import {
  DEFAULT_AUTHENTICITY_NOTICE,
  MEDIA_RULES,
  MediaKind,
  PickedMedia,
  POLL_TOTAL_BUDGET_MS,
  PRIVACY_NOTICE,
  STAGE_STEPS,
  accuracyLine,
  acceptAttribute,
  attributionCheckLine,
  attributionText,
  checkedProposition,
  expectedDurationHint,
  formatElapsed,
  formatEvidenceDate,
  groupEvidenceByStance,
  isActiveProcessingStage,
  nonFactualExplanation,
  preliminaryFindingText,
  stageProgressMessage,
  structureBadges,
  trackerPollDelayMs,
  validationSummary,
  buildSubmissionPayload,
  extensionForRecordedMime,
  extractionStatusMessage,
  formatBytes,
  formatDurationLimit,
  formatProvenance,
  formatTimestamp,
  isMediaKind,
  isSafeDownloadHref,
  isSafeHttpUrl,
  measureMediaDuration,
  parseRetryAfter,
  preliminaryLabelText,
  resolveStage,
  reviewReasonLabel,
  shouldKeepPolling,
  submissionErrorMessage,
  stepIndexForStage,
  validateDuration,
  validateMediaFile,
} from '../../services/mediaSubmission';
import { createMicRecorder, voiceCaptureSupported } from '../../services/voiceRecorder';
import type { RecorderLike } from '../../services/voiceAssistant';
import {
  Send,
  Upload,
  Link2,
  FileText,
  Image,
  FileCheck,
  FileAudio,
  Video,
  RefreshCw,
  Download,
  Repeat,
  CheckCircle2,
  ExternalLink,
  ShieldAlert,
  Lock,
  Mic,
  Square,
  AlertCircle,
  Quote,
  MapPin,
} from 'lucide-react';

/* ------------------------------------------------------------------------- */
/* Shared building blocks (also used by ClaimSubmissionModal)                */
/* ------------------------------------------------------------------------- */

const TYPE_OPTIONS: { id: SubmissionType; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'text', label: 'Text', icon: FileText },
  { id: 'url', label: 'Link', icon: Link2 },
  { id: 'image', label: 'Image', icon: Image },
  { id: 'pdf', label: 'PDF', icon: FileCheck },
  { id: 'audio', label: 'Audio', icon: FileAudio },
  { id: 'video', label: 'Video', icon: Video },
];

export const SubmissionTypePicker: React.FC<{
  value: SubmissionType;
  onChange: (type: SubmissionType) => void;
  labels?: Partial<Record<SubmissionType, string>>;
}> = ({ value, onChange, labels }) => (
  <div role="group" aria-label="What do you want to check?" className="grid grid-cols-3 sm:grid-cols-6 gap-1 p-1 bg-neutral-100 rounded-xl text-xs font-medium">
    {TYPE_OPTIONS.map((t) => {
      const Icon = t.icon;
      const isSel = value === t.id;
      return (
        <button
          key={t.id}
          type="button"
          aria-pressed={isSel}
          onClick={() => onChange(t.id)}
          className={`flex items-center justify-center gap-1.5 py-1.5 min-h-[32px] rounded-lg transition-all cursor-pointer ${
            isSel ? 'bg-white text-neutral-950 font-semibold shadow-xs' : 'text-neutral-500 hover:text-neutral-900'
          }`}
        >
          <Icon className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{labels?.[t.id] || t.label}</span>
        </button>
      );
    })}
  </div>
);

const KIND_HINT: Record<MediaKind, string> = {
  image: 'Photo or screenshot',
  pdf: 'PDF document',
  audio: 'Voice note or audio clip',
  video: 'Video clip',
};

function limitText(kind: MediaKind): string {
  const rule = MEDIA_RULES[kind];
  const dur = rule.maxDurationMs ? `, up to ${formatDurationLimit(rule.maxDurationMs)}` : '';
  return `${rule.formatsLabel} · max ${formatBytes(rule.maxBytes)}${dur}`;
}

/**
 * File chooser with client-side type/size/duration checks and (for audio) an
 * optional voice-note recorder. Mount with `key={kind}` so state resets when
 * the kind changes. Never submits anything by itself.
 */
export const MediaFilePicker: React.FC<{
  kind: MediaKind;
  value: PickedMedia | null;
  onChange: (value: PickedMedia | null) => void;
  disabled?: boolean;
}> = ({ kind, value, onChange, disabled }) => {
  const inputId = `media-upload-${kind}`;
  const hintId = `${inputId}-hint`;
  const errorId = `${inputId}-error`;
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recordElapsed, setRecordElapsed] = useState(0);
  const recorderRef = useRef<RecorderLike | null>(null);
  const tickRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const stopTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const canRecord = kind === 'audio' && voiceCaptureSupported();
  const maxRecordMs = MEDIA_RULES.audio.maxDurationMs || 300000;

  // Preview player for a recorded voice note; the object URL is revoked when
  // the element unmounts or the recording changes (React 19 ref cleanup).
  const recordedBlob = value?.recorded ? value.file : null;
  const attachPreview = useCallback(
    (el: HTMLAudioElement | null) => {
      if (!el || !recordedBlob) return;
      const url = URL.createObjectURL(recordedBlob);
      el.src = url;
      return () => {
        el.removeAttribute('src');
        URL.revokeObjectURL(url);
      };
    },
    [recordedBlob]
  );

  const clearTimers = () => {
    if (tickRef.current) clearInterval(tickRef.current);
    if (stopTimerRef.current) clearTimeout(stopTimerRef.current);
    tickRef.current = null;
    stopTimerRef.current = null;
  };

  useEffect(
    () => () => {
      clearTimers();
      recorderRef.current?.cancel();
      recorderRef.current = null;
    },
    []
  );

  const acceptFile = async (file: File) => {
    setError(null);
    onChange(null);
    const check = validateMediaFile(kind, file);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    let durationMs: number | null = null;
    if (kind === 'audio' || kind === 'video') {
      setChecking(true);
      durationMs = await measureMediaDuration(file, kind);
      setChecking(false);
      const durErr = validateDuration(kind, durationMs);
      if (durErr) {
        setError(durErr);
        return;
      }
    }
    onChange({ file, name: file.name, size: file.size, mediaType: check.mediaType, durationMs, recorded: false });
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) void acceptFile(file);
  };

  const stopRecording = async () => {
    const rec = recorderRef.current;
    clearTimers();
    setRecording(false);
    if (!rec) return;
    recorderRef.current = null;
    try {
      const { audio, mimeType, durationMs } = await rec.stop();
      const name = `voice-note.${extensionForRecordedMime(mimeType)}`;
      const check = validateMediaFile('audio', { name, size: audio.size, type: mimeType });
      if (!check.ok) {
        setError(check.error);
        return;
      }
      const durErr = validateDuration('audio', durationMs);
      if (durErr) {
        setError(durErr);
        return;
      }
      onChange({ file: audio, name, size: audio.size, mediaType: check.mediaType, durationMs, recorded: true });
    } catch {
      setError('Recording failed. Please try again or upload a file instead.');
    }
  };

  const startRecording = async () => {
    setError(null);
    onChange(null);
    const rec = createMicRecorder();
    if (!rec) {
      setError('Voice recording is not supported in this browser. Upload an audio file instead.');
      return;
    }
    try {
      await rec.start();
    } catch {
      setError('Microphone access was blocked. Allow microphone access or upload an audio file instead.');
      return;
    }
    recorderRef.current = rec;
    setRecording(true);
    setRecordElapsed(0);
    const startedAt = Date.now();
    tickRef.current = setInterval(() => setRecordElapsed(Date.now() - startedAt), 500);
    stopTimerRef.current = setTimeout(() => void stopRecording(), maxRecordMs);
  };

  return (
    <div className="space-y-2">
      <label
        htmlFor={inputId}
        className={`block border border-dashed border-neutral-300 hover:border-neutral-900 focus-within:border-neutral-900 focus-within:ring-2 focus-within:ring-emerald-600 rounded-xl p-5 text-center bg-neutral-50/50 transition-colors ${
          disabled || recording ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'
        }`}
      >
        <input
          type="file"
          id={inputId}
          accept={acceptAttribute(kind)}
          onChange={handleFileChange}
          disabled={disabled || recording}
          aria-describedby={`${hintId}${error ? ` ${errorId}` : ''}`}
          aria-invalid={!!error}
          className="sr-only"
        />
        <Upload className="w-4 h-4 mx-auto text-neutral-400" aria-hidden="true" />
        <span className="block text-xs font-semibold text-neutral-800 mt-1">
          {value && !value.recorded ? value.name : `Choose ${KIND_HINT[kind].toLowerCase()}`}
        </span>
        <span id={hintId} className="block text-[11px] text-neutral-500 mt-0.5">
          {limitText(kind)}
        </span>
      </label>

      {canRecord && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {!recording ? (
            <button
              type="button"
              onClick={() => void startRecording()}
              disabled={disabled}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 min-h-[32px] rounded-lg border border-neutral-300 text-neutral-800 hover:bg-neutral-100 font-medium cursor-pointer disabled:opacity-40"
            >
              <Mic className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{value?.recorded ? 'Record again' : 'Record a voice note'}</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void stopRecording()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 min-h-[32px] rounded-lg bg-red-700 text-white hover:bg-red-800 font-medium cursor-pointer"
            >
              <Square className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Stop recording</span>
            </button>
          )}
          {recording && (
            <span className="text-neutral-600 font-mono" role="timer" aria-live="off">
              Recording {formatTimestamp(recordElapsed)} / {formatTimestamp(maxRecordMs)}
            </span>
          )}
        </div>
      )}

      <div aria-live="polite" className="text-[11px] text-neutral-600">
        {checking && <span>Checking file length…</span>}
        {recording && <span className="sr-only">Recording started. Press Stop recording when you are done.</span>}
        {value && !checking && (
          <span className="font-mono">
            Ready: {value.name} · {formatBytes(value.size)}
            {value.durationMs != null ? ` · ${formatTimestamp(value.durationMs)}` : ''}
            {value.recorded ? ' · review it below, then submit' : ''}
          </span>
        )}
      </div>

      {recordedBlob && (
        <audio controls ref={attachPreview} className="w-full h-9" aria-label="Your recorded voice note" />
      )}

      {error && (
        <div id={errorId} role="alert" className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-800 text-xs flex items-start gap-2">
          <AlertCircle className="w-4 h-4 flex-shrink-0 mt-px" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}
    </div>
  );
};

export const PrivacyNote: React.FC = () => (
  <p className="flex items-start gap-1.5 text-[11px] text-neutral-600 leading-relaxed">
    <Lock className="w-3.5 h-3.5 flex-shrink-0 mt-px text-neutral-500" aria-hidden="true" />
    <span>{PRIVACY_NOTICE}</span>
  </p>
);

/* ------------------------------ Progress + results ----------------------- */

const SourceTitle: React.FC<{ title: string; url?: string | null }> = ({ title, url }) =>
  isSafeHttpUrl(url) ? (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-blue-700 hover:underline font-medium"
    >
      <span>{title}</span>
      <ExternalLink className="w-3 h-3" aria-hidden="true" />
      <span className="sr-only">(opens in a new tab)</span>
    </a>
  ) : (
    <span className="font-medium">{title}</span>
  );

const STANCE_STYLES: Record<string, string> = {
  supports: 'border-emerald-300 bg-emerald-50 text-emerald-900',
  contradicts: 'border-red-300 bg-red-50 text-red-900',
  partial: 'border-amber-300 bg-amber-50 text-amber-900',
  context: 'border-neutral-300 bg-neutral-50 text-neutral-800',
  outdated: 'border-neutral-300 bg-neutral-100 text-neutral-800',
};

const EvidenceItem: React.FC<{ item: PreliminaryEvidence }> = ({ item }) => {
  const title = item.title || item.source_url || 'Untitled source';
  const retrieved = formatEvidenceDate(item.retrieved_at);
  const published = formatEvidenceDate(item.published_at);
  const meta = [
    item.publisher ? `Publisher: ${item.publisher}` : null,
    published ? `Published ${published}` : null,
    retrieved ? `Retrieved ${retrieved}` : null,
  ].filter(Boolean) as string[];
  return (
    <li className="text-neutral-700 space-y-0.5">
      <SourceTitle title={title} url={item.source_url} />
      {item.quote ? (
        <blockquote className="border-l-2 border-neutral-300 pl-2 italic text-neutral-800">
          <span className="sr-only">Quote from the source: </span>“{item.quote}”
        </blockquote>
      ) : (
        item.excerpt && <p className="text-neutral-500 line-clamp-2">{item.excerpt}</p>
      )}
      {meta.length > 0 && <p className="text-[10.5px] text-neutral-500">{meta.join(' · ')}</p>}
    </li>
  );
};

const PreviousFactChecksPanel: React.FC<{ data?: AnalysedClaim['previous_fact_checks'] }> = ({ data }) => {
  const matches = data?.matches || [];
  if (matches.length === 0) return null;
  return (
    <section aria-label="Earlier published fact-checks" className="p-2 rounded-lg bg-sky-50 border border-sky-200 text-sky-950 space-y-1">
      <h5 className="font-semibold text-[11px]">Earlier published fact-checks that may be about the same claim</h5>
      <ul className="space-y-1">
        {matches.map((m) => (
          <li key={`${m.report_id}-${m.version}`} className="text-[11px]">
            <a className="underline font-medium" href={m.public_url}>“{m.claim}”</a>
            {m.label ? <> · reviewed label: <strong>{m.label}</strong></> : null}
            {m.published_at ? <> · published {m.published_at.slice(0, 10)}</> : null}
            {m.stale ? <> · <span className="font-semibold">older than 30 days, may be outdated</span></> : null}
          </li>
        ))}
      </ul>
      <p className="text-[10.5px] italic">{data?.notice}</p>
    </section>
  );
};

const ClaimCard: React.FC<{ claim: AnalysedClaim; index: number }> = ({ claim, index }) => {
  const prelim = claim.preliminary;
  const provenance = formatProvenance(claim.provenance);
  const citations = prelim?.citations || [];
  const structure = claim.structure || null;
  const evidenceGroups = groupEvidenceByStance(prelim?.evidence);
  const evidenceCount = evidenceGroups.reduce((n, g) => n + g.items.length, 0);
  const attribution = attributionText(structure);
  const proposition = checkedProposition(claim.claim_text, structure);
  const badges = structureBadges(structure);
  const nonFactual = nonFactualExplanation(structure);
  const finding = preliminaryFindingText(prelim?.verdict_category);
  const validation = validationSummary(prelim?.validation);
  const statementLine = attributionCheckLine(structure?.speaker, prelim?.attribution_check);
  return (
    <li className="p-3 bg-white border border-neutral-200 rounded-xl text-[11.5px] space-y-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h4 className="font-semibold text-neutral-900 text-xs leading-snug flex-1 min-w-[12rem]">
          <span className="sr-only">Claim {index + 1}: </span>
          {claim.claim_text}
        </h4>
        {claim.review_status === 'published' ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-300 text-emerald-900 text-[10.5px] font-semibold">
            <CheckCircle2 className="w-3 h-3" aria-hidden="true" /> Reviewed &amp; published
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-50 border border-amber-300 text-amber-900 text-[10.5px] font-semibold">
            <ShieldAlert className="w-3 h-3" aria-hidden="true" /> Preliminary — pending human review
          </span>
        )}
      </div>

      {claim.original_quote && (
        <blockquote className="flex items-start gap-1.5 text-neutral-700 italic border-l-2 border-neutral-300 pl-2">
          <Quote className="w-3 h-3 flex-shrink-0 mt-0.5 text-neutral-400" aria-hidden="true" />
          <span>
            <span className="sr-only">Original quote: </span>“{claim.original_quote}”
          </span>
        </blockquote>
      )}

      {provenance && (
        <div className="flex items-center gap-1 text-neutral-600">
          <MapPin className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
          <span>
            <span className="sr-only">Where in the submission: </span>
            {provenance}
          </span>
        </div>
      )}

      <PreviousFactChecksPanel data={claim.previous_fact_checks} />

      {(attribution || proposition || badges.length > 0) && (
        <div className="space-y-1 text-neutral-700">
          {attribution && <p className="font-medium">{attribution}</p>}
          {proposition && (
            <p>
              <span className="text-neutral-500">Statement being checked: </span>
              {proposition}
            </p>
          )}
          {badges.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {badges.map((b) => (
                <span key={b} className="px-1.5 py-0.5 rounded bg-neutral-100 border border-neutral-200 text-neutral-700 text-[10.5px]">
                  {b}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {nonFactual && (
        <p className="p-2 rounded-lg bg-neutral-50 border border-neutral-200 text-neutral-700">{nonFactual}</p>
      )}

      {statementLine && (
        <div className="space-y-0.5 text-neutral-800">
          <p>{statementLine}</p>
          <p>{accuracyLine(prelim)}</p>
        </div>
      )}

      {!prelim || prelim.status === 'pending' ? (
        <p className="text-neutral-500">Automated assessment in progress…</p>
      ) : prelim.status === 'unavailable' ? (
        <p className="text-neutral-600">
          An automated assessment is not available for this claim. A human reviewer will assess it.
        </p>
      ) : (
        <div className="space-y-1.5 bg-neutral-50 border border-neutral-100 rounded-lg p-2">
          {finding ? (
            <div className="text-neutral-800">
              <strong>{finding}</strong>
              <span className="text-neutral-500"> (automated, not final; a reviewer decides)</span>
            </div>
          ) : (
            <div className="text-neutral-800">
              <span className="text-neutral-500">Preliminary label (not a verdict): </span>
              <strong>{preliminaryLabelText(prelim.label)}</strong>
            </div>
          )}
          {validation && <p className="text-neutral-600">{validation}</p>}
          {prelim.summary && <p className="text-neutral-700 leading-relaxed">{prelim.summary}</p>}
          {prelim.uncertainty && (
            <p className="text-neutral-600">
              <span className="font-medium">Uncertainty: </span>
              {prelim.uncertainty}
            </p>
          )}
        </div>
      )}

      {prelim?.review_reasons && prelim.review_reasons.length > 0 && (
        <div className="flex flex-wrap items-center gap-1">
          <span className="text-neutral-500">Sent to review because:</span>
          {prelim.review_reasons.map((r) => (
            <span key={r} className="px-1.5 py-0.5 rounded bg-neutral-100 border border-neutral-200 text-neutral-700 text-[10.5px]">
              {reviewReasonLabel(r)}
            </span>
          ))}
        </div>
      )}

      {evidenceCount > 0 && (
        <div className="space-y-1.5">
          <div className="text-[10px] font-semibold text-neutral-500 uppercase">Evidence found ({evidenceCount})</div>
          {evidenceGroups.map((g) => (
            <section key={g.stance} aria-label={`${g.label} (${g.items.length})`} className="space-y-1">
              <span className={`inline-block px-1.5 py-0.5 rounded border text-[10.5px] font-semibold ${STANCE_STYLES[g.stance]}`}>
                {g.label} ({g.items.length})
              </span>
              <ul className="space-y-1.5 pl-1">
                {g.items.map((item, i) => (
                  <EvidenceItem key={`${item.document_id || 'ev'}-${i}`} item={item} />
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}

      {evidenceCount === 0 && citations.length > 0 && (
        <div className="space-y-1">
          <div className="text-[10px] font-semibold text-neutral-500 uppercase">Evidence consulted ({citations.length})</div>
          <ul className="space-y-1">
            {citations.map((c, i) => {
              const title = c.title || c.source_url || 'Untitled source';
              return (
                <li key={`${c.document_id || 'cite'}-${i}`} className="text-neutral-700">
                  <SourceTitle title={title} url={c.source_url} />
                  {c.excerpt && <p className="text-neutral-500 line-clamp-2">{c.excerpt}</p>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </li>
  );
};

const PublishedVerdict: React.FC<{ result: SubmissionResult }> = ({ result }) => {
  const verdict = result.result as Record<string, any> | null;
  if (!verdict) return null;
  const claims: any[] = Array.isArray(verdict.claims) ? verdict.claims : [];
  return (
    <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-neutral-900 text-xs flex items-center gap-1.5">
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-700" aria-hidden="true" />
          <span>Published verdict (human reviewed)</span>
        </span>
        {verdict.label && <LabelBadge label={verdict.label as VerificationLabel} size="sm" />}
      </div>
      {verdict.summary && (
        <p className="text-neutral-700 bg-white p-2.5 rounded-lg border border-emerald-100 text-xs leading-relaxed">{verdict.summary}</p>
      )}
      {typeof verdict.report_id === 'string' && (
        <a
          href={`/api/v1/reports/${encodeURIComponent(verdict.report_id)}`}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-[11px] text-emerald-800 hover:underline font-semibold"
        >
          <span>View the published report</span>
          <ExternalLink className="w-3 h-3" aria-hidden="true" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      )}
      {claims.length > 0 && (
        <ul className="space-y-1.5 pt-1">
          {claims.map((claim) => (
            <li key={claim.claim_id} className="p-2 bg-white border border-emerald-100 rounded-lg text-[11px] space-y-1">
              <div className="flex items-center justify-between gap-1">
                <span className="font-medium text-neutral-900">"{claim.claim_text}"</span>
                {claim.verdict && <LabelBadge label={claim.verdict as VerificationLabel} size="sm" />}
              </div>
              {claim.summary && <p className="text-neutral-500">{claim.summary}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

/**
 * Polls GET /submissions/{id}/result with backoff (2s → 10s, ≤ 5 min), shows a
 * stage stepper with polite live announcements, then the per-claim analysis.
 */
export const SubmissionTracker: React.FC<{ submissionId: string; mediaKind: SubmissionType }> = ({
  submissionId,
  mediaKind,
}) => {
  const { fetchSubmissionResult } = useApi();
  const fetchRef = useRef(fetchSubmissionResult);
  useEffect(() => {
    fetchRef.current = fetchSubmissionResult;
  }, [fetchSubmissionResult]);

  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [pollState, setPollState] = useState<'polling' | 'settled' | 'timed_out' | 'error'>('polling');
  const [pollError, setPollError] = useState<string | null>(null);
  const [runId, setRunId] = useState(0);
  const [mountedAt] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    const startedAt = Date.now();
    let lastStage: SubmissionStage = 'queued';

    const tick = async () => {
      let overrideMs: number | null = null;
      try {
        const res = await fetchRef.current(submissionId);
        if (cancelled) return;
        lastStage = resolveStage(res?.stage, res?.status);
        setResult(res);
        setPollError(null);
        if (!shouldKeepPolling(res)) {
          setPollState('settled');
          return;
        }
      } catch (err) {
        if (cancelled) return;
        const e = err as { statusCode?: number; retryAfter?: string | null };
        if (e.statusCode === 401 || e.statusCode === 403 || e.statusCode === 404) {
          setPollError('This submission could not be loaded for your session.');
          setPollState('error');
          return;
        }
        if (e.statusCode === 429) {
          const secs = parseRetryAfter(e.retryAfter);
          if (secs != null) overrideMs = secs * 1000;
        }
        setPollError('Having trouble checking progress. Retrying automatically…');
      }
      const delay = overrideMs ?? trackerPollDelayMs(attempt++, lastStage, Date.now() - mountedAt);
      if (Date.now() - startedAt + delay > POLL_TOTAL_BUDGET_MS) {
        setPollState('timed_out');
        return;
      }
      timer = setTimeout(() => void tick(), delay);
    };

    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [submissionId, runId, mountedAt]);

  const stage = resolveStage(result?.stage, result?.status);
  const currentStep = stepIndexForStage(stage);
  const failed = stage === 'failed';
  const analysis = result?.analysis || null;
  const isMedia = isMediaKind(mediaKind) || (analysis && isMediaKind(analysis.media_kind));
  const extractionMsg = analysis ? extractionStatusMessage(analysis.extraction_status, analysis.extraction_note) : null;
  const claims = analysis?.claims || [];
  const active = isActiveProcessingStage(stage) && pollState === 'polling';

  // Elapsed-time clock: ticks once a second only while work is in progress.
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);

  return (
    <div className="space-y-3 text-xs">
      {/* Announced only when the stage (or polling state) changes; the clock is not in here. */}
      <p role="status" aria-live="polite" className="sr-only">
        {stageProgressMessage(stage)}
        {pollState === 'timed_out' ? ' Automatic updates paused. Use Refresh to check again.' : ''}
      </p>

      <div className="p-2.5 rounded-lg bg-neutral-50 border border-neutral-200 space-y-0.5">
        <p className="text-neutral-800 font-medium">{stageProgressMessage(stage)}</p>
        {active && (
          <p className="text-[11px] text-neutral-500">
            <span>Elapsed: {formatElapsed(now - mountedAt)}</span>
            <span aria-hidden="true"> · </span>
            <span>{expectedDurationHint(mediaKind)}</span>
          </p>
        )}
      </div>

      <ol className="space-y-1.5" aria-label="Processing progress">
        {STAGE_STEPS.map((step, i) => {
          const isLast = i === STAGE_STEPS.length - 1;
          const isCurrent = i === currentStep;
          const isPast = i < currentStep;
          const label = isLast && failed ? 'Failed' : step.label;
          const dot = isCurrent
            ? failed
              ? 'bg-red-600'
              : 'bg-emerald-600'
            : isPast
              ? 'bg-neutral-800'
              : 'bg-neutral-200';
          return (
            <li key={step.id} aria-current={isCurrent ? 'step' : undefined} className="flex items-center justify-between">
              <span className={isCurrent ? 'font-semibold text-neutral-950' : isPast ? 'text-neutral-600' : 'text-neutral-400'}>
                {label}
                {isPast && <span className="sr-only"> (done)</span>}
                {isCurrent && <span className="sr-only"> (current)</span>}
              </span>
              <span className={`w-1.5 h-1.5 rounded-full ${dot}`} aria-hidden="true" />
            </li>
          );
        })}
      </ol>

      <div className="flex items-center justify-between text-[11px] text-neutral-500 pt-1 border-t border-neutral-100">
        <span>
          {pollState === 'polling'
            ? 'Checking for updates automatically…'
            : pollState === 'timed_out'
              ? 'Automatic updates paused.'
              : pollState === 'error'
                ? 'Updates stopped.'
                : 'Up to date.'}
        </span>
        {pollState !== 'polling' && (
          <button
            type="button"
            onClick={() => {
              setPollState('polling');
              setPollError(null);
              setRunId((n) => n + 1);
            }}
            className="inline-flex items-center gap-1 px-2 py-1 min-h-[24px] text-neutral-700 hover:text-neutral-950 font-medium cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" aria-hidden="true" />
            <span>Refresh</span>
          </button>
        )}
      </div>
      {pollError && <p className="text-[11px] text-amber-800">{pollError}</p>}

      {result?.result && <PublishedVerdict result={result} />}

      {isMedia && (
        <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 text-amber-950 flex items-start gap-2">
          <ShieldAlert className="w-4 h-4 flex-shrink-0 mt-px text-amber-800" aria-hidden="true" />
          <p className="font-medium leading-relaxed">{analysis?.authenticity_notice || DEFAULT_AUTHENTICITY_NOTICE}</p>
        </div>
      )}

      {isMedia && analysis?.authenticity && (
        <section aria-label="Media provenance check" className="p-3 rounded-xl bg-neutral-50 border border-neutral-200 text-neutral-800 space-y-1">
          <h4 className="font-semibold text-[12px]">Media provenance check (separate from the fact-check)</h4>
          <p className="text-[11px]">
            Result: <strong>{analysis.authenticity.status === 'signals_found' ? 'Metadata signals found' : analysis.authenticity.status === 'inconclusive' ? 'Inconclusive' : analysis.authenticity.status}</strong>
            {' · '}Content Credentials (C2PA): {analysis.authenticity.c2pa?.present ? 'present, not verified' : 'none found'}
          </p>
          {(analysis.authenticity.metadata?.findings || []).length > 0 && (
            <ul className="list-disc pl-5 text-[11px]">
              {(analysis.authenticity.metadata?.findings || []).map((f, i) => (
                <li key={i}>{f.signal}{f.detail ? ` — ${f.detail}` : ''}</li>
              ))}
            </ul>
          )}
          {analysis.authenticity.notice && <p className="text-[11px] italic">{analysis.authenticity.notice}</p>}
          {(analysis.authenticity.investigation_steps || []).length > 0 && (
            <div>
              <h5 className="font-semibold text-[11px] mt-1">How to investigate this media yourself</h5>
              <ol className="list-decimal pl-5 text-[11px] space-y-0.5">
                {(analysis.authenticity.investigation_steps || []).map((step, i) => <li key={i}>{step}</li>)}
              </ol>
            </div>
          )}
          <p className="text-[11px]">No deepfake or voice-clone detector is used: none has been validated for this service.</p>
        </section>
      )}

      {extractionMsg && (
        <p className={`p-2.5 rounded-lg border ${analysis?.extraction_status === 'failed' ? 'bg-red-50 border-red-200 text-red-800' : 'bg-neutral-50 border-neutral-200 text-neutral-700'}`}>
          {extractionMsg}
        </p>
      )}
      {failed && !extractionMsg && (
        <p className="p-2.5 rounded-lg border bg-red-50 border-red-200 text-red-800">
          Processing of this submission failed. Nothing has been published. You can try submitting again.
        </p>
      )}

      {claims.length > 0 && (
        <section aria-labelledby={`claims-${submissionId}`} className="space-y-2">
          <h3 id={`claims-${submissionId}`} className="text-[10px] font-semibold text-neutral-500 uppercase">
            Claims found ({claims.length})
          </h3>
          {!result?.result && (
            <p className="text-[11px] text-neutral-600">
              These are automated preliminary checks of your own submission. They are not published verdicts and may
              change after human review.
            </p>
          )}
          <ul className="space-y-2">
            {claims.map((c, i) => (
              <ClaimCard key={c.claim_id || i} claim={c} index={i} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* Page                                                                       */
/* ------------------------------------------------------------------------- */

export const SubmissionsView: React.FC = () => {
  const { createSubmissionAction, fetchSubmission, currentUser, switchPersona } = useApi();

  const [subType, setSubType] = useState<SubmissionType>('text');
  const [textInput, setTextInput] = useState('');
  const [urlInput, setUrlInput] = useState('');
  const [language, setLanguage] = useState('en');
  const [media, setMedia] = useState<PickedMedia | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => {
    return 'idem-' + Math.random().toString(36).substring(2, 8);
  });

  const [submitting, setSubmitting] = useState(false);
  const [acceptedResponse, setAcceptedResponse] = useState<SubmissionAccepted | null>(null);
  const [activeTrackingId, setActiveTrackingId] = useState<string | null>(null);
  const [trackedType, setTrackedType] = useState<SubmissionType>('text');
  const [trackedDetail, setTrackedDetail] = useState<SubmissionDetail | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const handleGenerateKey = () => {
    setIdempotencyKey('idem-' + Math.random().toString(36).substring(2, 8));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setFormError(null);

    try {
      const payload = await buildSubmissionPayload({ type: subType, text: textInput, url: urlInput, language, media });
      const res = await createSubmissionAction(payload, idempotencyKey);
      setAcceptedResponse(res);
      setActiveTrackingId(res.id);
      setTrackedType(subType);
      handleGenerateKey();

      try {
        setTrackedDetail(await fetchSubmission(res.id));
      } catch {
        setTrackedDetail(null);
      }
    } catch (err) {
      setFormError(submissionErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Submit Claim</h1>
            <EndpointPill method="POST" endpoint="/api/v1/submissions" />
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Submit text, links, images, PDFs, voice notes or videos. We check the factual claims they contain.
          </p>
        </div>
      </div>

      {currentUser.subject === 'anonymous' ? (
        <div className="bg-neutral-100 border border-neutral-200 rounded-xl p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-neutral-700">
          <span>Submissions require a citizen session to track progress and enforce upload rate limits.</span>
          <button
            type="button"
            onClick={() => switchPersona('public_user')}
            className="px-3 py-1 bg-neutral-900 text-white font-medium rounded-lg hover:bg-neutral-800 transition-colors cursor-pointer self-start sm:self-auto"
          >
            Activate Citizen Session
          </button>
        </div>
      ) : (
        <div className="bg-emerald-50 border border-emerald-200 rounded-xl px-3 py-2 flex items-center justify-between text-xs text-emerald-900">
          <div className="flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-600" />
            <span>Authenticated session: <strong>{currentUser.subject}</strong> ({currentUser.role})</span>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        {/* Form Column */}
        <div className="md:col-span-7 bg-white p-5 rounded-2xl border border-neutral-200 shadow-xs space-y-4">
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <SubmissionTypePicker
              value={subType}
              onChange={(t) => {
                setSubType(t);
                setMedia(null);
                setFormError(null);
              }}
            />

            {/* Inputs */}
            {subType === 'text' && (
              <div className="space-y-2">
                <label htmlFor="submission-text" className="sr-only">Statement or claim text</label>
                <textarea
                  id="submission-text"
                  rows={4}
                  value={textInput}
                  onChange={e => setTextInput(e.target.value)}
                  placeholder="Paste statement, message or claim text..."
                  className="w-full text-xs p-3 border border-neutral-200 rounded-xl focus:outline-none focus:border-neutral-900 bg-neutral-50/50"
                  required
                />
                <select
                  value={language}
                  onChange={e => setLanguage(e.target.value)}
                  aria-label="Language of the text"
                  className="px-2.5 py-1 text-xs border border-neutral-200 rounded-lg text-neutral-700 bg-neutral-50/50"
                >
                  <option value="en">English</option>
                  <option value="pcm">Nigerian Pidgin</option>
                  <option value="ha">Hausa</option>
                  <option value="yo">Yoruba</option>
                  <option value="ig">Igbo</option>
                </select>
              </div>
            )}

            {subType === 'url' && (
              <div>
                <label htmlFor="submission-url" className="sr-only">Web link to check</label>
                <input
                  id="submission-url"
                  type="url"
                  value={urlInput}
                  onChange={e => setUrlInput(e.target.value)}
                  placeholder="https://..."
                  className="w-full px-3 py-2 text-xs border border-neutral-200 rounded-xl focus:outline-none focus:border-neutral-900 bg-neutral-50/50 font-mono"
                  required
                />
              </div>
            )}

            {isMediaKind(subType) && (
              <MediaFilePicker key={subType} kind={subType} value={media} onChange={setMedia} disabled={submitting} />
            )}

            <PrivacyNote />

            {/* Idempotency Key */}
            <div className="flex items-center justify-between text-[11px] text-neutral-500 pt-1">
              <span>Key: <code className="font-mono text-neutral-700">{idempotencyKey}</code></span>
              <button
                type="button"
                onClick={handleGenerateKey}
                className="text-neutral-900 font-medium hover:underline cursor-pointer"
              >
                New Key
              </button>
            </div>

            {formError && (
              <div role="alert" className="p-2.5 rounded-lg bg-red-50 text-red-800 text-xs">
                {formError}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting || (isMediaKind(subType) && !media)}
              className="w-full py-2 px-4 rounded-xl bg-neutral-900 hover:bg-neutral-800 disabled:opacity-40 text-white font-semibold text-xs shadow-xs transition-colors flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{submitting ? 'Submitting...' : 'Submit'}</span>
            </button>
          </form>
        </div>

        {/* Tracking Column */}
        <div className="md:col-span-5 bg-white p-5 rounded-2xl border border-neutral-200 shadow-xs space-y-4">
          <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
            <span className="text-xs font-semibold text-neutral-900">Pipeline Status</span>
            {trackedDetail && <StatusBadge status={trackedDetail.status} size="sm" />}
          </div>

          {acceptedResponse && (
            <div className="p-2.5 rounded-xl bg-neutral-50 border border-neutral-200 text-xs flex items-center justify-between">
              <span className="font-semibold text-neutral-900">202 Accepted</span>
              {acceptedResponse.replayed && (
                <span className="flex items-center gap-1 text-[10px] text-neutral-500">
                  <Repeat className="w-3 h-3" aria-hidden="true" /> Replayed
                </span>
              )}
            </div>
          )}

          {activeTrackingId ? (
            <>
              <SubmissionTracker key={activeTrackingId} submissionId={activeTrackingId} mediaKind={trackedType} />
              {trackedDetail?.download_url && isSafeDownloadHref(trackedDetail.download_url) && (
                <a
                  href={trackedDetail.download_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-center gap-1 py-1.5 border border-neutral-200 rounded-lg text-neutral-700 hover:bg-neutral-50 font-medium text-xs transition-colors"
                >
                  <Download className="w-3 h-3" aria-hidden="true" />
                  <span>Download Object</span>
                </a>
              )}
            </>
          ) : (
            <div className="py-8 text-center text-xs text-neutral-400">
              Submit an item to view pipeline state progression.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
