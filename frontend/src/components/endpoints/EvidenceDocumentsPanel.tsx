import React, { useEffect, useRef, useState } from 'react';
import { ExternalLink, FileText, ShieldCheck, Sparkles } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import { ApiError } from '../../services/api';
import {
  ELECTION_TYPES,
  buildApprovalBody,
  initialScope,
  orderQueue,
  rankingById,
  type QueueOrder,
} from '../../services/evidenceReview';
import { ApprovedPagesPanel } from './ApprovedPagesPanel';
import type { DocumentApprovalRequest, EvidenceRankingItem, ReviewDocumentDetail } from '../../types/api';
import { RankingBreakdown } from './RankingBreakdown';

interface Props {
  isAuthorized: boolean;
  /** Incremented by the parent Refresh button to reload the queue. */
  refreshKey: number;
  onCountChange?: (count: number) => void;
}

type Message = { type: 'success' | 'error'; text: string };

const labelClass = 'block text-[10px] font-semibold text-neutral-500 uppercase mb-1';
const inputClass =
  'w-full text-xs p-2 rounded-lg border border-neutral-300 bg-white text-neutral-900 focus:outline-none focus:ring-2 focus:ring-neutral-900';

function describeError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    switch (err.statusCode) {
      case 401:
        return 'Your session is not authenticated. Sign in as a reviewer and try again.';
      case 403:
        return 'Reviewer access is required for this action.';
      case 404:
        return 'This document is no longer available for review.';
      case 422:
        return 'The approval request was rejected as invalid. Check the scope fields and try again.';
      default:
        return typeof err.message === 'string' && err.message ? err.message : fallback;
    }
  }
  return err instanceof Error && err.message ? err.message : fallback;
}

