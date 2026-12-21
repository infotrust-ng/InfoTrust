import React, { useEffect, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';
import { watchForNewVersion } from '../../pwa/newVersion';

/**
 * "New version available" with a Refresh button, shown when the site has been updated.
 * Phones: a snackbar at the bottom, in thumb reach and above the Talk button, so it
 * never covers the header. Wider screens: top centre. Placement is in index.css.
 */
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
      className="new-version-notice fixed inset-x-3 z-50 mx-auto flex max-w-md items-center gap-2 rounded-2xl border border-emerald-200 bg-white py-1.5 pl-4 pr-1.5 text-sm text-neutral-900 shadow-2xl"
    >
      <p className="min-w-0 flex-1 font-semibold">
        New version available<span className="sr-only"> for InfoTrust</span>
      </p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="inline-flex min-h-11 items-center gap-1.5 rounded-xl bg-emerald-700 px-4 text-sm font-bold text-white hover:bg-emerald-800 cursor-pointer focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-emerald-400"
      >
        <RefreshCw className="hidden h-4 w-4 sm:block" aria-hidden="true" />
        Refresh
      </button>
      <button
        type="button"
        onClick={() => setShow(false)}
        className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-neutral-500 hover:bg-neutral-100 hover:text-neutral-800 cursor-pointer focus-visible:outline-3 focus-visible:outline-emerald-400"
        aria-label="Dismiss the new version notice"
      >
        <X className="h-5 w-5" aria-hidden="true" />
      </button>
    </div>
  );
};
