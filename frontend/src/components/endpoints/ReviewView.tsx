import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import {
  ClaimDetailResponse,
  ReviewDecision,
  ReviewQueueItem,
  VerificationLabel,
} from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import { EndpointPill } from '../common/EndpointPill';
import { RefreshCw, CheckCircle, XCircle, AlertCircle, Edit3, ExternalLink } from 'lucide-react';

export const ReviewView: React.FC = () => {
  const {
    currentUser,
    switchPersona,
    fetchReviewQueue,
    fetchClaimDetail,
    decideAssessmentAction,
    proposeCorrectionAction,
    publishReportAction,
  } = useApi();

  const isAuthorized = currentUser.role === 'reviewer' || currentUser.role === 'admin';

  const [queue, setQueue] = useState<ReviewQueueItem[]>([]);
  const [selectedQueueItem, setSelectedQueueItem] = useState<ReviewQueueItem | null>(null);
  const [claimDetail, setClaimDetail] = useState<ClaimDetailResponse | null>(null);
  const [loadingQueue, setLoadingQueue] = useState(false);
  const [actionMessage, setActionMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const [decisionReason, setDecisionReason] = useState('');
  const [submittingDecision, setSubmittingDecision] = useState(false);

  const [showCorrectionModal, setShowCorrectionModal] = useState(false);
  const [correctionLabel, setCorrectionLabel] = useState<VerificationLabel>('CONTRADICTED');
  const [correctionSummary, setCorrectionSummary] = useState('');
  const [correctionReason, setCorrectionReason] = useState('');
  const [submittingCorrection, setSubmittingCorrection] = useState(false);

  const [publishReason, setPublishReason] = useState('');
  const [lastReportId, setLastReportId] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);

  const loadQueue = async () => {
    setLoadingQueue(true);
    setActionMessage(null);
    try {
      const items = await fetchReviewQueue(50);
      setQueue(items);
      if (items.length > 0 && !selectedQueueItem) {
        handleSelectQueueItem(items[0]);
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
    loadQueue();
  }, [currentUser]);

  const handleDecision = async (decision: ReviewDecision) => {
    if (!selectedQueueItem) return;
    if (decision !== 'approve' && !decisionReason.trim()) {
      setActionMessage({ type: 'error', text: 'Reason required for rejection or requested changes.' });
      return;
    }

    setSubmittingDecision(true);
    setActionMessage(null);
    try {
      const res = await decideAssessmentAction(selectedQueueItem.assessment_id, decision, decisionReason);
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
            <EndpointPill method="GET" endpoint="/api/v1/review/queue" />
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Audit candidate claims and approve publication.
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
        <div className="p-3 rounded-xl bg-neutral-100 border border-neutral-200 flex items-center justify-between text-xs text-neutral-800">
          <span>Signed in as <strong>{currentUser.role}</strong>. Reviewer access required.</span>
          <button
            onClick={() => switchPersona('reviewer')}
            className="px-2.5 py-1 bg-neutral-900 text-white rounded-lg text-xs font-medium cursor-pointer"
          >
            Switch to Reviewer
          </button>
        </div>
      )}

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

      {/* Workspace */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        {/* Left: Queue */}
        <div className="md:col-span-5 bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
          <div className="text-xs font-semibold text-neutral-900 border-b border-neutral-100 pb-2">
            Pending Queue ({queue.length})
          </div>

          {loadingQueue ? (
            <div className="py-8 text-center text-xs text-neutral-400">Loading queue...</div>
          ) : queue.length === 0 ? (
            <div className="py-8 text-center text-xs text-neutral-400">Queue is empty.</div>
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
                      <LabelBadge label={item.label} size="sm" />
                      <span className="text-[10px] text-neutral-400 font-mono">
                        {new Date(item.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                    <div className="text-xs font-semibold text-neutral-900 truncate">
                      Claim {item.claim_id.slice(0, 10)}...
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Inspection & Actions */}
        <div className="md:col-span-7 space-y-4">
          {selectedQueueItem && claimDetail ? (
            <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4">
              <div className="space-y-1 border-b border-neutral-100 pb-3">
                <div className="text-[10px] font-semibold text-neutral-400 uppercase">Statement</div>
                <h2 className="text-sm sm:text-base font-semibold text-neutral-950">
                  "{claimDetail.claim}"
                </h2>
              </div>

              {/* Assessments */}
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold text-neutral-400 uppercase">Model Assessment</div>
                {claimDetail.assessments.map(a => (
                  <div key={a.id} className="p-3 bg-neutral-50 rounded-xl border border-neutral-100 space-y-1.5 text-xs">
                    <div className="flex items-center justify-between">
                      <LabelBadge label={a.label} size="sm" />
                      <span className="text-[11px] text-neutral-400">v{a.version}</span>
                    </div>
                    <p className="text-neutral-700">{a.summary}</p>
                  </div>
                ))}
              </div>

              {/* Evidence */}
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold text-neutral-400 uppercase">
                  Evidence ({claimDetail.evidence?.length || 0})
                </div>
                <div className="space-y-1.5">
                  {claimDetail.evidence.map((e, idx) => (
                    <div key={idx} className="p-2.5 rounded-xl border border-neutral-200 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-neutral-900">{e.publisher}</span>
                        <span
                          className={`text-[10px] font-medium px-2 py-0.2 rounded-full border ${
                            e.direction === 'supports'
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : e.direction === 'contradicts'
                              ? 'bg-red-50 text-red-800 border-red-200'
                              : 'bg-neutral-100 text-neutral-700 border-neutral-200'
                          }`}
                        >
                          {e.direction}
                        </span>
                      </div>
                      <p className="text-neutral-600 italic">"{e.excerpt}"</p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Reviewer Action Buttons */}
              <div className="p-4 bg-neutral-950 rounded-xl text-white space-y-3 text-xs">
                <textarea
                  rows={2}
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
            <div className="py-12 text-center text-xs text-neutral-400 bg-white rounded-2xl border border-neutral-200">
              Select an item to inspect.
            </div>
          )}
        </div>
      </div>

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
              </select>
              <textarea
                rows={3}
                value={correctionSummary}
                onChange={e => setCorrectionSummary(e.target.value)}
                placeholder="Updated summary..."
                className="w-full p-2 border rounded-lg"
                required
              />
              <input
                type="text"
                value={correctionReason}
                onChange={e => setCorrectionReason(e.target.value)}
                placeholder="Reason..."
                className="w-full p-2 border rounded-lg"
                required
              />
              <div className="flex justify-end gap-2 pt-2 border-t border-neutral-100">
                <button
                  type="button"
                  onClick={() => setShowCorrectionModal(false)}
                  className="px-3 py-1.5 border rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingCorrection}
                  className="px-3 py-1.5 bg-neutral-900 text-white font-semibold rounded-lg"
                >
                  Save
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
