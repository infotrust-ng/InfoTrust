import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import {
  ClaimDetailResponse,
  QARetrievalRunDetail,
  QARetrievalRunSummary,
  ReviewDecision,
  ReviewQueueItem,
  UnextractedSubmissionItem,
  VerificationLabel,
} from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import { EvidenceDocumentsPanel } from './EvidenceDocumentsPanel';
import {
  RefreshCw,
  CheckCircle,
  XCircle,
  AlertCircle,
  Edit3,
  ExternalLink,
  Layers,
  FileQuestion,
  FileText,
  Globe,
  Clock,
  ShieldCheck,
} from 'lucide-react';

export const ReviewView: React.FC = () => {
  const {
    currentUser,
    fetchReviewQueue,
    fetchQaRuns,
    fetchQaRun,
    fetchUnextractedQueue,
    fetchEvidenceReviewQueue,
    fetchClaimDetail,
    decideAssessmentAction,
    proposeCorrectionAction,
    publishReportAction,
  } = useApi();

  const isAuthorized = currentUser.role === 'reviewer' || currentUser.role === 'admin';

  const [queueTab, setQueueTab] = useState<'claims' | 'unextracted' | 'documents' | 'traces'>('claims');
  const [traceRuns, setTraceRuns] = useState<QARetrievalRunSummary[]>([]);
  const [traceDetail, setTraceDetail] = useState<QARetrievalRunDetail | null>(null);
  const [traceError, setTraceError] = useState<string | null>(null);
  const [documentsRefreshKey, setDocumentsRefreshKey] = useState(0);
  const [documentsCount, setDocumentsCount] = useState<number | null>(null);
  const [queue, setQueue] = useState<ReviewQueueItem[]>([]);
  const [unextractedQueue, setUnextractedQueue] = useState<UnextractedSubmissionItem[]>([]);
  const [selectedQueueItem, setSelectedQueueItem] = useState<ReviewQueueItem | null>(null);
  const [selectedUnextracted, setSelectedUnextracted] = useState<UnextractedSubmissionItem | null>(null);
  const [claimDetail, setClaimDetail] = useState<ClaimDetailResponse | null>(null);
  const [loadingQueue, setLoadingQueue] = useState(false);
  const [actionMessage, setActionMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const [decisionReason, setDecisionReason] = useState('');
  const [finalLabelForApproval, setFinalLabelForApproval] = useState<VerificationLabel>('SUPPORTED');
  const [submittingDecision, setSubmittingDecision] = useState(false);

  const [showCorrectionModal, setShowCorrectionModal] = useState(false);
  const [correctionLabel, setCorrectionLabel] = useState<VerificationLabel>('CONTRADICTED');
  const [correctionSummary, setCorrectionSummary] = useState('');
  const [correctionReason, setCorrectionReason] = useState('');
  const [submittingCorrection, setSubmittingCorrection] = useState(false);

  const [publishReason, setPublishReason] = useState('');
  const [lastReportId, setLastReportId] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);

  // The documents panel only loads when opened, so fetch its count for the tab label here.
  useEffect(() => {
    if (!isAuthorized || queueTab === 'documents') return;
    let active = true;
    fetchEvidenceReviewQueue(50)
      .then(q => active && setDocumentsCount(q.pending_documents?.length ?? 0))
      .catch(() => active && setDocumentsCount(null));
    return () => {
      active = false;
    };
  }, [currentUser, isAuthorized, queueTab]);

  const loadQueue = async () => {
    if (queueTab === 'documents') {
      setDocumentsRefreshKey(k => k + 1);
      return;
    }
    setLoadingQueue(true);
    setActionMessage(null);
    try {
      if (queueTab === 'traces') {
        setTraceError(null);
        const runs = await fetchQaRuns(50);
        setTraceRuns(runs);
        if (runs.length > 0 && !traceDetail) {
          setTraceDetail(await fetchQaRun(runs[0].id));
        }
        return;
      }
      if (queueTab === 'claims') {
        const items = await fetchReviewQueue(50);
        setQueue(items);
        if (items.length > 0 && !selectedQueueItem) {
          handleSelectQueueItem(items[0]);
        }
      } else {
        const items = await fetchUnextractedQueue(50);
        setUnextractedQueue(items);
        if (items.length > 0 && !selectedUnextracted) {
          setSelectedUnextracted(items[0]);
        }
      }
    } catch (err: any) {
      setActionMessage({ type: 'error', text: err.message || 'Failed to fetch queue' });
    } finally {
      setLoadingQueue(false);
    }
  };

  const handleSelectQueueItem = async (item: ReviewQueueItem) => {
    setSelectedQueueItem(item);
    setActionMessage(null);
    try {
      const detail = await fetchClaimDetail(item.claim_id);
      setClaimDetail(detail);
    } catch (err: any) {
      setActionMessage({ type: 'error', text: err.message || 'Failed to fetch claim' });
    }
  };

  useEffect(() => {
    // The evidence documents panel loads its own queue on mount.
    if (queueTab !== 'documents') loadQueue();
  }, [currentUser, queueTab]);

  const handleSelectTrace = async (runId: string) => {
    setTraceError(null);
    try {
      setTraceDetail(await fetchQaRun(runId));
    } catch (err: any) {
      setTraceError(err?.message || 'Failed to load retrieval trace');
    }
  };

  const handleDecision = async (decision: ReviewDecision) => {
    if (!selectedQueueItem) return;
    if (decision !== 'approve' && !decisionReason.trim()) {
      setActionMessage({ type: 'error', text: 'Reason required for rejection or requested changes.' });
      return;
    }

    setSubmittingDecision(true);
    setActionMessage(null);

    const finalLabel =
      decision === 'approve' && selectedQueueItem.label === 'REVIEW_REQUIRED'
        ? finalLabelForApproval
        : undefined;

    try {
      const res = await decideAssessmentAction(
        selectedQueueItem.assessment_id,
        decision,
        decisionReason,
        finalLabel
      );
      setActionMessage({
        type: 'success',
        text: `Assessment marked as "${res.status}".`,
      });
      if (res.report_id) {
        setLastReportId(res.report_id);
      }
      setDecisionReason('');
      await loadQueue();
    } catch (err: any) {
      setActionMessage({ type: 'error', text: err.message || 'Decision failed' });
    } finally {
      setSubmittingDecision(false);
    }
  };

  const handleProposeCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedQueueItem || !correctionSummary || !correctionReason) return;

    setSubmittingCorrection(true);
    try {
      const res = await proposeCorrectionAction(selectedQueueItem.claim_id, {
        label: correctionLabel,
        summary: correctionSummary,
        reason: correctionReason,
      });
      setActionMessage({
        type: 'success',
        text: `Correction queued (v${res.version}).`,
      });
      setShowCorrectionModal(false);
      setCorrectionSummary('');
      setCorrectionReason('');
      await loadQueue();
    } catch (err: any) {
      setActionMessage({ type: 'error', text: err.message || 'Correction failed' });
    } finally {
      setSubmittingCorrection(false);
    }
  };

  const handlePublish = async () => {
    if (!lastReportId) return;
    setPublishing(true);
    try {
      const res = await publishReportAction(lastReportId, publishReason);
      setActionMessage({
        type: 'success',
        text: `Report published (Version ${res.version}).`,
      });
      setLastReportId(null);
      setPublishReason('');
      await loadQueue();
    } catch (err: any) {
      setActionMessage({ type: 'error', text: err.message || 'Publication failed' });
    } finally {
      setPublishing(false);
    }
  };

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Reviewer Desk</h1>
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Audit candidate claims, inspect unextracted AI triage abstentions, and approve publication.
          </p>
        </div>

        <button
          onClick={loadQueue}
          disabled={loadingQueue}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-neutral-900 hover:bg-neutral-800 text-white transition-colors cursor-pointer self-start sm:self-center"
        >
          <RefreshCw className={`w-3 h-3 ${loadingQueue ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </button>
      </div>

      {!isAuthorized && (
        <div className="p-3 rounded-xl bg-neutral-100 border border-neutral-200 text-xs text-neutral-800">
          Signed in as <strong>{currentUser.role}</strong>. Reviewer access requires a token issued by the InfoTrust
          operator: open the account menu and choose <strong>Reviewer or administrator</strong>.
        </div>
      )}

      {/* Queue Mode Selector Tabs */}
      <div className="flex items-center gap-2 p-1 bg-neutral-100 rounded-xl w-fit text-xs font-medium">
        <button
          onClick={() => {
            setQueueTab('claims');
            setActionMessage(null);
          }}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
            queueTab === 'claims'
              ? 'bg-white text-neutral-900 shadow-2xs font-semibold'
              : 'text-neutral-600 hover:text-neutral-900'
          }`}
        >
          <Layers className="w-3.5 h-3.5" />
          <span>Extracted Claims Queue ({queue.length})</span>
        </button>

        <button
          onClick={() => {
            setQueueTab('unextracted');
            setActionMessage(null);
          }}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
            queueTab === 'unextracted'
              ? 'bg-white text-neutral-900 shadow-2xs font-semibold'
              : 'text-neutral-600 hover:text-neutral-900'
          }`}
        >
          <FileQuestion className="w-3.5 h-3.5 text-amber-600" />
          <span>Unextracted Submissions Queue ({unextractedQueue.length})</span>
        </button>

        <button
          onClick={() => {
            setQueueTab('documents');
            setActionMessage(null);
          }}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
            queueTab === 'documents'
              ? 'bg-white text-neutral-900 shadow-2xs font-semibold'
              : 'text-neutral-600 hover:text-neutral-900'
          }`}
        >
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-700" />
          <span>Evidence documents{documentsCount === null ? '' : ` (${documentsCount})`}</span>
        </button>

        <button
          onClick={() => {
            setQueueTab('traces');
            setActionMessage(null);
          }}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
            queueTab === 'traces'
              ? 'bg-white text-neutral-900 shadow-2xs font-semibold'
              : 'text-neutral-600 hover:text-neutral-900'
          }`}
        >
          <Layers className="w-3.5 h-3.5 text-sky-700" />
          <span>Retrieval traces</span>
        </button>
      </div>

      {actionMessage && (
        <div
          className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
            actionMessage.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-red-50 border-red-200 text-red-900'
          }`}
        >
          <span>{actionMessage.text}</span>
          <button onClick={() => setActionMessage(null)} className="font-bold cursor-pointer">
            &times;
          </button>
        </div>
      )}

      {/* Main Review Workspace */}
      {queueTab === 'documents' ? (
        <EvidenceDocumentsPanel
          isAuthorized={isAuthorized}
          refreshKey={documentsRefreshKey}
          onCountChange={setDocumentsCount}
        />
      ) : queueTab === 'traces' ? (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
          <div className="md:col-span-5 bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
              <div className="text-xs font-semibold text-neutral-900">Recent QA retrieval runs</div>
              <button
                type="button"
                onClick={() => void loadQueue()}
                className="text-xs text-neutral-600 hover:text-neutral-900 inline-flex items-center gap-1"
              >
                <RefreshCw className={`w-3 h-3 ${loadingQueue ? 'animate-spin' : ''}`} /> Refresh
              </button>
            </div>
            {loadingQueue && traceRuns.length === 0 ? (
              <div className="py-8 text-center text-xs text-neutral-500">Loading traces...</div>
            ) : traceRuns.length === 0 ? (
              <div className="py-8 text-center text-xs text-neutral-500">
                No retrieval runs stored yet. Ask a question first, or enable QA_TRACE_ENABLED.
              </div>
            ) : (
              <div className="space-y-2 max-h-[560px] overflow-y-auto">
                {traceRuns.map(run => (
                  <button
                    key={run.id}
                    type="button"
                    onClick={() => void handleSelectTrace(run.id)}
                    className={`w-full text-left rounded-xl border p-3 transition-colors cursor-pointer ${
                      traceDetail?.id === run.id
                        ? 'border-sky-300 bg-sky-50'
                        : 'border-neutral-200 hover:bg-neutral-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-neutral-900">
                        {run.outcome || run.error_code || 'unknown'}
                      </span>
                      <span className="text-[10px] uppercase tracking-wide text-neutral-500">
                        {run.retriever}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-neutral-600">
                      {run.created_at ? new Date(run.created_at).toLocaleString() : 'time unavailable'}
                    </div>
                    <div className="mt-1 text-[11px] text-neutral-500">
                      candidates {run.candidate_count} · selected {run.selected_count}
                      {run.error_code ? ` · ${run.error_code}` : ''}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="md:col-span-7 bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
            {traceError ? (
              <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-800 text-xs">
                {traceError}
              </div>
            ) : !traceDetail ? (
              <div className="py-8 text-center text-xs text-neutral-500">
                Select a run to inspect its candidates and gate decisions.
              </div>
            ) : (
              <>
                <div className="border-b border-neutral-100 pb-2">
                  <div className="text-xs font-semibold text-neutral-900">
                    Run {traceDetail.correlation_id || traceDetail.id}
                  </div>
                  <div className="mt-1 text-[11px] text-neutral-500">
                    {traceDetail.created_at ? new Date(traceDetail.created_at).toLocaleString() : ''} ·
                    {' '}{traceDetail.retriever} · evidence IDs and decisions only (no excerpts)
                  </div>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                  <div className="rounded-lg bg-neutral-50 p-2"><div className="text-neutral-500">Outcome</div><div className="font-semibold">{traceDetail.outcome || '—'}</div></div>
                  <div className="rounded-lg bg-neutral-50 p-2"><div className="text-neutral-500">Candidates</div><div className="font-semibold">{traceDetail.candidate_count}</div></div>
                  <div className="rounded-lg bg-neutral-50 p-2"><div className="text-neutral-500">Selected</div><div className="font-semibold">{traceDetail.selected_count}</div></div>
                  <div className="rounded-lg bg-neutral-50 p-2"><div className="text-neutral-500">Retrieval</div><div className="font-semibold">{traceDetail.retrieval_ms ?? '—'} ms</div></div>
                </div>
                <div className="space-y-2 max-h-[480px] overflow-y-auto">
                  {traceDetail.candidates.length === 0 ? (
                    <div className="text-xs text-neutral-500">No candidates were stored for this run.</div>
                  ) : traceDetail.candidates.map(candidate => (
                    <div key={`${candidate.rank}-${candidate.evidence_id}`} className="rounded-xl border border-neutral-200 p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[10px] text-neutral-500">#{candidate.rank} · {candidate.evidence_id}</span>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          candidate.selected
                            ? 'bg-emerald-100 text-emerald-800'
                            : candidate.eligible
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-neutral-100 text-neutral-700'
                        }`}>
                          {candidate.selected ? 'selected' : candidate.eligible ? 'eligible' : 'excluded'}
                        </span>
                      </div>
                      <div className="text-[11px] text-neutral-600">
                        {candidate.kind || 'unknown'} · score {candidate.score ?? '—'}
                        {candidate.metadata && typeof candidate.metadata.publisher === 'string'
                          ? ` · ${candidate.metadata.publisher}` : ''}
                      </div>
                      {Array.isArray(candidate.reasons) && candidate.reasons.length > 0 && (
                        <div className="text-[10px] text-neutral-500 break-words">
                          {candidate.reasons.join(', ')}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>
      ) : queueTab === 'claims' ? (
        /* ============ CLAIMS QUEUE VIEW ============ */
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
          {/* Left: Claims Queue */}
          <div className="md:col-span-5 bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
            <div className="text-xs font-semibold text-neutral-900 border-b border-neutral-100 pb-2">
              Pending Claims ({queue.length})
            </div>

            {loadingQueue ? (
              <div className="py-8 text-center text-xs text-neutral-500">Loading claims...</div>
            ) : queue.length === 0 ? (
              <div className="py-8 text-center text-xs text-neutral-500">Claims queue is empty.</div>
            ) : (
              <div className="space-y-2 max-h-[500px] overflow-y-auto">
                {queue.map(item => {
                  const isSelected = selectedQueueItem?.assessment_id === item.assessment_id;
                  return (
                    <div
                      key={item.assessment_id}
                      onClick={() => handleSelectQueueItem(item)}
                      className={`p-3 rounded-xl border cursor-pointer transition-all space-y-1.5 ${
                        isSelected
                          ? 'border-neutral-900 bg-neutral-50 shadow-xs'
                          : 'border-neutral-200 hover:border-neutral-300 bg-white'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <LabelBadge label={item.label} size="sm" exact />
                        <span className="text-[10px] text-neutral-500 font-mono">
                          {new Date(item.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                      <div className="text-xs font-semibold text-neutral-900 truncate">
                        Claim {item.claim_id.slice(0, 10)}...
                      </div>
                      {item.priority && (
                        <div className="text-[10.5px] text-neutral-600">
                          <span className="font-semibold uppercase">Priority: {item.priority.band}</span>
                          {' '}({item.priority.score}/100)
                          {!item.priority.checkworthy && ' · not directly fact-checkable'}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Claim Detail & Decision Actions */}
          <div className="md:col-span-7 space-y-4">
            {selectedQueueItem && claimDetail ? (
              <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4">
                <div className="space-y-1 border-b border-neutral-100 pb-3">
                  <div className="text-[10px] font-semibold text-neutral-500 uppercase">Statement</div>
                  <h2 className="text-sm sm:text-base font-semibold text-neutral-950">
                    "{claimDetail.claim}"
                  </h2>
                  {selectedQueueItem.priority && (
                    <details className="text-[11px] text-neutral-700">
                      <summary className="cursor-pointer font-semibold">
                        Why this priority ({selectedQueueItem.priority.band}, {selectedQueueItem.priority.score}/100)
                      </summary>
                      <ul className="list-disc pl-5 mt-1 space-y-0.5">
                        {selectedQueueItem.priority.reasons.map((r, k) => <li key={k}>{r}</li>)}
                      </ul>
                      <p className="italic mt-1">{selectedQueueItem.priority.notice}</p>
                    </details>
                  )}
                  {(claimDetail.previous_fact_checks?.matches || []).length > 0 && (
                    <section aria-label="Earlier published fact-checks" className="mt-2 p-2 rounded-lg bg-sky-50 border border-sky-200 text-sky-950 text-[11px] space-y-1">
                      <h3 className="font-semibold">Earlier published fact-checks that may be the same claim</h3>
                      <ul className="space-y-1">
                        {(claimDetail.previous_fact_checks?.matches || []).map((m) => (
                          <li key={`${m.report_id}-${m.version}`}>
                            <a className="underline font-medium" href={`/api/v1/reports/${encodeURIComponent(m.report_id)}`} target="_blank" rel="noreferrer">“{m.claim}”</a>
                            {m.label ? <> · published label: <strong>{m.label}</strong></> : null}
                            {m.published_at ? <> · {m.published_at.slice(0, 10)}</> : null}
                            {m.stale ? <> · <strong>older than 30 days: re-check the evidence</strong></> : null}
                          </li>
                        ))}
                      </ul>
                      <p className="italic">{claimDetail.previous_fact_checks?.notice}</p>
                    </section>
                  )}
                </div>

                {/* Evidence List */}
                <div className="space-y-2">
                  <div className="text-[10px] font-semibold text-neutral-500 uppercase">
                    Retrieved Evidence ({claimDetail.evidence.length})
                  </div>
                  {claimDetail.evidence.length === 0 ? (
                    <div className="p-3 bg-neutral-50 rounded-xl text-neutral-500 text-xs text-center">
                      No external evidence attached yet.
                    </div>
                  ) : (
                    <div className="space-y-2 max-h-48 overflow-y-auto">
                      {claimDetail.evidence.map(ev => (
                        <div key={ev.id} className="p-2.5 bg-neutral-50 border border-neutral-200 rounded-xl text-xs space-y-1">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-neutral-800">{ev.publisher}</span>
                            <span className="text-[10px] font-mono text-neutral-500 uppercase">{ev.direction}</span>
                          </div>
                          <p className="text-neutral-600 italic">"{ev.excerpt}"</p>
                          <a
                            href={ev.url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[10px] text-blue-600 hover:underline"
                          >
                            <span>Source link</span>
                            <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Decision Panel */}
                <div className="p-4 bg-neutral-950 rounded-xl text-white space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold">Reviewer Decision</span>
                    <span className="text-[10px] font-mono text-neutral-500 uppercase">
                      Current: {selectedQueueItem.label}
                    </span>
                  </div>

                  {/* If item is REVIEW_REQUIRED, display the final_label selection unblocking requirement */}
                  {selectedQueueItem.label === 'REVIEW_REQUIRED' && (
                    <div className="p-2.5 bg-amber-500/10 border border-amber-500/30 rounded-lg space-y-1.5">
                      <div className="flex items-center gap-1.5 text-amber-400 text-[11px] font-semibold">
                        <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
                        <span>REVIEW_REQUIRED item: Select final verdict to approve</span>
                      </div>
                      <select
                        value={finalLabelForApproval}
                        onChange={e => setFinalLabelForApproval(e.target.value as VerificationLabel)}
                        className="w-full text-xs p-1.5 rounded bg-neutral-900 border border-neutral-700 text-white focus:outline-none"
                      >
                        <option value="SUPPORTED">SUPPORTED</option>
                        <option value="CONTRADICTED">CONTRADICTED</option>
                        <option value="PARTIALLY_SUPPORTED">PARTIALLY_SUPPORTED</option>
                        <option value="MISLEADING_CONTEXT">MISLEADING_CONTEXT</option>
                        <option value="OUTDATED">OUTDATED</option>
                        <option value="UNVERIFIED">UNVERIFIED</option>
                        <option value="INSUFFICIENT_EVIDENCE">INSUFFICIENT_EVIDENCE</option>
                      </select>
                    </div>
                  )}

                  <input
                    type="text"
                    value={decisionReason}
                    onChange={e => setDecisionReason(e.target.value)}
                    placeholder="Notes or reason (required for rejection/changes)..."
                    className="w-full text-xs p-2.5 rounded-lg bg-neutral-900 border border-neutral-800 text-white focus:outline-none"
                  />

                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleDecision('approve')}
                      disabled={submittingDecision || !isAuthorized}
                      className="flex-1 py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white font-semibold text-xs transition-colors cursor-pointer"
                    >
                      Approve
                    </button>

                    <button
                      onClick={() => handleDecision('reject')}
                      disabled={submittingDecision || !isAuthorized}
                      className="flex-1 py-1.5 px-3 rounded-lg bg-red-600 hover:bg-red-500 disabled:opacity-40 text-white font-semibold text-xs transition-colors cursor-pointer"
                    >
                      Reject
                    </button>

                    <button
                      onClick={() => handleDecision('request_changes')}
                      disabled={submittingDecision || !isAuthorized}
                      className="flex-1 py-1.5 px-3 rounded-lg bg-neutral-800 hover:bg-neutral-700 disabled:opacity-40 text-white font-semibold text-xs transition-colors cursor-pointer"
                    >
                      Changes
                    </button>

                    <button
                      onClick={() => setShowCorrectionModal(true)}
                      disabled={!isAuthorized}
                      className="py-1.5 px-2.5 rounded-lg border border-neutral-700 text-neutral-300 hover:text-white cursor-pointer"
                    >
                      Correction
                    </button>
                  </div>
                </div>

                {lastReportId && (
                  <div className="p-3.5 bg-neutral-50 rounded-xl border border-neutral-200 space-y-2 text-xs">
                    <span className="font-semibold text-neutral-900">Ready to Publish</span>
                    <input
                      type="text"
                      value={publishReason}
                      onChange={e => setPublishReason(e.target.value)}
                      placeholder="Change reason..."
                      className="w-full p-2 rounded-lg border border-neutral-200 bg-white"
                    />
                    <button
                      onClick={handlePublish}
                      disabled={publishing}
                      className="w-full py-2 bg-neutral-900 hover:bg-neutral-800 text-white font-bold rounded-lg cursor-pointer transition-colors"
                    >
                      {publishing ? 'Publishing...' : 'Publish'}
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="py-12 text-center text-xs text-neutral-500 bg-white rounded-2xl border border-neutral-200">
                Select an item to inspect.
              </div>
            )}
          </div>
        </div>
      ) : (
        /* ============ UNEXTRACTED SUBMISSIONS QUEUE VIEW ============ */
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
          {/* Left: Unextracted Queue List */}
          <div className="md:col-span-5 bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
            <div className="text-xs font-semibold text-neutral-900 border-b border-neutral-100 pb-2">
              Awaiting Human Extraction ({unextractedQueue.length})
            </div>

            {loadingQueue ? (
              <div className="py-8 text-center text-xs text-neutral-500">Loading unextracted submissions...</div>
            ) : unextractedQueue.length === 0 ? (
              <div className="py-8 text-center text-xs text-neutral-500">
                No unextracted submissions found. All items processed safely.
              </div>
            ) : (
              <div className="space-y-2 max-h-[500px] overflow-y-auto">
                {unextractedQueue.map(item => {
                  const isSelected = selectedUnextracted?.submission_id === item.submission_id;
                  const triageReason =
                    item.triage_reason ||
                    item.escalation?.reason ||
                    'AI Triage abstained / ungrounded claim';

                  return (
                    <div
                      key={item.submission_id}
                      onClick={() => setSelectedUnextracted(item)}
                      className={`p-3 rounded-xl border cursor-pointer transition-all space-y-1.5 ${
                        isSelected
                          ? 'border-neutral-900 bg-neutral-50 shadow-xs'
                          : 'border-neutral-200 hover:border-neutral-300 bg-white'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase bg-amber-50 text-amber-800 border border-amber-200">
                          {item.submission_type}
                        </span>
                        {item.language && (
                          <span className="text-[10px] font-mono text-neutral-500 uppercase">
                            Lang: {item.language}
                          </span>
                        )}
                      </div>

                      <div className="text-xs font-medium text-neutral-900 line-clamp-2">
                        {item.text || item.url || `Submission ${item.submission_id.slice(0, 8)}...`}
                      </div>

                      <div className="text-[11px] text-amber-700 truncate font-mono">
                        Escalation: {triageReason}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Raw Submission Inspection */}
          <div className="md:col-span-7 space-y-4">
            {selectedUnextracted ? (
              <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4">
                <div className="border-b border-neutral-100 pb-3 flex items-center justify-between">
                  <div>
                    <span className="text-[10px] font-semibold text-neutral-500 uppercase">Submission ID</span>
                    <div className="text-xs font-mono text-neutral-800 font-semibold">
                      {selectedUnextracted.submission_id}
                    </div>
                  </div>
                  <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-100 text-amber-800">
                    {selectedUnextracted.status}
                  </span>
                </div>

                {/* Raw statement or URL */}
                <div className="space-y-1.5">
                  <div className="text-[10px] font-semibold text-neutral-500 uppercase">Raw Input Text</div>
                  <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-200 text-xs sm:text-sm text-neutral-900 leading-relaxed font-sans whitespace-pre-wrap">
                    {selectedUnextracted.text || selectedUnextracted.url || 'No text provided'}
                  </div>
                </div>

                {/* Language & Metadata */}
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100 space-y-1">
                    <span className="text-[10px] uppercase font-semibold text-neutral-500">Language Detected</span>
                    <div className="font-semibold text-neutral-800 flex items-center gap-1.5">
                      <Globe className="w-3.5 h-3.5 text-blue-600" />
                      <span>{selectedUnextracted.language || 'English (default)'}</span>
                    </div>
                  </div>

                  <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100 space-y-1">
                    <span className="text-[10px] uppercase font-semibold text-neutral-500">Timestamp</span>
                    <div className="font-mono text-neutral-700 text-[11px] flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-neutral-500" />
                      <span>
                        {selectedUnextracted.updated_at
                          ? new Date(selectedUnextracted.updated_at).toLocaleString()
                          : selectedUnextracted.created_at
                          ? new Date(selectedUnextracted.created_at).toLocaleString()
                          : 'Recent'}
                      </span>
                    </div>
                  </div>
                </div>

                {/* Escalation Audit Details */}
                <div className="p-3.5 bg-amber-50/80 rounded-xl border border-amber-200 space-y-2 text-xs">
                  <div className="font-semibold text-amber-900 flex items-center gap-1.5">
                    <AlertCircle className="w-4 h-4 text-amber-600" />
                    <span>AI Triage Abstention Reason</span>
                  </div>
                  <p className="text-amber-800 text-[11px] leading-relaxed">
                    {selectedUnextracted.triage_reason ||
                      selectedUnextracted.escalation?.reason ||
                      'AI model abstained from claim extraction because the input text was ungrounded, ambiguous, or failed accuracy thresholds. Escalated to human reviewer desk.'}
                  </p>
                </div>
              </div>
            ) : (
              <div className="py-12 text-center text-xs text-neutral-500 bg-white rounded-2xl border border-neutral-200">
                Select an unextracted submission to review raw content.
              </div>
            )}
          </div>
        </div>
      )}

      {/* Modal */}
      {showCorrectionModal && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-3 shadow-lg border border-neutral-200 text-xs">
            <h3 className="font-semibold text-neutral-900">Propose Correction</h3>
            <form onSubmit={handleProposeCorrection} className="space-y-3">
              <select
                value={correctionLabel}
                onChange={e => setCorrectionLabel(e.target.value as VerificationLabel)}
                className="w-full p-2 border rounded-lg"
              >
                <option value="SUPPORTED">SUPPORTED</option>
                <option value="CONTRADICTED">CONTRADICTED</option>
                <option value="PARTIALLY_SUPPORTED">PARTIALLY_SUPPORTED</option>
                <option value="MISLEADING_CONTEXT">MISLEADING_CONTEXT</option>
                <option value="OUTDATED">OUTDATED</option>
                <option value="UNVERIFIED">UNVERIFIED</option>
                <option value="INSUFFICIENT_EVIDENCE">INSUFFICIENT_EVIDENCE</option>
              </select>

              <textarea
                value={correctionSummary}
                onChange={e => setCorrectionSummary(e.target.value)}
                placeholder="Corrected summary..."
                className="w-full p-2 border rounded-lg h-20"
                required
              />

              <input
                type="text"
                value={correctionReason}
                onChange={e => setCorrectionReason(e.target.value)}
                placeholder="Reason for correction..."
                className="w-full p-2 border rounded-lg"
                required
              />

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCorrectionModal(false)}
                  className="px-3 py-1.5 border rounded-lg cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingCorrection}
                  className="px-3 py-1.5 bg-neutral-900 text-white rounded-lg font-semibold cursor-pointer"
                >
                  {submittingCorrection ? 'Submitting...' : 'Propose'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
