import React, { useEffect, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';
import { watchForNewVersion } from '../../pwa/newVersion';

/** "A new version is available" with a Refresh button, shown when the site has been updated. */
export const NewVersionNotice: React.FC = () => {
  const [show, setShow] = useState(false);

  useEffect(() => {
    if (!import.meta.env.PROD) return;
    return watchForNewVersion(() => setShow(true));
  }, []);

  if (!show) return null;
  return (
    <div
      role="status"
      data-testid="new-version-notice"
      className="fixed inset-x-3 top-3 z-50 mx-auto flex max-w-md items-center gap-3 rounded-2xl border border-emerald-200 bg-white px-4 py-3 text-sm text-neutral-900 shadow-2xl"
    >
      <p className="flex-1 font-semibold">A new version of InfoTrust is available.</p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-2 text-xs font-extrabold uppercase tracking-wider text-white hover:bg-emerald-800 cursor-pointer"
      >
        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
        Refresh
      </button>
      <button
        type="button"
        onClick={() => setShow(false)}
        className="rounded-full p-1 text-neutral-500 hover:text-neutral-800 cursor-pointer"
        aria-label="Dismiss the new version notice"
      >
        <X className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
};
