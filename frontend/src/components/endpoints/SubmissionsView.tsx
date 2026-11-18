import React, { useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { SubmissionAccepted, SubmissionDetail, SubmissionResult, SubmissionType, VerificationLabel } from '../../types/api';
import { StatusBadge } from '../common/StatusBadge';
import { LabelBadge } from '../common/LabelBadge';
import { EndpointPill } from '../common/EndpointPill';
import {
  Send,
  Upload,
  Link2,
  FileText,
  Image,
  FileCheck,
  RefreshCw,
  Download,
  Repeat,
  CheckCircle2,
  ExternalLink,
} from 'lucide-react';

export const SubmissionsView: React.FC = () => {
  const { createSubmissionAction, fetchSubmission, fetchSubmissionResult, currentUser, switchPersona } = useApi();

  const [subType, setSubType] = useState<SubmissionType>('text');
  const [textInput, setTextInput] = useState('');
  const [urlInput, setUrlInput] = useState('');
  const [language, setLanguage] = useState('en');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileBase64, setFileBase64] = useState<string | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => {
    return 'idem-' + Math.random().toString(36).substring(2, 8);
  });

  const [submitting, setSubmitting] = useState(false);
  const [acceptedResponse, setAcceptedResponse] = useState<SubmissionAccepted | null>(null);
  const [activeTrackingId, setActiveTrackingId] = useState<string | null>(null);
  const [trackedDetail, setTrackedDetail] = useState<SubmissionDetail | null>(null);
  const [submissionResult, setSubmissionResult] = useState<SubmissionResult | null>(null);
  const [trackingLoading, setTrackingLoading] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.size > 20 * 1024 * 1024) {
      setFormError('File exceeds 20MB limit');
      return;
    }

    setSelectedFile(file);
    setFormError(null);

    const reader = new FileReader();
    reader.onload = () => {
      const res = reader.result as string;
      const commaIdx = res.indexOf(',');
      const base64 = commaIdx >= 0 ? res.substring(commaIdx + 1) : res;
      setFileBase64(base64);
    };
    reader.readAsDataURL(file);
  };

  const handleGenerateKey = () => {
    setIdempotencyKey('idem-' + Math.random().toString(36).substring(2, 8));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setFormError(null);

    try {
      let payload: any = { type: subType };

      if (subType === 'text') {
        if (!textInput.trim()) throw new Error('Enter text content.');
        payload.text = textInput;
        payload.language = language;
      } else if (subType === 'url') {
        if (!urlInput.trim()) throw new Error('Enter URL.');
        payload.url = urlInput;
      } else if (subType === 'image' || subType === 'pdf') {
        if (!fileBase64 || !selectedFile) throw new Error('Choose a file to upload.');
        payload.filename = selectedFile.name;
        payload.media_type = selectedFile.type || (subType === 'pdf' ? 'application/pdf' : 'image/png');
        payload.content_base64 = fileBase64;
      }

      const res = await createSubmissionAction(payload, idempotencyKey);
      setAcceptedResponse(res);
      setActiveTrackingId(res.id);

      const detail = await fetchSubmission(res.id);
      setTrackedDetail(detail);

      try {
        const resultRes = await fetchSubmissionResult(res.id);
        setSubmissionResult(resultRes);
      } catch {}
    } catch (err: any) {
      setFormError(err.message || 'Submission failed');
    } finally {
      setSubmitting(false);
    }
  };

  const pollTracking = async () => {
    if (!activeTrackingId) return;
    setTrackingLoading(true);
    try {
      const detail = await fetchSubmission(activeTrackingId);
      setTrackedDetail(detail);

      try {
        const resultRes = await fetchSubmissionResult(activeTrackingId);
        setSubmissionResult(resultRes);
      } catch {}
    } catch (err) {
      console.warn(err);
    } finally {
      setTrackingLoading(false);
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
            Submit text, links, or documents for verification.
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
          <form onSubmit={handleSubmit} className="space-y-4">
            {/* Segmented Type Picker */}
            <div className="grid grid-cols-4 gap-1 p-1 bg-neutral-100 rounded-xl text-xs font-medium">
              {[
                { id: 'text', label: 'Text', icon: FileText },
                { id: 'url', label: 'Link', icon: Link2 },
                { id: 'image', label: 'Image', icon: Image },
                { id: 'pdf', label: 'PDF', icon: FileCheck },
              ].map(t => {
                const Icon = t.icon;
                const isSel = subType === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => {
                      setSubType(t.id as SubmissionType);
                      setSelectedFile(null);
                      setFileBase64(null);
                    }}
                    className={`flex items-center justify-center gap-1.5 py-1.5 rounded-lg transition-all cursor-pointer ${
                      isSel ? 'bg-white text-neutral-950 font-semibold shadow-xs' : 'text-neutral-500 hover:text-neutral-900'
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    <span>{t.label}</span>
                  </button>
                );
              })}
            </div>

            {/* Inputs */}
            {subType === 'text' && (
              <div className="space-y-2">
                <textarea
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
                <input
                  type="url"
                  value={urlInput}
                  onChange={e => setUrlInput(e.target.value)}
                  placeholder="https://..."
                  className="w-full px-3 py-2 text-xs border border-neutral-200 rounded-xl focus:outline-none focus:border-neutral-900 bg-neutral-50/50 font-mono"
                  required
                />
              </div>
            )}

            {(subType === 'image' || subType === 'pdf') && (
              <div className="space-y-2">
                <div className="border border-dashed border-neutral-300 hover:border-neutral-900 rounded-xl p-5 text-center bg-neutral-50/50 transition-colors">
                  <input
                    type="file"
                    id="file-upload"
                    accept={subType === 'image' ? 'image/png,image/jpeg,image/webp' : 'application/pdf'}
                    onChange={handleFileChange}
                    className="hidden"
                  />
                  <label htmlFor="file-upload" className="cursor-pointer space-y-1 block">
                    <Upload className="w-4 h-4 mx-auto text-neutral-400" />
                    <div className="text-xs font-semibold text-neutral-800">
                      {selectedFile ? selectedFile.name : 'Select file (up to 20MB)'}
                    </div>
                  </label>
                </div>
              </div>
            )}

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
              <div className="p-2.5 rounded-lg bg-red-50 text-red-800 text-xs">
                {formError}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2 px-4 rounded-xl bg-neutral-900 hover:bg-neutral-800 disabled:opacity-40 text-white font-semibold text-xs shadow-xs transition-colors flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{submitting ? 'Submitting...' : 'Submit'}</span>
            </button>
          </form>
        </div>

        {/* Tracking Column */}
        <div className="md:col-span-5 bg-white p-5 rounded-2xl border border-neutral-200 shadow-xs space-y-4">
          <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
            <span className="text-xs font-semibold text-neutral-900">Pipeline Status</span>
            {activeTrackingId && (
              <button
                onClick={pollTracking}
                disabled={trackingLoading}
                className="text-xs text-neutral-500 hover:text-neutral-900 flex items-center gap-1 cursor-pointer"
              >
                <RefreshCw className={`w-3 h-3 ${trackingLoading ? 'animate-spin' : ''}`} />
                <span>Poll</span>
              </button>
            )}
          </div>

          {acceptedResponse && (
            <div className="p-2.5 rounded-xl bg-neutral-50 border border-neutral-200 text-xs flex items-center justify-between">
              <span className="font-semibold text-neutral-900">202 Accepted</span>
              {acceptedResponse.replayed && (
                <span className="flex items-center gap-1 text-[10px] text-neutral-500">
                  <Repeat className="w-3 h-3" /> Replayed
                </span>
              )}
            </div>
          )}

          {trackedDetail ? (
            <div className="space-y-3 text-xs">
              <div className="space-y-1.5">
                {[
                  { state: 'received', label: 'Received' },
                  { state: 'validating', label: 'Validating' },
                  { state: 'processing', label: 'Processing' },
                  { state: 'awaiting_review', label: 'In Review' },
                  { state: 'completed', label: 'Completed' },
                ].map(step => {
                  const isCurrent = trackedDetail.status === step.state;
                  const order = ['received', 'validating', 'queued', 'processing', 'awaiting_review', 'completed'];
                  const isPast = order.indexOf(trackedDetail.status) > order.indexOf(step.state);

                  return (
                    <div key={step.state} className="flex items-center justify-between text-xs">
                      <span className={isCurrent ? 'font-semibold text-neutral-950' : isPast ? 'text-neutral-600' : 'text-neutral-300'}>
                        {step.label}
                      </span>
                      <span
                        className={`w-1.5 h-1.5 rounded-full ${
                          isCurrent ? 'bg-emerald-600' : isPast ? 'bg-neutral-800' : 'bg-neutral-200'
                        }`}
                      />
                    </div>
                  );
                })}
              </div>

              <div className="pt-2 border-t border-neutral-100 flex items-center justify-between text-[11px] text-neutral-500">
                <span>Status:</span>
                <StatusBadge status={trackedDetail.status} size="sm" />
              </div>

              {trackedDetail.download_url && (
                <a
                  href={trackedDetail.download_url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center justify-center gap-1 py-1.5 border border-neutral-200 rounded-lg text-neutral-700 hover:bg-neutral-50 font-medium text-xs transition-colors"
                >
                  <Download className="w-3 h-3" />
                  <span>Download Object</span>
                </a>
              )}

              {/* Real Verdict Result Card */}
              {submissionResult?.result && (
                <div className="pt-3 border-t border-neutral-200 space-y-2.5 animate-in fade-in duration-200">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-neutral-900 text-xs flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span>Verification Result</span>
                    </span>
                    {submissionResult.result.label && (
                      <LabelBadge label={submissionResult.result.label as VerificationLabel} size="sm" />
                    )}
                  </div>

                  {submissionResult.result.summary && (
                    <p className="text-neutral-700 bg-neutral-50 p-2.5 rounded-xl border border-neutral-200 text-xs leading-relaxed">
                      {submissionResult.result.summary}
                    </p>
                  )}

                  {submissionResult.result.report_id && (
                    <a
                      href={`/api/v1/reports/${submissionResult.result.report_id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] text-blue-600 hover:underline font-medium"
                    >
                      <span>View Official Published Report</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}

                  {Array.isArray(submissionResult.result.claims) && submissionResult.result.claims.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <div className="text-[10px] font-semibold text-neutral-400 uppercase">
                        Claims Breakdown ({submissionResult.result.claims.length})
                      </div>
                      {submissionResult.result.claims.map(claim => (
                        <div
                          key={claim.claim_id}
                          className="p-2 bg-neutral-50 border border-neutral-100 rounded-lg text-[11px] space-y-1"
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-medium text-neutral-900 truncate">"{claim.claim_text}"</span>
                            <LabelBadge label={claim.verdict as VerificationLabel} size="sm" />
                          </div>
                          {claim.summary && <p className="text-neutral-500 line-clamp-1">{claim.summary}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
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
