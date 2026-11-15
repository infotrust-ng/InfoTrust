import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import {
  Search,
  Mic,
  Camera,
  Sparkles,
  ArrowRight,
  Send,
  Rss,
  ShieldCheck,
  X,
  FileCheck2,
  BookOpen,
  LayoutGrid,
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
  const [showDocsModal, setShowDocsModal] = useState(false);
  const [showRecentFeed, setShowRecentFeed] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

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

  const handleSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setSearchQuery(e.target.value);
    if (e.target.value.trim().length > 0) {
      setShowRecentFeed(true);
    }
  };

  const handleActionSubmit = () => {
    if (currentUser.subject === 'anonymous') {
      onOpenAuth('submit');
    } else {
      onSubmitClaim();
    }
  };

  const handleFeelingLucky = () => {
    if (reports.length > 0) {
      const randomReport = reports[Math.floor(Math.random() * reports.length)];
      onSelectReport(randomReport.report_id);
    } else {
      setShowRecentFeed(true);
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
    <div className="min-h-[85vh] flex flex-col justify-between">
      {/* Top Bar - Ultra Minimal Google Style */}
      <header className="w-full flex items-center justify-end gap-3 sm:gap-4 py-4 px-4 sm:px-6 text-xs text-neutral-700">
        <button
          onClick={() => setShowDocsModal(true)}
          className="hover:text-neutral-950 hover:underline cursor-pointer transition-colors"
        >
          Docs
        </button>

        <button
          onClick={onOpenWorkspace}
          className="flex items-center gap-1.5 hover:text-neutral-950 cursor-pointer transition-colors"
          title="Open Technical Workspace"
        >
          <LayoutGrid className="w-4 h-4 text-neutral-500" />
          <span className="hidden sm:inline">Workspace</span>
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
              <div className="absolute right-0 mt-2 w-56 rounded-2xl bg-white shadow-xl border border-neutral-200 py-2 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                <div className="px-4 py-2 border-b border-neutral-100">
                  <div className="text-[10px] uppercase font-semibold text-neutral-400">Signed In As</div>
                  <div className="font-semibold text-neutral-900 truncate mt-0.5">{currentUser.subject}</div>
                  <div className="text-[10px] font-mono text-emerald-700 mt-0.5 uppercase">Role: {currentUser.role}</div>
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
                    <span>Expert Workspace</span>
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
      <main className="flex-1 flex flex-col items-center justify-center px-4 max-w-4xl mx-auto w-full pt-8 pb-12 space-y-7">
        {/* Centered Brand Wordmark */}
        <div className="text-center select-none space-y-1">
          <div className="text-4xl sm:text-6xl font-black tracking-tight text-neutral-900 flex items-center justify-center gap-0.5">
            <span>Electoral</span>
            <span className="text-emerald-600">Verify</span>
          </div>
          <div className="text-[11px] font-mono text-neutral-400 uppercase tracking-widest">
            Nigeria 2026
          </div>
        </div>

        {/* Stadium Pill Search Bar with Continuous Animated Gradient Border */}
        <div className="w-full max-w-2xl">
          <div className="continuous-gradient-border rounded-full flex items-center px-4 sm:px-5 py-3 shadow-xs hover:shadow-md transition-shadow">
            <Search className="w-5 h-5 text-neutral-400 flex-shrink-0 mr-3" />
            <input
              type="text"
              value={searchQuery}
              onChange={handleSearchChange}
              placeholder="Search candidate claims, INEC bulletins, polling units..."
              className="w-full bg-transparent text-sm sm:text-base text-neutral-900 placeholder-neutral-400 focus:outline-none"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery('')}
                className="p-1 rounded-full text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100 transition-colors cursor-pointer mr-2"
                aria-label="Clear search query"
              >
                <X className="w-4 h-4" />
              </button>
            )}

            <div className="flex items-center gap-2 text-neutral-400 pl-1 border-l border-neutral-200">
              <button
                type="button"
                onClick={() => setSearchQuery('BVAS Accreditation')}
                className="p-1 hover:text-neutral-700 cursor-pointer transition-colors"
                title="Voice search simulation"
              >
                <Mic className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={handleActionSubmit}
                className="p-1 hover:text-neutral-700 cursor-pointer transition-colors"
                title="Upload image / document evidence"
              >
                <Camera className="w-4 h-4" />
              </button>
              <div className="hidden sm:inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 text-[10px] font-semibold border border-emerald-200 select-none">
                <Sparkles className="w-3 h-3 text-emerald-600" />
                <span>Verify</span>
              </div>
            </div>
          </div>
        </div>

        {/* Google-Style Action Buttons */}
        <div className="flex flex-wrap items-center justify-center gap-2 pt-1 text-xs">
          <button
            onClick={handleActionSubmit}
            className="flex items-center gap-1.5 px-4 py-2 rounded-full bg-white hover:bg-neutral-100 border border-neutral-200/80 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            <Send className="w-3.5 h-3.5 text-emerald-600" />
            <span>Submit Content</span>
          </button>

          <button
            onClick={() => setShowRecentFeed(!showRecentFeed)}
            className="flex items-center gap-1.5 px-4 py-2 rounded-full bg-white hover:bg-neutral-100 border border-neutral-200/80 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            <Rss className="w-3.5 h-3.5 text-neutral-500" />
            <span>{showRecentFeed ? 'Hide Recent' : 'Recent Feeds'}</span>
          </button>

          <button
            onClick={() => {
              if (reports.length > 0) onSelectReport(reports[0].report_id);
            }}
            className="flex items-center gap-1.5 px-4 py-2 rounded-full bg-white hover:bg-neutral-100 border border-neutral-200/80 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            <ShieldCheck className="w-3.5 h-3.5 text-teal-600" />
            <span>Audit SHA-256</span>
          </button>

          <button
            onClick={handleFeelingLucky}
            className="flex items-center gap-1.5 px-4 py-2 rounded-full bg-white hover:bg-neutral-100 border border-neutral-200/80 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            <Sparkles className="w-3.5 h-3.5 text-amber-500" />
            <span>I'm Feeling Lucky</span>
          </button>
        </div>

        {/* Nigerian Languages Line (Directly from Google Nigeria homepage) */}
        <div className="text-[11px] text-neutral-500 text-center pt-2 select-none">
          Electoral Verify offered in:{' '}
          <button
            onClick={() => setSearchQuery('Hausa')}
            className="text-emerald-700 hover:underline mx-1 cursor-pointer"
          >
            Hausa
          </button>
          <button
            onClick={() => setSearchQuery('Igbo')}
            className="text-emerald-700 hover:underline mx-1 cursor-pointer"
          >
            Igbo
          </button>
          <button
            onClick={() => setSearchQuery('Yoruba')}
            className="text-emerald-700 hover:underline mx-1 cursor-pointer"
          >
            Èdè Yorùbá
          </button>
          <button
            onClick={() => setSearchQuery('INEC')}
            className="text-emerald-700 hover:underline mx-1 cursor-pointer"
          >
            Nigerian Pidgin
          </button>
        </div>

        {/* Google-Style Search Results / Recent Feed Container */}
        {(showRecentFeed || searchQuery.trim().length > 0) && (
          <section className="w-full max-w-2xl pt-6 space-y-4 animate-in fade-in duration-200">
            <div className="flex items-center justify-between border-b border-neutral-200 pb-2 text-xs text-neutral-500">
              <span>
                {searchQuery
                  ? `About ${filteredReports.length} verified results`
                  : 'Recent Verified Electoral Feeds'}
              </span>
              <button
                onClick={() => setShowRecentFeed(false)}
                className="hover:text-neutral-900 cursor-pointer"
              >
                Close
              </button>
            </div>

            {loading ? (
              <div className="text-center py-8 text-xs text-neutral-400">
                Loading verified claims...
              </div>
            ) : filteredReports.length === 0 ? (
              <div className="text-center py-8 bg-white/90 rounded-2xl border border-neutral-200 p-6 space-y-2">
                <FileCheck2 className="w-6 h-6 text-neutral-400 mx-auto" />
                <div className="text-xs font-semibold text-neutral-800">No verified reports matching this query</div>
                <div className="text-[11px] text-neutral-500">
                  You can submit this statement for independent analysis.
                </div>
                <button
                  onClick={handleActionSubmit}
                  className="mt-2 inline-flex items-center gap-1.5 px-3 py-1.5 bg-neutral-900 text-white rounded-lg text-xs font-medium hover:bg-neutral-800 cursor-pointer"
                >
                  <span>Submit Claim</span>
                  <ArrowRight className="w-3 h-3" />
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                {filteredReports.map(report => (
                  <div
                    key={report.report_id}
                    onClick={() => onSelectReport(report.report_id)}
                    className="bg-white/95 rounded-2xl border border-neutral-200/80 hover:border-emerald-300 p-4 transition-all cursor-pointer shadow-2xs hover:shadow-xs space-y-2 group"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <LabelBadge label={report.label} size="sm" />
                      <span className="text-[10px] font-mono text-neutral-400">
                        v{report.version} &bull; {new Date(report.published_at).toLocaleDateString()}
                      </span>
                    </div>

                    <h3 className="font-semibold text-sm text-neutral-950 group-hover:text-emerald-700 transition-colors leading-snug">
                      "{report.claim}"
                    </h3>

                    <p className="text-xs text-neutral-600 line-clamp-2 leading-relaxed">
                      {report.summary}
                    </p>

                    <div className="pt-2 flex items-center justify-between text-[10px] text-neutral-400 font-mono">
                      <span>SHA: {report.integrity?.hash?.substring(0, 12)}...</span>
                      <span className="text-neutral-900 group-hover:text-emerald-700 font-medium flex items-center gap-1">
                        Audit Report <ArrowRight className="w-3 h-3" />
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </main>

      {/* Google-Style Footer */}
      <footer className="w-full border-t border-neutral-200/80 bg-white/70 backdrop-blur-md text-xs text-neutral-500">
        <div className="max-w-7xl mx-auto px-6 py-2.5 border-b border-neutral-200/50 text-[11px] font-medium text-neutral-600">
          Nigeria &bull; Electoral Verification Infrastructure
        </div>
        <div className="max-w-7xl mx-auto px-6 py-3 flex flex-col sm:flex-row items-center justify-between gap-3 text-[11px]">
          <div className="flex flex-wrap items-center gap-4 sm:gap-6">
            <button onClick={() => setShowDocsModal(true)} className="hover:text-neutral-900 cursor-pointer">
              About
            </button>
            <button onClick={() => setShowDocsModal(true)} className="hover:text-neutral-900 cursor-pointer">
              Methodology
            </button>
            <button onClick={onOpenWorkspace} className="hover:text-neutral-900 cursor-pointer">
              Approved Sources
            </button>
            <button onClick={() => setShowDocsModal(true)} className="hover:text-neutral-900 cursor-pointer">
              How Verification Works
            </button>
          </div>

          <div className="font-mono text-neutral-400 text-[10px] hidden md:block">
            100% Nonpartisan &bull; SHA-256 Tamper-Proof Anchors
          </div>

          <div className="flex items-center gap-4 sm:gap-6">
            <span className="text-neutral-400">Privacy</span>
            <span className="text-neutral-400">Terms</span>
            <button onClick={onOpenWorkspace} className="hover:text-neutral-900 cursor-pointer">
              Expert Mode
            </button>
          </div>
        </div>
      </footer>

      {/* Documentation Modal */}
      {showDocsModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/50 backdrop-blur-xs">
          <div className="bg-white rounded-3xl max-w-lg w-full p-6 sm:p-8 space-y-4 shadow-2xl border border-neutral-200 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between border-b border-neutral-100 pb-3">
              <div className="flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-neutral-900" />
                <h3 className="font-bold text-sm text-neutral-950">Methodology & Standards</h3>
              </div>
              <button
                onClick={() => setShowDocsModal(false)}
                className="p-1 rounded-lg text-neutral-400 hover:text-neutral-900 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs text-neutral-600 leading-relaxed max-h-[60vh] overflow-y-auto pr-2">
              <p>
                <strong>Electoral Information & Verification Platform:</strong> A nonpartisan early-warning and truth-verification system built for the Nigerian 2026 electoral cycle.
              </p>
              <div className="p-3 bg-neutral-50 rounded-2xl space-y-1.5 font-mono text-[11px] border border-neutral-100">
                <div>1. <strong>Verification Labels:</strong> SUPPORTED, CONTRADICTED, DISPUTED, UNVERIFIABLE</div>
                <div>2. <strong>AI Assessment Safeguard:</strong> Automated models never publish without accredited human review</div>
                <div>3. <strong>Tamper-Proof Audit:</strong> SHA-256 canonical UTF-8 JSON hashing on all published versions</div>
                <div>4. <strong>Submissions:</strong> Authenticated citizen & monitor submission pipeline</div>
              </div>
              <p>
                Public users can freely search and verify cryptographic hashes. To submit claims, upload documents, and manage queues, authenticate as a citizen or reviewer.
              </p>
            </div>

            <div className="pt-2 flex justify-end">
              <button
                onClick={() => setShowDocsModal(false)}
                className="px-4 py-2 bg-neutral-900 text-white font-semibold text-xs rounded-xl hover:bg-neutral-800 cursor-pointer"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
