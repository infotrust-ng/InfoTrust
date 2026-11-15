import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import {
  Search,
  Mic,
  Camera,
  X,
  FileCheck2,
  LayoutGrid,
  Send,
} from 'lucide-react';

interface PublicPortalViewProps {
  onSelectReport: (reportId: string) => void;
  onOpenWorkspace: () => void;
  onOpenAuth: (intent?: 'submit' | 'general') => void;
  onSubmitClaim: () => void;
}

export const PublicPortalView: React.FC<PublicPortalViewProps> = ({
  onSelectReport,
  onOpenWorkspace,
  onOpenAuth,
  onSubmitClaim,
}) => {
  const { fetchFeed, currentUser, logout } = useApi();
  const [searchQuery, setSearchQuery] = useState('');
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);

  const loadFeed = async () => {
    setLoading(true);
    try {
      const res = await fetchFeed();
      setReports(res.items);
    } catch {
      // Backend uncontactable
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadFeed();
  }, []);

  const handleSearchSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setHasSearched(true);
  };

  const handleActionSubmit = () => {
    if (currentUser.subject === 'anonymous') {
      onOpenAuth('submit');
    } else {
      onSubmitClaim();
    }
  };

  const filteredReports = reports.filter(r => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      r.claim.toLowerCase().includes(q) ||
      r.summary.toLowerCase().includes(q) ||
      r.label.toLowerCase().includes(q)
    );
  });

  return (
    <div className="min-h-screen flex flex-col justify-between">
      {/* Top Bar - Google Style: Workspace & Sign In */}
      <header className="w-full flex items-center justify-end gap-4 py-4 px-6 text-xs text-neutral-700">
        <button
          onClick={onOpenWorkspace}
          className="flex items-center gap-1.5 hover:text-neutral-950 cursor-pointer transition-colors"
          title="Expert Workspace"
        >
          <LayoutGrid className="w-4 h-4 text-neutral-500" />
          <span>Workspace</span>
        </button>

        {currentUser.subject === 'anonymous' ? (
          <button
            onClick={() => onOpenAuth('general')}
            className="px-5 py-2 rounded-full bg-neutral-900 hover:bg-neutral-800 text-white font-medium text-xs transition-colors cursor-pointer shadow-xs"
          >
            Sign in
          </button>
        ) : (
          <div className="relative">
            <button
              onClick={() => setUserMenuOpen(!userMenuOpen)}
              className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-neutral-200 bg-white hover:bg-neutral-50 text-neutral-800 transition-colors cursor-pointer"
            >
              <div className="w-5 h-5 rounded-full bg-emerald-600 text-white text-[10px] font-bold flex items-center justify-center">
                {currentUser.subject.charAt(0).toUpperCase()}
              </div>
              <span className="text-xs font-medium truncate max-w-[120px]">
                {currentUser.subject.split('@')[0]}
              </span>
            </button>

            {userMenuOpen && (
              <div className="absolute right-0 mt-2 w-52 rounded-2xl bg-white shadow-xl border border-neutral-200 py-2 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                <div className="px-4 py-2 border-b border-neutral-100">
                  <div className="text-[10px] uppercase font-semibold text-neutral-400">Signed In</div>
                  <div className="font-semibold text-neutral-900 truncate mt-0.5">{currentUser.subject}</div>
                  <div className="text-[10px] font-mono text-emerald-700 mt-0.5 uppercase">{currentUser.role}</div>
                </div>
                <div className="py-1">
                  <button
                    onClick={() => {
                      setUserMenuOpen(false);
                      handleActionSubmit();
                    }}
                    className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                  >
                    <Send className="w-3.5 h-3.5 text-neutral-400" />
                    <span>Submit Claim</span>
                  </button>
                  <button
                    onClick={() => {
                      setUserMenuOpen(false);
                      onOpenWorkspace();
                    }}
                    className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                  >
                    <LayoutGrid className="w-3.5 h-3.5 text-neutral-400" />
                    <span>Workspace</span>
                  </button>
                </div>
                <div className="border-t border-neutral-100 pt-1">
                  <button
                    onClick={() => {
                      setUserMenuOpen(false);
                      logout();
                    }}
                    className="w-full text-left px-4 py-2 text-red-600 hover:bg-neutral-50 font-medium cursor-pointer"
                  >
                    Sign out
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </header>

      {/* Main Google-like Search Center */}
      <main className="flex-1 flex flex-col items-center justify-center px-4 max-w-3xl mx-auto w-full pt-4 pb-12 space-y-6">
        {/* Centered Brand Wordmark - Clean, No extra text */}
        <div className="text-center select-none">
          <div className="text-5xl sm:text-7xl font-bold tracking-tight">
            <span className="text-neutral-900">Electoral</span>
            <span className="text-emerald-600">Verify</span>
          </div>
        </div>

        {/* Stadium Pill Search Bar with Continuous Animated Gradient Border */}
        <form onSubmit={handleSearchSubmit} className="w-full max-w-2xl">
          <div className="continuous-gradient-border rounded-full flex items-center px-4 sm:px-5 py-3 shadow-xs hover:shadow-md transition-shadow">
            <Search className="w-5 h-5 text-neutral-400 flex-shrink-0 mr-3" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                if (e.target.value.trim().length > 0) setHasSearched(true);
              }}
              placeholder="Search claims..."
              className="w-full bg-transparent text-sm sm:text-base text-neutral-900 placeholder-neutral-400 focus:outline-none"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setHasSearched(false);
                }}
                className="p-1 rounded-full text-neutral-400 hover:text-neutral-700 transition-colors cursor-pointer mr-2"
                aria-label="Clear search query"
              >
                <X className="w-4 h-4" />
              </button>
            )}

            <div className="flex items-center gap-2 text-neutral-400 pl-1 border-l border-neutral-200">
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('BVAS Accreditation');
                  setHasSearched(true);
                }}
                className="p-1 hover:text-neutral-700 cursor-pointer transition-colors"
                title="Voice simulation"
              >
                <Mic className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={handleActionSubmit}
                className="p-1 hover:text-neutral-700 cursor-pointer transition-colors"
                title="Submit evidence"
              >
                <Camera className="w-4 h-4" />
              </button>
            </div>
          </div>
        </form>

        {/* Google-Style Action Buttons: Only 2 clean buttons */}
        <div className="flex items-center justify-center gap-3 pt-1 text-xs">
          <button
            onClick={() => setHasSearched(true)}
            className="px-5 py-2 rounded-full bg-white hover:bg-neutral-100 border border-neutral-200/80 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            Search Claims
          </button>

          <button
            onClick={handleActionSubmit}
            className="px-5 py-2 rounded-full bg-white hover:bg-neutral-100 border border-neutral-200/80 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            Submit Claim
          </button>
        </div>

        {/* Search Results (appears when searched or typed) */}
        {(hasSearched || searchQuery.trim().length > 0) && (
          <section className="w-full max-w-2xl pt-4 space-y-3 animate-in fade-in duration-200">
            <div className="flex items-center justify-between text-xs text-neutral-400 px-1">
              <span>{filteredReports.length} results</span>
              <button
                onClick={() => {
                  setHasSearched(false);
                  setSearchQuery('');
                }}
                className="hover:text-neutral-700 cursor-pointer"
              >
                Clear
              </button>
            </div>

            {loading ? (
              <div className="text-center py-6 text-xs text-neutral-400">
                Searching...
              </div>
            ) : filteredReports.length === 0 ? (
              <div className="text-center py-8 bg-white/90 rounded-2xl border border-neutral-200 p-6 space-y-2">
                <FileCheck2 className="w-6 h-6 text-neutral-400 mx-auto" />
                <div className="text-xs font-semibold text-neutral-800">No verified reports found</div>
                <button
                  onClick={handleActionSubmit}
                  className="mt-2 inline-flex items-center gap-1.5 px-3 py-1.5 bg-neutral-900 text-white rounded-lg text-xs font-medium hover:bg-neutral-800 cursor-pointer"
                >
                  <span>Submit for Verification</span>
                </button>
              </div>
            ) : (
              <div className="space-y-2.5">
                {filteredReports.map(report => (
                  <div
                    key={report.report_id}
                    onClick={() => onSelectReport(report.report_id)}
                    className="bg-white/95 rounded-2xl border border-neutral-200/80 hover:border-emerald-300 p-4 transition-all cursor-pointer shadow-2xs hover:shadow-xs space-y-1.5 group"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <LabelBadge label={report.label} size="sm" />
                      <span className="text-[10px] font-mono text-neutral-400">
                        v{report.version}
                      </span>
                    </div>

                    <h3 className="font-semibold text-sm text-neutral-950 group-hover:text-emerald-700 transition-colors leading-snug">
                      "{report.claim}"
                    </h3>

                    <p className="text-xs text-neutral-600 line-clamp-2 leading-relaxed">
                      {report.summary}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </main>

      {/* Google-Style Clean Minimalist Footer */}
      <footer className="w-full border-t border-neutral-200/80 bg-white/70 backdrop-blur-md text-xs text-neutral-500">
        <div className="max-w-7xl mx-auto px-6 py-2.5 border-b border-neutral-200/50 text-[11px] text-neutral-500">
          Nigeria
        </div>
        <div className="max-w-7xl mx-auto px-6 py-3 flex items-center justify-between text-[11px]">
          <div className="flex items-center gap-5">
            <button onClick={onOpenWorkspace} className="hover:text-neutral-900 cursor-pointer">
              About
            </button>
            <button onClick={onOpenWorkspace} className="hover:text-neutral-900 cursor-pointer">
              Methodology
            </button>
          </div>

          <div className="flex items-center gap-5">
            <span className="text-neutral-400">Privacy</span>
            <span className="text-neutral-400">Terms</span>
          </div>
        </div>
      </footer>
    </div>
  );
};
