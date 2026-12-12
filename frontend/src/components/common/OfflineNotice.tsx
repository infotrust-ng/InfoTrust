import React, { useEffect, useRef, useState } from 'react';
import { WifiOff } from 'lucide-react';
import { useApi } from '../../context/ApiContext';

/** "just now", "18 minutes ago", "2 hours ago", or a date for older syncs. */
function describeAge(iso: string, now: number = Date.now()): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes === 1) return '1 minute ago';
  if (minutes < 60) return `${minutes} minutes ago`;
  const hours = Math.floor(minutes / 60);
  if (hours === 1) return '1 hour ago';
  if (hours < 24) return `${hours} hours ago`;
  return `on ${new Date(iso).toLocaleDateString()}`;
}

function buildMessage(isOnline: boolean, lastSyncedAt: string | null, now: number) {
  const headline = isOnline ? "Can't reach infoTrust right now." : "You're offline.";
  if (!lastSyncedAt) {
    return {
      headline,
      detail:
        'No election updates are saved on this device yet. Connect once to save them for offline reading.',
    };
  }
  const time = new Date(lastSyncedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return {
    headline,
    detail: `Showing election updates last synced ${describeAge(lastSyncedAt, now)} (${time}). Newer information can't be checked until you reconnect.`,
  };
}

/**
 * Banner shown while the device is offline or the server is unreachable.
 *
 * The visible text refreshes every 30 seconds. Screen readers get a separate
 * live region that announces only when the offline state changes, so the
 * ticking "minutes ago" text is never re-announced.
 */
export const OfflineNotice: React.FC = () => {
  const { isOnline, usingCachedData, lastSyncedAt } = useApi();
  const show = !isOnline || usingCachedData;
  const [now, setNow] = useState(() => Date.now());
  const [announcement, setAnnouncement] = useState('');
  const wasShown = useRef(false);

  useEffect(() => {
    if (!show) return;
    const id = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(id);
  }, [show]);

  useEffect(() => {
    if (show && !wasShown.current) {
      const m = buildMessage(isOnline, lastSyncedAt, Date.now());
      setAnnouncement(`${m.headline} ${m.detail}`);
    } else if (!show && wasShown.current) {
      setAnnouncement("You're back online. Election updates are live again.");
    }
    wasShown.current = show;
  }, [show, isOnline, lastSyncedAt]);

  const message = buildMessage(isOnline, lastSyncedAt, now);

  return (
    <>
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {announcement}
      </div>
      {show && (
        <div
          className="w-full bg-amber-50 border-b border-amber-300 text-amber-950 px-4 py-2.5 flex items-start gap-3 text-sm"
          data-testid="offline-notice"
        >
          <WifiOff className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" />
          <p>
            <strong className="font-semibold">{message.headline}</strong> {message.detail}
          </p>
        </div>
      )}
    </>
  );
};
