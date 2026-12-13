import React, { useState, useRef } from 'react';
import { useApi } from '../../context/ApiContext';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { SubmissionType } from '../../types/api';
import { MediaFilePicker, PrivacyNote, SubmissionTracker, SubmissionTypePicker } from '../endpoints/SubmissionsView';
import { PickedMedia, buildSubmissionPayload, isMediaKind, submissionErrorMessage } from '../../services/mediaSubmission';
import { X, Send, CheckCircle2, AlertCircle } from 'lucide-react';

interface ClaimSubmissionModalProps {
  isOpen: boolean;
  onClose: () => void;
  initialQuery?: string;
}

export const ClaimSubmissionModal: React.FC<ClaimSubmissionModalProps> = ({
  isOpen,
  onClose,
  initialQuery = '',
}) => {
  const { createSubmissionAction, currentUser, switchPersona, devAuthEnabled } = useApi();
  const modalRef = useRef<HTMLDivElement>(null);

  const [subType, setSubType] = useState<SubmissionType>('text');
  const [textInput, setTextInput] = useState(initialQuery);
  const [urlInput, setUrlInput] = useState('');
  const [language, setLanguage] = useState<'en' | 'pcm' | 'ha' | 'yo' | 'ig'>('en');
  const [media, setMedia] = useState<PickedMedia | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [trackingId, setTrackingId] = useState<string | null>(null);
  const [trackedType, setTrackedType] = useState<SubmissionType>('text');

  useFocusTrap(modalRef, isOpen, onClose);

  React.useEffect(() => {
    if (initialQuery && !textInput) {
      setTextInput(initialQuery);
    }
  }, [initialQuery]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);

    try {
      const payload = await buildSubmissionPayload({ type: subType, text: textInput, url: urlInput, language, media });

      if (currentUser.subject === 'anonymous') {
        // No silent persona switch: in production there is no demo identity to
        // switch to, and a submission without a confirmed session is a 401.
        if (!devAuthEnabled) {
          throw new Error('Sign in first to submit a claim. Use the Sign In button and a reviewer token if you are a reviewer.');
        }
        await switchPersona('public_user');
      }

      const idemKey = `idem-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
      const res = await createSubmissionAction(payload, idemKey);
      setTrackedType(subType);
      setTrackingId(res.id);
    } catch (err) {
      setError(submissionErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="submission-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/75 backdrop-blur-xs animate-in fade-in duration-200"
    >
      <div
        ref={modalRef}
        className="bg-white rounded-3xl shadow-2xl border border-neutral-200 max-w-xl w-full max-h-[90vh] flex flex-col overflow-hidden text-neutral-900"
      >
        {/* Header */}
        <div className="flex items-center justify-between p-5 border-b border-neutral-100 bg-neutral-50/80">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-emerald-700 text-white flex items-center justify-center shadow-xs">
              <Send className="w-4 h-4" />
            </div>
            <div>
              <h2 id="submission-modal-title" className="text-sm sm:text-base font-bold text-neutral-900">
                Submit Claim for Verification
              </h2>
              <p className="text-[11px] text-neutral-500 font-mono">
                Multimodal Ingestion · RFC 8785 Proof Commitment
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close submission dialog"
            className="p-2 text-neutral-400 hover:text-neutral-700 hover:bg-neutral-200/60 rounded-xl transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content Body */}
        <div className="p-5 sm:p-6 overflow-y-auto space-y-4 text-xs">
          {!trackingId ? (
            <form onSubmit={handleSubmit} className="space-y-4">
              <SubmissionTypePicker
                value={subType}
                labels={{ text: 'Statement', url: 'Web Link', pdf: 'Document' }}
                onChange={(t) => {
                  setSubType(t);
                  setMedia(null);
                  setError(null);
                }}
              />

              {/* Form Inputs */}
              {subType === 'text' && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label htmlFor="modal-submission-text" className="text-[11px] font-bold uppercase tracking-wider text-neutral-600">
                      Statement or Claim Text
                    </label>
                    <select
                      value={language}
                      onChange={(e) => setLanguage(e.target.value as any)}
                      aria-label="Language of the statement"
                      className="bg-neutral-100 border border-neutral-300 rounded-lg px-2 py-0.5 text-[11px] text-neutral-700 font-medium"
                    >
                      <option value="en">English</option>
                      <option value="pcm">Nigerian Pidgin</option>
                      <option value="ha">Hausa</option>
                      <option value="yo">Yoruba</option>
                      <option value="ig">Igbo</option>
                    </select>
                  </div>
                  <textarea
                    id="modal-submission-text"
                    rows={4}
                    value={textInput}
                    onChange={(e) => setTextInput(e.target.value)}
                    placeholder="Enter speech excerpt, viral claim, or quote to fact-check..."
                    className="w-full p-3 bg-neutral-50 border border-neutral-200 rounded-xl text-neutral-900 text-xs focus:outline-none focus:border-emerald-600 focus:bg-white transition-colors"
                  />
                </div>
              )}

              {subType === 'url' && (
                <div className="space-y-2">
                  <label htmlFor="modal-submission-url" className="text-[11px] font-bold uppercase tracking-wider text-neutral-600">
                    Target URL
                  </label>
                  <input
                    id="modal-submission-url"
                    type="url"
                    value={urlInput}
                    onChange={(e) => setUrlInput(e.target.value)}
                    placeholder="https://twitter.com/..., https://youtube.com/..."
                    className="w-full p-3 bg-neutral-50 border border-neutral-200 rounded-xl text-neutral-900 text-xs focus:outline-none focus:border-emerald-600 focus:bg-white transition-colors"
                  />
                </div>
              )}

              {isMediaKind(subType) && (
                <div className="space-y-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-neutral-600">
                    Upload {subType === 'pdf' ? 'document' : subType}
                  </span>
                  <MediaFilePicker key={subType} kind={subType} value={media} onChange={setMedia} disabled={submitting} />
                </div>
              )}

              <PrivacyNote />

              {error && (
                <div role="alert" className="p-3 bg-red-50 border border-red-200 rounded-xl text-red-700 text-xs flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 flex-shrink-0" />
                  <span>{error}</span>
                </div>
              )}

              <div className="pt-2 flex items-center justify-end">
                <button
                  type="submit"
                  disabled={submitting || (isMediaKind(subType) && !media)}
                  className="px-5 py-2.5 bg-emerald-700 hover:bg-emerald-800 text-white rounded-xl font-bold text-xs flex items-center gap-1.5 shadow-xs transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Send className={`w-3.5 h-3.5 ${submitting ? 'animate-pulse' : ''}`} />
                  <span>{submitting ? 'Submitting...' : 'Submit Claim'}</span>
                </button>
              </div>
            </form>
          ) : (
            /* Live Tracking View */
            <div className="space-y-4">
              <div className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-2xl flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-700" aria-hidden="true" />
                <span className="font-bold text-emerald-950 text-xs">Submission received</span>
              </div>

              <div className="p-4 bg-neutral-50 rounded-2xl border border-neutral-200 space-y-3">
                <div className="flex items-center justify-between text-xs pb-2 border-b border-neutral-200">
                  <span className="font-mono text-neutral-500 uppercase">Tracking ID:</span>
                  <span className="font-mono font-bold text-neutral-900 break-all">{trackingId}</span>
                </div>
                <SubmissionTracker key={trackingId} submissionId={trackingId} mediaKind={trackedType} />
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 sm:px-6 border-t border-neutral-100 bg-neutral-50 flex items-center justify-between">
          <span className="text-[11px] text-neutral-500 font-mono">
            Zero Mock Data: Direct Live Backend Ingestion
          </span>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-neutral-900 hover:bg-neutral-800 text-white rounded-xl text-xs font-semibold transition-colors cursor-pointer"
          >
            {trackingId ? 'Close' : 'Cancel'}
          </button>
        </div>
      </div>
    </div>
  );
};
