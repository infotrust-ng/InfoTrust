import React, { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { useApi } from '../../context/ApiContext';
import { ApiError } from '../../services/api';
import type { ApprovedPage } from '../../types/api';

/** Approved pages, with a way to take one out of public use or put it back. */
export const ApprovedPagesPanel: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const { fetchApprovedPages, changePageUseAction } = useApi();
  const [pages, setPages] = useState<ApprovedPage[]>([]);
  const [loading, setLoading] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      setPages(await fetchApprovedPages());
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error && err.message ? err.message : 'Could not load approved pages.' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  const submit = async (event: React.FormEvent, page: ApprovedPage) => {
    event.preventDefault();
    if (reason.trim().length < 3) return;
    const action = page.in_use ? 'withdraw' : 'restore';
    setSaving(true);
    setMessage(null);
    try {
      await changePageUseAction(page.id, action, page.review_digest, reason.trim());
      setOpenId(null);
      setReason('');
      await load();
      setMessage({
        ok: true,
        text: page.in_use
          ? 'Page withdrawn. It is no longer used to answer questions or check claims.'
          : 'Page restored. It can be used again.',
      });
    } catch (err) {
      const text = err instanceof ApiError && err.statusCode === 409
        ? 'This page changed since you opened the list. The list has been reloaded; please try again.'
        : err instanceof Error && err.message ? err.message : 'The change was not saved.';
      await load();
      setMessage({ ok: false, text });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section aria-labelledby="approved-pages-title" className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-3">
      <h2 id="approved-pages-title" className="text-xs font-semibold text-neutral-900 border-b border-neutral-100 pb-2">
        Approved pages ({pages.filter((page) => page.in_use).length} in use)
      </h2>
      {message && (
        <p
          role={message.ok ? 'status' : 'alert'}
          className={`p-2.5 rounded-lg border text-xs ${message.ok ? 'bg-emerald-50 border-emerald-200 text-emerald-900' : 'bg-red-50 border-red-200 text-red-900'}`}
        >
          {message.text}
        </p>
      )}
      {pages.length === 0 && (
        <p className="py-4 text-center text-xs text-neutral-500">{loading ? 'Loading pages...' : 'No approved pages yet.'}</p>
      )}
      <ul className="space-y-2">
        {pages.map((page) => (
          <li key={page.id} className="p-3 rounded-xl border border-neutral-200 space-y-2">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-neutral-900">{page.title || 'Untitled page'}</p>
                {page.url && (
                  <a href={page.url} target="_blank" rel="noopener noreferrer"
                     className="inline-flex items-center gap-1 text-[11px] text-blue-700 hover:underline break-all">
                    <span>{page.url}</span>
                    <ExternalLink className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
                  </a>
                )}
                <p className="text-[11px] text-neutral-600">
                  Approved {new Date(page.approved_at).toLocaleDateString()} · {page.in_use ? 'In use' : 'Withdrawn'}
                </p>
              </div>
              {openId !== page.id && (
                <button
                  type="button"
                  onClick={() => {
                    setOpenId(page.id);
                    setReason('');
                    setMessage(null);
                  }}
                  aria-label={`${page.in_use ? 'Withdraw' : 'Restore'} ${page.title || 'this page'}`}
                  className={`flex-shrink-0 py-1.5 px-3 rounded-lg border bg-white text-xs font-semibold cursor-pointer ${
                    page.in_use ? 'border-red-300 text-red-800 hover:bg-red-50' : 'border-neutral-300 text-neutral-800 hover:bg-neutral-50'
                  }`}
                >
                  {page.in_use ? 'Withdraw' : 'Restore'}
                </button>
              )}
            </div>
            {openId === page.id && (
              <form onSubmit={(event) => submit(event, page)} className="space-y-2 text-xs">
                <label htmlFor="page-use-reason" className="block font-semibold text-neutral-900">
                  Why are you {page.in_use ? 'withdrawing' : 'restoring'} this page?
                </label>
                <input
                  id="page-use-reason"
                  type="text"
                  required
                  minLength={3}
                  maxLength={500}
                  autoFocus
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  className="w-full p-2 rounded-lg border border-neutral-300 bg-white text-neutral-900 focus:outline-none focus:ring-2 focus:ring-neutral-900"
                />
                <div className="flex gap-2">
                  <button type="submit" disabled={saving || reason.trim().length < 3}
                          className="flex-1 py-1.5 px-3 rounded-lg bg-neutral-900 disabled:opacity-40 text-white font-semibold cursor-pointer">
                    {saving ? 'Saving...' : page.in_use ? 'Confirm withdrawal' : 'Confirm restore'}
                  </button>
                  <button type="button" onClick={() => setOpenId(null)} disabled={saving}
                          className="py-1.5 px-3 rounded-lg border border-neutral-300 bg-white text-neutral-800 cursor-pointer">
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
};
