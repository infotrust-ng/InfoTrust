import React from 'react';

interface AppErrorBoundaryProps {
  children: React.ReactNode;
  /** `app` replaces the whole page; `section` keeps surrounding navigation usable. */
  scope?: 'app' | 'section';
  /** When this value changes, a section boundary clears its error (e.g. on navigation). */
  resetKey?: unknown;
}

interface AppErrorBoundaryState {
  error: Error | null;
  resetKey: unknown;
}

async function clearOfflineCopyAndReload(): Promise<void> {
  try {
    if ('serviceWorker' in navigator) {
      const registrations = await navigator.serviceWorker.getRegistrations();
      await Promise.all(registrations.map((registration) => registration.unregister()));
    }
    if ('caches' in window) {
      const keys = await caches.keys();
      // Only the app shell caches are removed; saved settings in localStorage are kept.
      await Promise.all(
        keys.filter((key) => key.startsWith('infotrust-') || key === 'verify-v1').map((key) => caches.delete(key))
      );
    }
  } finally {
    window.location.reload();
  }
}

export class AppErrorBoundary extends React.Component<AppErrorBoundaryProps, AppErrorBoundaryState> {
  state: AppErrorBoundaryState = { error: null, resetKey: this.props.resetKey };

  static getDerivedStateFromError(error: Error): Partial<AppErrorBoundaryState> {
    return { error };
  }

  static getDerivedStateFromProps(
    props: AppErrorBoundaryProps,
    state: AppErrorBoundaryState
  ): Partial<AppErrorBoundaryState> | null {
    // Navigating elsewhere clears a section error so the new view gets a fresh attempt.
    if (props.resetKey !== state.resetKey) return { error: null, resetKey: props.resetKey };
    return null;
  }

  componentDidCatch(error: Error): void {
    // Log the error class and message only; never component props/state, which can hold tokens.
    console.error(`[infoTrust] ${this.props.scope === 'section' ? 'View' : 'Application'} error: ${error.name}: ${error.message}`);
  }

  render(): React.ReactNode {
    if (!this.state.error) return this.props.children;

    if (this.props.scope === 'section') {
      return (
        <section role="alert" data-testid="section-error" className="m-4 rounded-xl border border-amber-300 bg-amber-50 p-5 text-amber-950">
          <h2 className="text-base font-semibold">This section could not be displayed</h2>
          <p className="mt-1 text-sm">The rest of infoTrust is still available. You can retry this section or choose another page.</p>
          <button
            type="button"
            onClick={() => this.setState({ error: null })}
            className="mt-3 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 cursor-pointer"
          >
            Try again
          </button>
        </section>
      );
    }

    return (
      <main role="alert" data-testid="app-error" className="mx-auto mt-[12vh] max-w-xl p-6 font-sans text-neutral-900">
        <h1 className="text-2xl font-bold">infoTrust ran into a problem</h1>
        <p className="mt-3 leading-relaxed">
          Something went wrong while showing this page. Reloading usually fixes it. If it keeps happening, clear the
          offline copy; your saved settings are kept.
        </p>
        <div className="mt-5 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-lg bg-emerald-700 px-4 py-2 font-semibold text-white hover:bg-emerald-800 cursor-pointer"
          >
            Reload
          </button>
          <button
            type="button"
            onClick={() => void clearOfflineCopyAndReload()}
            className="rounded-lg border border-neutral-400 bg-white px-4 py-2 font-semibold hover:bg-neutral-50 cursor-pointer"
          >
            Clear offline copy and reload
          </button>
        </div>
      </main>
    );
  }
}
