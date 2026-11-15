import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import {
  Search,
  Shield,
  ArrowRight,
  ExternalLink,
  BookOpen,
  LogIn,
  CheckCircle2,
  Sparkles,
  RefreshCw,
  X,
  FileCheck2,
} from 'lucide-react';

interface PublicPortalViewProps {
  onSelectReport: (reportId: string) => void;
  onOpenWorkspace: () => void;
  onOpenAuth: () => void;
}

export const PublicPortalView: React.FC<PublicPortalViewProps> = ({
  onSelectReport,
  onOpenWorkspace,
  onOpenAuth,
}) => {
  const { fetchFeed, currentUser, switchPersona, logout } = useApi();
  const [searchQuery, setSearchQuery] = useState('');
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [showDocsModal, setShowDocsModal] = useState(false);
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [showRegisterPrompt, setShowRegisterPrompt] = useState(false);

  const loadFeed = async () => {
    setLoading(true);
    try {
      const res = await fetchFeed();
      setReports(res.items);
    } catch {
      // Backend empty or uncontactable
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadFeed();
  }, []);

  const handleSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setSearchQuery(val);
    if (val.trim().length > 1) {
      setShowRegisterPrompt(true);
    }
  };

  const handleQuickTag = (tag: string) => {
    setSearchQuery(tag);
    setShowRegisterPrompt(true);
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
    <div className="w-full space-y-10">
      {/* Dedicated Public Header */}
      <header className="bg-white/95 backdrop-blur-md border border-neutral-200/80 rounded-2xl p-4 sm:px-6 flex items-center justify-between shadow-xs">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-xl bg-neutral-900 flex items-center justify-center text-white shadow-xs">
            <Shield className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-neutral-950 text-sm tracking-tight">
                Electoral Verify Nigeria
              </span>
              <span className="text-[10px] font-mono text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                Public Portal
              </span>
            </div>
            <p className="text-[11px] text-neutral-400 hidden sm:block">
              Open Independent Fact-Checking & Early-Warning Infrastructure
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowDocsModal(true)}
            className="flex items-center gap-1.5 text-xs text-neutral-600 hover:text-neutral-950 px-3 py-1.5 rounded-lg hover:bg-neutral-100 transition-colors cursor-pointer"
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Documentation</span>
          </button>

          <button
            onClick={() => setShowAuthModal(true)}
            className="flex items-center gap-1.5 text-xs font-semibold px-3.5 py-1.5 rounded-lg border border-neutral-200 hover:bg-neutral-50 text-neutral-800 transition-colors cursor-pointer"
          >
            <LogIn className="w-3.5 h-3.5" />
            <span>{currentUser.subject !== 'anonymous' ? 'Account' : 'Sign In'}</span>
          </button>

          <button
            onClick={onOpenWorkspace}
            className="flex items-center gap-1.5 text-xs font-semibold px-3.5 py-1.5 rounded-lg bg-neutral-900 hover:bg-neutral-800 text-white transition-colors cursor-pointer"
          >
            <span className="hidden sm:inline">Expert</span>
            <span>Workspace</span>
            <ArrowRight className="w-3 h-3" />
          </button>
        </div>
      </header>

      {/* Hero Section with Big Search Bar */}
      <section className="text-center space-y-5 pt-4 pb-2 max-w-3xl mx-auto">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-medium">
          <Sparkles className="w-3.5 h-3.5 text-emerald-600" />
          <span>Nigeria 2026 Electoral Transparency & Verification Hub</span>
        </div>

        <h1 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight leading-tight">
          Verify Election Claims in Seconds.
        </h1>
        <p className="text-xs sm:text-sm text-neutral-600 max-w-xl mx-auto leading-relaxed">
          Cross-check breaking rumors, forged INEC announcements, and viral videos against official electoral gazettes and verified press desks.
        </p>

        {/* Big Search Bar */}
        <div className="relative max-w-2xl mx-auto text-left">
          <div className="relative flex items-center">
            <Search className="w-5 h-5 text-neutral-400 absolute left-4 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={handleSearchChange}
              placeholder="Search electoral claims, polling unit incidents, BVAS notices..."
              className="w-full pl-12 pr-10 py-3.5 rounded-2xl border-2 border-neutral-200 focus:border-neutral-900 focus:outline-none bg-white text-sm shadow-sm transition-all text-neutral-900 placeholder-neutral-400"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery('')}
                className="absolute right-4 text-neutral-400 hover:text-neutral-700 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Quick search tags */}
          <div className="flex flex-wrap items-center gap-1.5 mt-3 text-xs">
            <span className="text-[11px] text-neutral-400 font-medium">Trending searches:</span>
            {[
              'Edo Election Postponement',
              'BVAS Accreditation',
              'Ondo Polling Units',
              'Official Calendar',
              'Result Collation',
            ].map(tag => (
              <button
                key={tag}
                onClick={() => handleQuickTag(tag)}
                className="px-2.5 py-1 rounded-lg bg-neutral-100 hover:bg-neutral-200 text-neutral-700 text-[11px] font-medium transition-colors cursor-pointer"
              >
                {tag}
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Registration Invitation Banner with Precise 1-Paragraph Summary */}
      {showRegisterPrompt && currentUser.subject === 'anonymous' && (
        <section className="bg-gradient-to-r from-neutral-950 to-neutral-900 text-white rounded-2xl p-5 sm:p-6 shadow-xl relative overflow-hidden animate-in fade-in slide-in-from-top-4 duration-300">
          <div className="absolute right-0 top-0 w-80 h-80 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none" />
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-5 relative z-10">
            <div className="space-y-2 max-w-2xl">
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 text-[10px] font-semibold uppercase tracking-wider">
                  Full Platform Access
                </span>
                <span className="text-xs text-neutral-400">Unlock Citizen & Fact-Checker Tools</span>
              </div>
              <h3 className="text-base sm:text-lg font-bold text-white tracking-tight">
                Searching for an unverified statement or incident?
              </h3>
              {/* Mandatory 1 short paragraph summary of benefits */}
              <p className="text-xs sm:text-sm text-neutral-300 leading-relaxed">
                Register for a free verified account to submit claims for instant multi-modal analysis, upload photos, official bulletins, and documents up to 20MB, receive real-time alerts for breaking electoral incidents in your local government area, and access tamper-proof cryptographic audit logs.
              </p>
            </div>

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 flex-shrink-0 w-full sm:w-auto">
              <button
                onClick={() => setShowAuthModal(true)}
                className="px-4 py-2.5 rounded-xl bg-white hover:bg-neutral-100 text-neutral-950 font-semibold text-xs transition-colors text-center cursor-pointer shadow-sm"
              >
                Register / Sign In
              </button>
              <button
                onClick={() => setShowRegisterPrompt(false)}
                className="px-3 py-2 text-xs text-neutral-400 hover:text-white transition-colors cursor-pointer"
              >
                Dismiss
              </button>
            </div>
          </div>
        </section>
      )}

      {/* Recent Feeds Section */}
      <section className="space-y-4">
        <div className="flex items-center justify-between border-b border-neutral-200 pb-3">
          <div>
            <h2 className="text-base font-bold text-neutral-950 tracking-tight">
              Recent Verified Feeds & Incident Reports
            </h2>
            <p className="text-xs text-neutral-500">
              {searchQuery ? `Showing results matching "${searchQuery}"` : 'Live verified electoral statements verified by accredited fact-checkers'}
            </p>
          </div>

          <button
            onClick={loadFeed}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-neutral-200 rounded-lg text-neutral-700 hover:bg-neutral-50 transition-colors cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {loading ? (
          <div className="py-12 text-center text-xs text-neutral-400">Loading verified reports...</div>
        ) : filteredReports.length === 0 ? (
          <div className="text-center py-12 bg-white rounded-2xl border border-neutral-200 p-8 space-y-3">
            <div className="w-10 h-10 rounded-full bg-neutral-100 mx-auto flex items-center justify-center text-neutral-400">
              <FileCheck2 className="w-5 h-5" />
            </div>
            <h3 className="text-sm font-semibold text-neutral-800">No matching reports found</h3>
            <p className="text-xs text-neutral-500 max-w-md mx-auto">
              No reports in the verified feed match your search. You can submit this claim for verification using the Expert Workspace.
            </p>
            <button
              onClick={onOpenWorkspace}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-neutral-900 text-white rounded-xl text-xs font-semibold hover:bg-neutral-800 transition-colors cursor-pointer"
            >
              <span>Submit this Claim in Workspace</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {filteredReports.map(report => (
              <div
                key={report.report_id}
                className="bg-white rounded-2xl border border-neutral-200 hover:border-neutral-300 p-5 shadow-xs transition-all space-y-3 flex flex-col justify-between"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <LabelBadge label={report.label} size="sm" />
                    <span className="text-[11px] font-mono text-neutral-400">
                      v{report.version} &bull; {new Date(report.published_at).toLocaleDateString()}
                    </span>
                  </div>
                  <h3 className="font-semibold text-sm sm:text-base text-neutral-950 leading-snug">
                    "{report.claim}"
                  </h3>
                  <p className="text-xs text-neutral-600 line-clamp-3 leading-relaxed">
                    {report.summary}
                  </p>
                </div>

                <div className="pt-3 border-t border-neutral-100 flex items-center justify-between">
                  <span className="text-[11px] font-mono text-neutral-400">
                    Hash: {report.integrity?.hash?.substring(0, 10)}...
                  </span>
                  <button
                    onClick={() => onSelectReport(report.report_id)}
                    className="flex items-center gap-1 text-xs font-semibold text-neutral-900 hover:underline cursor-pointer"
                  >
                    <span>Audit Report</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Documentation Modal */}
      {showDocsModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/50 backdrop-blur-xs">
          <div className="bg-white rounded-2xl max-w-xl w-full p-6 space-y-4 shadow-2xl border border-neutral-200">
            <div className="flex items-center justify-between border-b border-neutral-100 pb-3">
              <div className="flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-neutral-900" />
                <h3 className="font-bold text-sm text-neutral-950">Platform Documentation & Methodology</h3>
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
                <strong>Electoral Information & Verification Platform:</strong> A production-grade multi-agent verification system designed for the Nigerian 2026 off-cycle and general elections.
              </p>
              <div className="p-3 bg-neutral-50 rounded-xl space-y-1.5 border border-neutral-100 font-mono text-[11px]">
                <div>1. <strong>Verification Labels:</strong> SUPPORTED, CONTRADICTED, DISPUTED, UNVERIFIABLE</div>
                <div>2. <strong>Cryptographic Integrity:</strong> SHA-256 canonical UTF-8 JSON hashing on all published versions</div>
                <div>3. <strong>Anti-DDoS & BOLA:</strong> User-scoped submission idempotency & presigned private S3 object isolation</div>
                <div>4. <strong>RBAC Architecture:</strong> public_user, reviewer, admin</div>
              </div>
              <p>
                Public citizens can freely read reports and audit cryptographic integrity. To submit claims, upload documents, and receive incident notifications, authenticate via your identity provider or generate a dev token.
              </p>
            </div>

            <div className="pt-3 border-t border-neutral-100 flex justify-end">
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

      {/* Authentication Modal */}
      {showAuthModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/50 backdrop-blur-xs">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-5 shadow-2xl border border-neutral-200 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between border-b border-neutral-100 pb-3">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-neutral-900 flex items-center justify-center text-white">
                  <LogIn className="w-3.5 h-3.5" />
                </div>
                <div>
                  <h3 className="font-bold text-sm text-neutral-950">Platform Sign In</h3>
                  <p className="text-[11px] text-neutral-400">Verified Electoral Authentication</p>
                </div>
              </div>
              <button
                onClick={() => setShowAuthModal(false)}
                className="p-1 rounded-lg text-neutral-400 hover:text-neutral-900 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {currentUser.subject !== 'anonymous' ? (
              <div className="space-y-4">
                <div className="p-3.5 rounded-xl bg-neutral-50 border border-neutral-200/80 space-y-1">
                  <div className="text-[10px] uppercase font-semibold text-neutral-400 tracking-wider">Signed In As</div>
                  <div className="font-semibold text-neutral-900 text-sm truncate">{currentUser.subject}</div>
                  <div className="flex items-center gap-2 pt-1">
                    <span className="text-[10px] font-mono uppercase bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded-full font-medium">
                      Role: {currentUser.role}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    onClick={() => {
                      setShowAuthModal(false);
                      onOpenWorkspace();
                    }}
                    className="flex-1 py-2 px-3 bg-neutral-900 hover:bg-neutral-800 text-white font-semibold text-xs rounded-xl flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
                  >
                    <span>Launch Expert Workspace</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => logout()}
                    className="py-2 px-3 border border-neutral-200 hover:bg-neutral-50 text-red-600 font-semibold text-xs rounded-xl cursor-pointer transition-colors"
                  >
                    Sign Out
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <p className="text-xs text-neutral-600 leading-relaxed">
                  Select your electoral role to sign in and unlock full platform capabilities including multi-modal claim submissions, local incident subscriptions, and audit logging.
                </p>

                <div className="space-y-2">
                  <button
                    onClick={async () => {
                      await switchPersona('public_user');
                      setShowAuthModal(false);
                    }}
                    className="w-full text-left p-3 rounded-xl border border-neutral-200 hover:border-neutral-400 hover:bg-neutral-50 transition-all flex items-center justify-between cursor-pointer group"
                  >
                    <div>
                      <div className="text-xs font-semibold text-neutral-900 group-hover:text-black">
                        Citizen / Field Observer
                      </div>
                      <div className="text-[11px] text-neutral-500 font-mono">citizen-kemi@lagos.ng</div>
                    </div>
                    <span className="text-[10px] font-mono text-neutral-400 bg-neutral-100 px-2 py-0.5 rounded">public_user</span>
                  </button>

                  <button
                    onClick={async () => {
                      await switchPersona('reviewer');
                      setShowAuthModal(false);
                    }}
                    className="w-full text-left p-3 rounded-xl border border-neutral-200 hover:border-neutral-400 hover:bg-neutral-50 transition-all flex items-center justify-between cursor-pointer group"
                  >
                    <div>
                      <div className="text-xs font-semibold text-neutral-900 group-hover:text-black">
                        Fact-Checker / Reviewer
                      </div>
                      <div className="text-[11px] text-neutral-500 font-mono">reviewer-amina@elections.ng</div>
                    </div>
                    <span className="text-[10px] font-mono text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">reviewer</span>
                  </button>

                  <button
                    onClick={async () => {
                      await switchPersona('admin');
                      setShowAuthModal(false);
                    }}
                    className="w-full text-left p-3 rounded-xl border border-neutral-200 hover:border-neutral-400 hover:bg-neutral-50 transition-all flex items-center justify-between cursor-pointer group"
                  >
                    <div>
                      <div className="text-xs font-semibold text-neutral-900 group-hover:text-black">
                        System Administrator
                      </div>
                      <div className="text-[11px] text-neutral-500 font-mono">admin-chidi@inecnigeria.org</div>
                    </div>
                    <span className="text-[10px] font-mono text-purple-700 bg-purple-50 px-2 py-0.5 rounded border border-purple-200">admin</span>
                  </button>
                </div>

                <div className="pt-2 border-t border-neutral-100 flex items-center justify-between text-[11px]">
                  <span className="text-neutral-400">Need custom token?</span>
                  <button
                    onClick={() => {
                      setShowAuthModal(false);
                      onOpenAuth();
                    }}
                    className="text-neutral-900 font-semibold hover:underline cursor-pointer"
                  >
                    Open Token Console &rarr;
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
