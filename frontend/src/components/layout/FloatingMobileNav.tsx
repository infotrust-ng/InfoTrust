import React from 'react';
import {
  Compass,
  FileCheck2,
  Plus,
  LayoutGrid,
  User,
  ShieldCheck,
  Send,
} from 'lucide-react';
import { useApi } from '../../context/ApiContext';

export type MobileTab = 'portal' | 'feed' | 'submit' | 'workspace' | 'auth';

interface FloatingMobileNavProps {
  currentView: string;
  onNavigate: (tab: MobileTab) => void;
  onSubmitClaim: () => void;
  onOpenA11y?: () => void;
}

export const FloatingMobileNav: React.FC<FloatingMobileNavProps> = ({
  currentView,
  onNavigate,
  onSubmitClaim,
}) => {
  const { currentUser } = useApi();

  const isPortalActive = currentView === 'portal';
  const isFeedActive = currentView === 'feed';
  const isWorkspaceActive = currentView === 'expert' || currentView === 'workspace';
  const isAuthActive = currentView === 'auth';

  return (
    <nav
      aria-label="Mobile Bottom Navigation"
      className="md:hidden fixed bottom-4 inset-x-3 max-w-sm mx-auto z-40"
    >
      <div className="bg-white/95 backdrop-blur-xl border border-neutral-200/90 shadow-[0_16px_40px_-8px_rgba(0,0,0,0.18)] rounded-full px-2.5 py-1.5 flex items-center justify-between text-xs select-none">
        {/* 1. Search / Portal Tab */}
        <button
          type="button"
          onClick={() => onNavigate('portal')}
          className={`flex-1 py-1.5 flex flex-col items-center justify-center rounded-full transition-colors cursor-pointer ${
            isPortalActive
              ? 'text-emerald-700 font-bold'
              : 'text-neutral-500 hover:text-neutral-900'
          }`}
          aria-label="Search and Home"
          aria-current={isPortalActive ? 'page' : undefined}
        >
          <Compass className={`w-5 h-5 ${isPortalActive ? 'stroke-[2.5px]' : 'stroke-2'}`} />
          <span className="text-[10px] mt-0.5 tracking-tight">Search</span>
        </button>

        {/* 2. Feed Tab */}
        <button
          type="button"
          onClick={() => onNavigate('feed')}
          className={`flex-1 py-1.5 flex flex-col items-center justify-center rounded-full transition-colors cursor-pointer ${
            isFeedActive
              ? 'text-emerald-700 font-bold'
              : 'text-neutral-500 hover:text-neutral-900'
          }`}
          aria-label="Verified Feed"
          aria-current={isFeedActive ? 'page' : undefined}
        >
          <FileCheck2 className={`w-5 h-5 ${isFeedActive ? 'stroke-[2.5px]' : 'stroke-2'}`} />
          <span className="text-[10px] mt-0.5 tracking-tight">Feed</span>
        </button>

        {/* 3. Center Floating Action Button (FAB) - Breno Style */}
        <div className="px-1 flex items-center justify-center">
          <button
            type="button"
            onClick={onSubmitClaim}
            className="w-11 h-11 rounded-full bg-emerald-700 hover:bg-emerald-800 text-white flex items-center justify-center shadow-lg shadow-emerald-700/35 active:scale-95 transition-transform cursor-pointer border-2 border-white"
            title="Submit Claim or Evidence"
            aria-label="Submit Claim or Evidence"
          >
            <Plus className="w-5 h-5 stroke-[2.75px]" />
          </button>
        </div>

        {/* 4. Workspace Tab */}
        <button
          type="button"
          onClick={() => onNavigate('workspace')}
          className={`flex-1 py-1.5 flex flex-col items-center justify-center rounded-full transition-colors cursor-pointer ${
            isWorkspaceActive
              ? 'text-emerald-700 font-bold'
              : 'text-neutral-500 hover:text-neutral-900'
          }`}
          aria-label="Workspace & Blockchain"
          aria-current={isWorkspaceActive ? 'page' : undefined}
        >
          <LayoutGrid className={`w-5 h-5 ${isWorkspaceActive ? 'stroke-[2.5px]' : 'stroke-2'}`} />
          <span className="text-[10px] mt-0.5 tracking-tight">Desk</span>
        </button>

        {/* 5. Account / Auth Tab */}
        <button
          type="button"
          onClick={() => onNavigate('auth')}
          className={`flex-1 py-1.5 flex flex-col items-center justify-center rounded-full transition-colors cursor-pointer ${
            isAuthActive
              ? 'text-emerald-700 font-bold'
              : 'text-neutral-500 hover:text-neutral-900'
          }`}
          aria-label="Observer Account"
          aria-current={isAuthActive ? 'page' : undefined}
        >
          {currentUser.subject === 'anonymous' ? (
            <>
              <User className={`w-5 h-5 ${isAuthActive ? 'stroke-[2.5px]' : 'stroke-2'}`} />
              <span className="text-[10px] mt-0.5 tracking-tight">Sign In</span>
            </>
          ) : (
            <>
              <div className="w-5 h-5 rounded-full bg-emerald-700 text-white text-[10px] font-bold flex items-center justify-center">
                {currentUser.subject.charAt(0).toUpperCase()}
              </div>
              <span className="text-[10px] mt-0.5 tracking-tight truncate max-w-[42px]">
                {currentUser.subject.split('@')[0]}
              </span>
            </>
          )}
        </button>
      </div>
    </nav>
  );
};