export const EvidenceDocumentsPanel: React.FC<Props> = ({ isAuthorized, refreshKey, onCountChange }) => {
  const {
    currentUser,
    fetchEvidenceReviewQueue,
    fetchEvidenceRanking,
    fetchReviewDocument,
    approveReviewDocumentAction,
    rejectReviewDocumentAction,
  } = useApi();

  const [pendingIds, setPendingIds] = useState<string[]>([]);
  const [summaries, setSummaries] = useState<Record<string, ReviewDocumentDetail | null>>({});
  const [loadingList, setLoadingList] = useState(false);
  const [ranking, setRanking] = useState<Record<string, EvidenceRankingItem>>({});
  const [rankingFailed, setRankingFailed] = useState(false);
  const [order, setOrder] = useState<QueueOrder>('rank');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReviewDocumentDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);

  const [jurisdiction, setJurisdiction] = useState('nigeria');
  const [electionType, setElectionType] = useState('');
  const [effectiveFrom, setEffectiveFrom] = useState('');
  /** The scope the form was filled in with, and why; cleared once the reviewer changes it. */
  const [suggested, setSuggested] = useState<{ jurisdiction: string; electionType: string; because: string } | null>(null);
  const [pendingApproval, setPendingApproval] = useState<DocumentApprovalRequest | null>(null);
  const [submitting, setSubmitting] = useState(false);
  /** Null until the reviewer opens the rejection form. */
  const [rejectReason, setRejectReason] = useState<string | null>(null);

  const selectedRef = useRef<string | null>(null);
  const messageRef = useRef<HTMLDivElement | null>(null);

  // The action buttons sit below the fold, so bring their outcome into view.
  useEffect(() => {
    if (message) messageRef.current?.scrollIntoView({ block: 'center' });
  }, [message]);

  useEffect(() => {
    onCountChange?.(pendingIds.length);
  }, [pendingIds.length]);

  const resetScope = (d: ReviewDocumentDetail | null) => {
    const start = initialScope(d);
    setJurisdiction(start.jurisdiction);
    setElectionType(start.electionType);
    setSuggested(
      start.suggestedBecause
        ? { jurisdiction: start.jurisdiction, electionType: start.electionType, because: start.suggestedBecause }
        : null
    );
    setEffectiveFrom('');
    setPendingApproval(null);
    setRejectReason(null);
  };

  const loadDetail = async (id: string, keepMessage = false) => {
    selectedRef.current = id;
    setSelectedId(id);
    setLoadingDetail(true);
    setPendingApproval(null);
    if (!keepMessage) setMessage(null);
    try {
      const d = await fetchReviewDocument(id);
      if (selectedRef.current !== id) return;
      setDetail(d);
      setSummaries(prev => ({ ...prev, [id]: d }));
      resetScope(d);
    } catch (err) {
      if (selectedRef.current !== id) return;
      setDetail(null);
      setMessage({ type: 'error', text: describeError(err, 'Failed to load document.') });
    } finally {
      if (selectedRef.current === id) setLoadingDetail(false);
    }
  };

  const loadQueue = async () => {
    if (!isAuthorized) {
      setPendingIds([]);
      setSummaries({});
      return;
    }
    setLoadingList(true);
    setMessage(null);
    try {
      const [queue, ranked] = await Promise.all([
        fetchEvidenceReviewQueue(50),
        fetchEvidenceRanking(50).then(
          r => ({ ok: true as const, r }),
          () => ({ ok: false as const, r: null }),
        ),
      ]);
      const byId = rankingById(ranked.r);
      setRanking(byId);
      setRankingFailed(!ranked.ok);
      // Kept oldest first, as the server sends it; the display order is derived.
      const ids = queue.pending_documents ?? [];
      setPendingIds(ids);
      const first = orderQueue(ids, byId, order)[0];
      const results = await Promise.allSettled(ids.map(id => fetchReviewDocument(id)));
      const next: Record<string, ReviewDocumentDetail | null> = {};
      ids.forEach((id, i) => {
        const r = results[i];
        next[id] = r.status === 'fulfilled' ? r.value : null;
      });
      setSummaries(next);
      const current = selectedRef.current;
      if (current && ids.includes(current)) {
        await loadDetail(current, true);
      } else if (ids.length > 0) {
        await loadDetail(first, true);
      } else {
        selectedRef.current = null;
        setSelectedId(null);
        setDetail(null);
      }
    } catch (err) {
      setMessage({ type: 'error', text: describeError(err, 'Failed to load evidence queue.') });
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    loadQueue();
  }, [currentUser, refreshKey, isAuthorized]);

  const handleRequestApproval = (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    const built = buildApprovalBody(detail, { jurisdiction, electionType, effectiveFrom });
    if (!built.ok) {
      setMessage({ type: 'error', text: built.error });
      return;
    }
    setMessage(null);
    setPendingApproval(built.body);
  };

  const refreshRanking = () => {
    fetchEvidenceRanking(50).then(
      r => {
        setRanking(rankingById(r));
        setRankingFailed(false);
      },
      () => setRankingFailed(true),
    );
  };

  const removeFromQueue = async (id: string) => {
    refreshRanking();
    const remaining = pendingIds.filter(x => x !== id);
    setPendingIds(remaining);
    setSummaries(prev => {
      const next = { ...prev };
      delete next[id];
      return next;
    });
    if (remaining.length > 0) {
      await loadDetail(orderQueue(remaining, ranking, order)[0], true);
    } else {
      selectedRef.current = null;
      setSelectedId(null);
      setDetail(null);
    }
  };

  const handleReject = async (e: React.FormEvent) => {
    e.preventDefault();
    const reason = rejectReason?.trim() ?? '';
    if (!detail || !selectedId || reason.length < 3) return;
    const id = selectedId;
    setSubmitting(true);
    setMessage(null);
    try {
      await rejectReviewDocumentAction(id, detail.review_digest, reason);
      setRejectReason(null);
      setMessage({ type: 'success', text: 'Document rejected. It stays private and will not be used as evidence.' });
      await removeFromQueue(id);
    } catch (err) {
      setMessage({ type: 'error', text: describeError(err, 'Rejection failed.') });
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmApproval = async () => {
    if (!detail || !pendingApproval || !selectedId) return;
    const id = selectedId;
    setSubmitting(true);
    setMessage(null);
    try {
      const res = await approveReviewDocumentAction(id, pendingApproval);
      setPendingApproval(null);
      setMessage({
        type: 'success',
        text: res.already_approved
          ? 'This version had already been approved. Removed from the pending list.'
          : 'Document version approved and admitted as evidence.',
      });
      await removeFromQueue(id);
    } catch (err) {
      setPendingApproval(null);
      if (err instanceof ApiError && err.statusCode === 409) {
        setMessage({
          type: 'error',
          text:
            'Approval was refused: the document changed since you opened it, or the scope is not valid for this version. The latest version has been reloaded; review it again before approving.',
        });
        await loadDetail(id, true);
      } else {
        setMessage({ type: 'error', text: describeError(err, 'Approval failed.') });
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (!isAuthorized) {
    return (
      <div className="py-12 text-center text-xs text-neutral-500 bg-white rounded-2xl border border-neutral-200">
        Reviewer access is required to review evidence documents.
      </div>
    );
  }

  const rep = detail?.representation;
  const shownIds = orderQueue(pendingIds, ranking, order);
  const rankOf = new Map(
    orderQueue(pendingIds, ranking, 'rank')
      .filter(id => ranking[id])
      .map((id, i) => [id, i + 1]),
  );
  const ranked = Object.keys(ranking).length > 0;
  const canApprove = !!rep && !detail?.reviewed && !!rep.series_key && rep.version_number != null;

  return (
    <div className="space-y-4">
      {message && (
        <div
          ref={messageRef}
          role={message.type === 'error' ? 'alert' : 'status'}
          className={`p-3 rounded-xl border text-xs flex items-center justify-between gap-2 ${
            message.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-red-50 border-red-200 text-red-900'
          }`}
        >
          <span>{message.text}</span>
          <button
            type="button"
            onClick={() => setMessage(null)}
            aria-label="Dismiss message"
            className="font-bold cursor-pointer"
          >
            &times;
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        {/* Left: pending documents */}
        <div className="md:col-span-5 bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-100 pb-2">
            <h2 className="text-xs font-semibold text-neutral-900">
              Pending Evidence Documents ({pendingIds.length})
            </h2>
            {ranked && pendingIds.length > 1 && (
              <div role="group" aria-label="Sort pending documents" className="inline-flex rounded-lg border border-neutral-200 p-0.5">
                {(['rank', 'oldest'] as const).map(value => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={order === value}
                    onClick={() => setOrder(value)}
                    className={`min-h-8 px-2.5 rounded-md text-[11px] font-semibold cursor-pointer ${
                      order === value ? 'bg-neutral-900 text-white' : 'text-neutral-600 hover:text-neutral-900'
                    }`}
                  >
                    {value === 'rank' ? 'By rank' : 'Oldest first'}
                  </button>
                ))}
              </div>
            )}
          </div>
          {rankingFailed && (
            <p className="text-[11px] text-neutral-500">Ranking is unavailable right now. Showing oldest first.</p>
          )}

          {loadingList ? (
            <div className="py-8 text-center text-xs text-neutral-500">Loading documents...</div>
          ) : pendingIds.length === 0 ? (
            <div className="py-8 text-center text-xs text-neutral-500">No documents awaiting review.</div>
          ) : (
            <ul className="space-y-2 max-h-[500px] overflow-y-auto">
              {shownIds.map(id => {
                const s = summaries[id]?.representation;
                const isSelected = selectedId === id;
                const score = ranking[id];
                const rank = rankOf.get(id);
                return (
                  <li key={id}>
                    <button
                      type="button"
                      onClick={() => loadDetail(id)}
                      aria-current={isSelected ? 'true' : undefined}
                      className={`w-full text-left p-3 rounded-xl border cursor-pointer transition-all space-y-1 ${
                        isSelected
                          ? 'border-neutral-900 bg-neutral-50 shadow-xs'
                          : 'border-neutral-200 hover:border-neutral-300 bg-white'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-xs font-semibold text-neutral-900 line-clamp-2">
                          {s?.title || `Document ${id.slice(0, 8)}...`}
                        </div>
                        {score && rank !== undefined && (
                          <span className="flex-shrink-0 text-right leading-tight">
                            <span className="block text-[11px] font-semibold text-neutral-900 tabular-nums">
                              <span className="sr-only">Rank </span>#{rank}
                            </span>
                            <span className="block text-[10px] text-neutral-500 tabular-nums">
                              {score.score}
                              <span aria-hidden="true">/100</span>
                              <span className="sr-only"> out of 100</span>
                            </span>
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-neutral-500 truncate font-mono">
                        {s?.canonical_url || 'URL unavailable'}
                      </div>
                      <div className="text-[10px] text-neutral-500 font-mono">
                        {s ? `${s.series_key ?? 'no series'} · v${s.version_number ?? '?'}` : 'Details unavailable'}
                      </div>
                      {score && score.flags.length > 0 && (
                        <div className="text-[10px] font-semibold text-amber-800">
                          {score.flags.length === 1 ? '1 warning' : `${score.flags.length} warnings`}
                        </div>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Right: detail and approval */}
        <div className="md:col-span-7 space-y-4">
          {loadingDetail && !detail ? (
            <div className="py-12 text-center text-xs text-neutral-500 bg-white rounded-2xl border border-neutral-200">
              Loading document...
            </div>
          ) : detail && rep ? (
            <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4" aria-busy={loadingDetail}>
              <div className="space-y-1 border-b border-neutral-100 pb-3">
                <div className="text-[10px] font-semibold text-neutral-500 uppercase">Document</div>
                <h3 className="text-sm sm:text-base font-semibold text-neutral-950 flex items-center gap-1.5">
                  <FileText className="w-4 h-4 text-neutral-500 flex-shrink-0" aria-hidden="true" />
                  <span>{rep.title || 'Untitled document'}</span>
                </h3>
                <div className="text-xs text-neutral-600">Publisher: {rep.publisher || 'Unknown'}</div>
                {rep.canonical_url ? (
                  <a
                    href={rep.canonical_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] text-blue-600 hover:underline break-all"
                  >
                    <span>{rep.canonical_url}</span>
                    <ExternalLink className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
                    <span className="sr-only">(opens original source in a new tab)</span>
                  </a>
                ) : (
                  <div className="text-[11px] text-neutral-500">No source URL recorded.</div>
                )}
              </div>

              {selectedId && ranking[selectedId] && (
                <RankingBreakdown
                  item={ranking[selectedId]}
                  rank={rankOf.get(selectedId) ?? ranking[selectedId].rank}
                  total={rankOf.size}
                />
              )}

              <dl className="grid grid-cols-2 gap-3 text-xs">
                <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100">
                  <dt className={labelClass}>Series / version</dt>
                  <dd className="font-mono text-neutral-800 break-all">
                    {rep.series_key ?? 'none'} · v{rep.version_number ?? '?'}
                  </dd>
                </div>
                <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100">
                  <dt className={labelClass}>Retrieved at</dt>
                  <dd className="font-mono text-neutral-800">
                    {rep.retrieved_at ? new Date(rep.retrieved_at).toLocaleString() : 'Unknown'}
                  </dd>
                </div>
                <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100 col-span-2">
                  <dt className={labelClass}>Content hash</dt>
                  <dd className="font-mono text-[11px] text-neutral-800 break-all">{rep.content_hash ?? 'none'}</dd>
                </div>
                <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100 col-span-2">
                  <dt className={labelClass}>Review digest (what you attest to)</dt>
                  <dd className="font-mono text-[11px] text-neutral-900 break-all">{detail.review_digest}</dd>
                </div>
              </dl>

              {detail.series_versions.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[10px] font-semibold text-neutral-500 uppercase">
                    Versions in this series ({detail.series_versions.length})
                  </div>
                  <ul className="space-y-1 text-[11px] font-mono">
                    {detail.series_versions.map(v => (
                      <li
                        key={v.id}
                        className={`flex items-center justify-between gap-2 px-2 py-1 rounded-lg border ${
                          v.id === rep.document_id ? 'border-neutral-900 bg-neutral-50' : 'border-neutral-100'
                        }`}
                      >
                        <span>
                          v{v.version_number ?? '?'}
                          {v.id === rep.document_id ? ' (this version)' : ''}
                        </span>
                        <span className="truncate text-neutral-500">{v.content_hash?.slice(0, 16) ?? ''}</span>
                        <span className={v.reviewed ? 'text-emerald-700' : 'text-amber-700'}>
                          {v.reviewed ? 'reviewed' : 'pending'}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="space-y-1.5">
                <div id="evidence-text-label" className="text-[10px] font-semibold text-neutral-500 uppercase">
                  Extracted text
                </div>
                <div
                  role="region"
                  aria-labelledby="evidence-text-label"
                  tabIndex={0}
                  className="p-3 bg-neutral-50 rounded-xl border border-neutral-200 text-xs text-neutral-900 leading-relaxed whitespace-pre-wrap max-h-80 overflow-y-auto focus:outline-none focus:ring-2 focus:ring-neutral-900"
                >
                  {detail.text_content || 'No text extracted.'}
                </div>
              </div>

              {detail.reviewed ? (
                <div role="status" className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
                  This version has already been reviewed.
                </div>
              ) : (
                <form onSubmit={handleRequestApproval} className="p-4 bg-neutral-50 rounded-xl border border-neutral-200 space-y-3">
                  <div className="text-xs font-semibold text-neutral-900">Reviewed scope</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="evidence-jurisdiction" className={labelClass}>
                        Jurisdiction
                      </label>
                      <input
                        id="evidence-jurisdiction"
                        type="text"
                        required
                        value={jurisdiction}
                        onChange={e => {
                          setJurisdiction(e.target.value);
                          setPendingApproval(null);
                        }}
                        className={inputClass}
                      />
                    </div>
                    <div>
                      <label htmlFor="evidence-election-type" className={labelClass}>
                        Election type
                      </label>
                      <select
                        id="evidence-election-type"
                        required
                        value={electionType}
                        onChange={e => {
                          setElectionType(e.target.value);
                          setPendingApproval(null);
                        }}
                        className={inputClass}
                      >
                        <option value="">Select...</option>
                        {ELECTION_TYPES.map(t => (
                          <option key={t} value={t}>
                            {t.replace(/_/g, ' ')}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="sm:col-span-2">
                      <label htmlFor="evidence-effective-from" className={labelClass}>
                        Effective from (optional: leave empty if unsure)
                      </label>
                      <input
                        id="evidence-effective-from"
                        type="datetime-local"
                        value={effectiveFrom}
                        onChange={e => {
                          setEffectiveFrom(e.target.value);
                          setPendingApproval(null);
                        }}
                        className={inputClass}
                      />
                    </div>
                  </div>

                  {suggested && suggested.jurisdiction === jurisdiction && suggested.electionType === electionType && (
                    <p className="flex items-start gap-1.5 text-[11px] leading-snug text-neutral-600">
                      <Sparkles className="w-3.5 h-3.5 mt-px shrink-0 text-neutral-500" aria-hidden="true" />
                      <span>
                        Filled in from the page. {suggested.because} Change it if it is wrong.
                      </span>
                    </p>
                  )}

                  {!canApprove && (
                    <p role="alert" className="text-[11px] text-red-800">
                      This document has no series key or version number and cannot be approved from this screen.
                    </p>
                  )}

                  {!pendingApproval ? (
                    <button
                      type="submit"
                      disabled={!canApprove || submitting || loadingDetail}
                      className="w-full py-2 px-3 rounded-lg bg-neutral-900 hover:bg-neutral-800 disabled:opacity-40 text-white font-semibold text-xs transition-colors cursor-pointer flex items-center justify-center gap-1.5"
                    >
                      <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Approve this exact version</span>
                    </button>
                  ) : (
                    <div
                      role="group"
                      aria-labelledby="evidence-confirm-heading"
                      className="p-3 rounded-xl bg-amber-50 border border-amber-300 space-y-2 text-xs text-amber-950"
                    >
                      <div id="evidence-confirm-heading" className="font-semibold">
                        Confirm approval
                      </div>
                      <p>
                        You attest that you have read <strong>{rep.title || 'this document'}</strong> (series{' '}
                        <span className="font-mono">{pendingApproval.scope.series_key}</span>, version{' '}
                        {pendingApproval.scope.version_number}) and that it is official evidence for{' '}
                        <strong>{pendingApproval.scope.jurisdiction}</strong>,{' '}
                        <strong>{pendingApproval.scope.election_type.replace(/_/g, ' ')}</strong>
                        {pendingApproval.scope.effective_from
                          ? `, effective from ${new Date(pendingApproval.scope.effective_from).toLocaleString()}`
                          : ''}
                        .
                      </p>
                      <p>
                        Review digest:{' '}
                        <span className="font-mono break-all">{pendingApproval.expected_review_digest}</span>
                      </p>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={handleConfirmApproval}
                          disabled={submitting}
                          className="flex-1 py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white font-semibold cursor-pointer"
                        >
                          {submitting ? 'Approving...' : 'Confirm approval'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setPendingApproval(null)}
                          disabled={submitting}
                          className="py-1.5 px-3 rounded-lg border border-neutral-300 bg-white text-neutral-800 cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </form>
              )}

              {!detail.reviewed && (
                <form onSubmit={handleReject} className="space-y-2">
                  {rejectReason === null ? (
                    <button
                      type="button"
                      onClick={() => {
                        setPendingApproval(null);
                        setRejectReason('');
                      }}
                      disabled={submitting || loadingDetail}
                      className="w-full py-2 px-3 rounded-lg border border-red-300 bg-white hover:bg-red-50 disabled:opacity-40 text-red-800 font-semibold text-xs transition-colors cursor-pointer"
                    >
                      Reject this document
                    </button>
                  ) : (
                    <div className="p-3 rounded-xl bg-red-50 border border-red-200 space-y-2 text-xs text-red-950">
                      <label htmlFor="evidence-reject-reason" className="block font-semibold">
                        Why are you rejecting this document?
                      </label>
                      <input
                        id="evidence-reject-reason"
                        type="text"
                        required
                        minLength={3}
                        maxLength={500}
                        autoFocus
                        value={rejectReason}
                        onChange={e => setRejectReason(e.target.value)}
                        className={inputClass}
                      />
                      <div className="flex gap-2">
                        <button
                          type="submit"
                          disabled={submitting || rejectReason.trim().length < 3}
                          className="flex-1 py-1.5 px-3 rounded-lg bg-red-700 hover:bg-red-600 disabled:opacity-40 text-white font-semibold cursor-pointer"
                        >
                          {submitting ? 'Rejecting...' : 'Confirm rejection'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setRejectReason(null)}
                          disabled={submitting}
                          className="py-1.5 px-3 rounded-lg border border-neutral-300 bg-white text-neutral-800 cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </form>
              )}
            </div>
          ) : (
            <div className="py-12 text-center text-xs text-neutral-500 bg-white rounded-2xl border border-neutral-200">
              Select a document to inspect.
            </div>
          )}
        </div>
      </div>

      {/* Reloads after an approval, so a page just approved is listed at once. */}
      <ApprovedPagesPanel refreshKey={refreshKey + pendingIds.length} />
    </div>
  );
};
