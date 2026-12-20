import React from 'react';
import {
  House,
  Library,
  Hash,
  Plus,
  Grip,
  ShieldCheck,
  Search,
} from 'lucide-react';
import { NavTab } from './Sidebar';

interface FloatingBottomNavProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  onOpenMoreMenu?: () => void;
  /** Absent while claim submission is closed: the button is hidden. */
  onAddContent?: () => void;
  /** Reviewer/admin only: when absent, the review shortcuts are hidden. */
  onQuickVerify?: () => void;
}

/**
 * Breno-style Floating Bottom Navigation
 * Mirrors apps/web/components/shell/floating-bottom-nav.tsx from Breno:
 * Left pill for core destination links + Right floating circular action buttons.
 * Replaces the traditional sidebar on mobile/PWA after login.
 */
export const FloatingBottomNav: React.FC<FloatingBottomNavProps> = ({
  activeTab,
  onSelectTab,
  onOpenMoreMenu,
  onAddContent,
  onQuickVerify,
}) => {
  const isFeed = activeTab === 'feed';
  const isReport = activeTab === 'report';
  const isReview = activeTab === 'review';

  return (
    <nav
      aria-label="Mobile Bottom Navigation"
      className="pointer-events-none fixed inset-x-0 bottom-0 z-40 flex items-center justify-between px-4 pb-[max(1rem,env(safe-area-inset-bottom,1rem))] pt-2"
    >
      {/* Left Pill: Core Navigation Items */}
      <div className="pointer-events-auto flex items-center gap-1 rounded-full border border-neutral-200/90 bg-white/95 p-1.5 shadow-xl backdrop-blur-md">
        {/* 1. Feed / Home */}
        <button
          type="button"
          onClick={() => onSelectTab('feed')}
          aria-label="Feed"
          className={`flex h-11 w-11 items-center justify-center rounded-full transition-all cursor-pointer ${
            isFeed
              ? 'border border-neutral-300 bg-neutral-100 text-emerald-800 shadow-xs font-bold'
              : 'text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900'
          }`}
          title="Verified Feed"
        >
          <House className="w-5 h-5 stroke-[2px]" />
        </button>

        {/* 2. Reports / Knowledge Library */}
        <button
          type="button"
          onClick={() => onSelectTab('report')}
          aria-label="Reports"
          className={`flex h-11 w-11 items-center justify-center rounded-full transition-all cursor-pointer ${
            isReport
              ? 'border border-neutral-300 bg-neutral-100 text-emerald-800 shadow-xs font-bold'
              : 'text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900'
          }`}
          title="Verified Reports"
        >
          <Library className="w-5 h-5 stroke-[2px]" />
        </button>

        {/* 3. Review Queue / Analyst Desk */}
        {onQuickVerify && (
        <button
          type="button"
          onClick={() => onSelectTab('review')}
          aria-label="Review Queue"
          className={`flex h-11 w-11 items-center justify-center rounded-full transition-all cursor-pointer ${
            isReview
              ? 'border border-neutral-300 bg-neutral-100 text-emerald-800 shadow-xs font-bold'
              : 'text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900'
          }`}
          title="Review Queue"
        >
          <Hash className="w-5 h-5 stroke-[2px]" />
        </button>
        )}

        {/* 4. More Menu / Grip Toggle */}
        {onOpenMoreMenu && (
          <button
            type="button"
            onClick={onOpenMoreMenu}
            aria-label="More Navigation"
            className="flex h-11 w-11 items-center justify-center rounded-full text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900 transition-all cursor-pointer"
            title="More Options"
          >
            <Grip className="w-5 h-5 stroke-[1.8px]" />
          </button>
        )}
      </div>

      {/* Right Actions: Floating + and Quick Verify Action Buttons */}
      <div className="pointer-events-auto flex items-center gap-2.5">
        {/* + Add Content / Submit Claim Button */}
        {onAddContent && (
        <button
          type="button"
          onClick={onAddContent}
          aria-label="Submit Claim or Evidence"
          className="flex h-12 w-12 items-center justify-center rounded-full border border-neutral-200/90 bg-white/95 text-neutral-900 shadow-xl backdrop-blur-md transition-all active:scale-95 hover:bg-neutral-50 cursor-pointer"
          title="Submit Claim"
        >
          <Plus className="w-6 h-6 stroke-[2.2px] text-neutral-800" />
        </button>
        )}

        {/* Primary Action Button (Verify FAB) */}
        {onQuickVerify && (
        <button
          type="button"
          onClick={onQuickVerify}
          aria-label="Audit Proofs"
          className="flex h-12 w-12 items-center justify-center rounded-full border border-emerald-600 bg-emerald-700 text-white shadow-xl transition-all active:scale-95 hover:bg-emerald-800 cursor-pointer"
          title="Verify & Audit"
        >
          <ShieldCheck className="w-5 h-5 stroke-[2.2px]" />
        </button>
        )}
      </div>
    </nav>
  );
};
