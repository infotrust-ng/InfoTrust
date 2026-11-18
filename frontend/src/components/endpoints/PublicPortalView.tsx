import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import {
  Search,
  Mic,
  Camera,
  X,
  Plus,
  Sparkles,
  Paperclip,
  Compass,
  FileCheck2,
  LayoutGrid,
  Send,
  ShieldCheck,
  Activity,
  Code2,
  Shield,
  ExternalLink,
  Globe,
  CheckCircle2,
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
  const [appsMenuOpen, setAppsMenuOpen] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [aiMode, setAiMode] = useState(false);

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

  const handleLucky = () => {
    if (reports.length > 0) {
      const randomReport = reports[Math.floor(Math.random() * reports.length)];
      onSelectReport(randomReport.report_id);
    } else {
      setSearchQuery('INEC Official Schedule 2026');
      setHasSearched(true);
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
      {/* Authentic Platform Header: Logo & Branding on Left, Nav & Auth on Right */}
      <header className="w-full flex items-center justify-between py-3.5 px-6 sm:px-8 border-b border-neutral-200/70 bg-white/80 backdrop-blur-md select-none sticky top-0 z-40">
        {/* Left: Brand Wordmark with Emblem */}
        <div
          onClick={() => {
            setSearchQuery('');
            setHasSearched(false);
          }}
          className="flex items-center gap-2.5 cursor-pointer group"
        >
          <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-emerald-600 to-teal-500 text-white flex items-center justify-center shadow-xs group-hover:scale-105 transition-transform">
            <ShieldCheck className="w-5 h-5 text-white" />
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-base sm:text-lg font-bold text-neutral-950 tracking-tight">
              Electoral<span className="text-emerald-600">Verify</span>
            </span>
            <span className="hidden sm:inline-block text-[10px] font-semibold text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full uppercase tracking-wider">
              Nigeria 2026
            </span>
          </div>
        </div>

        {/* Right: Navigation, Apps Drawer & Authentication */}
        <div className="flex items-center gap-4 sm:gap-5 text-xs text-neutral-700">
          <button
            onClick={() => {
              setSearchQuery('');
              setHasSearched(true);
            }}
            className="hover:text-emerald-700 font-medium transition-colors cursor-pointer hidden sm:block"
          >
            Verified Feed
          </button>

          <button
            onClick={onOpenWorkspace}
            className="hover:text-emerald-700 font-medium transition-colors cursor-pointer"
          >
            Workspace
          </button>

          {/* 9-dot Platform Tools Launcher */}
          <div className="relative">
            <button
              onClick={() => {
                setAppsMenuOpen(!appsMenuOpen);
                setUserMenuOpen(false);
              }}
              className="p-2 rounded-full hover:bg-neutral-100 text-neutral-600 hover:text-neutral-900 transition-colors cursor-pointer"
              title="Platform services & tools"
              aria-label="Platform tools"
            >
              <LayoutGrid className="w-4 h-4" />
            </button>

            {appsMenuOpen && (
              <div className="absolute right-0 mt-2 w-72 rounded-3xl bg-white shadow-2xl border border-neutral-200/90 p-4 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                <div className="text-[11px] font-semibold text-neutral-400 uppercase tracking-wider px-2 mb-2">
                  Electoral Services
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <button
                    onClick={() => {
                      setAppsMenuOpen(false);
                      setHasSearched(true);
                    }}
                    className="flex flex-col items-center justify-center p-2.5 rounded-2xl hover:bg-emerald-50/50 transition-colors cursor-pointer group text-center"
                  >
                    <div className="w-10 h-10 rounded-2xl bg-emerald-50 text-emerald-700 flex items-center justify-center mb-1 group-hover:scale-105 transition-transform">
                      <FileCheck2 className="w-5 h-5" />
                    </div>
                    <span className="text-[11px] font-medium text-neutral-800">Public Feed</span>
                  </button>

                  <button
                    onClick={() => {
                      setAppsMenuOpen(false);
                      handleActionSubmit();
                    }}
                    className="flex flex-col items-center justify-center p-2.5 rounded-2xl hover:bg-emerald-50/50 transition-colors cursor-pointer group text-center"
                  >
                    <div className="w-10 h-10 rounded-2xl bg-teal-50 text-teal-700 flex items-center justify-center mb-1 group-hover:scale-105 transition-transform">
                      <Send className="w-5 h-5" />
                    </div>
                    <span className="text-[11px] font-medium text-neutral-800">Submit Claim</span>
                  </button>

                  <button
                    onClick={() => {
                      setAppsMenuOpen(false);
                      onOpenWorkspace();
                    }}
                    className="flex flex-col items-center justify-center p-2.5 rounded-2xl hover:bg-emerald-50/50 transition-colors cursor-pointer group text-center"
                  >
                    <div className="w-10 h-10 rounded-2xl bg-cyan-50 text-cyan-700 flex items-center justify-center mb-1 group-hover:scale-105 transition-transform">
                      <ShieldCheck className="w-5 h-5" />
                    </div>
                    <span className="text-[11px] font-medium text-neutral-800">Arbitrum Anchor</span>
                  </button>

                  <button
                    onClick={() => {
                      setAppsMenuOpen(false);
                      onOpenWorkspace();
                    }}
                    className="flex flex-col items-center justify-center p-2.5 rounded-2xl hover:bg-emerald-50/50 transition-colors cursor-pointer group text-center"
                  >
                    <div className="w-10 h-10 rounded-2xl bg-amber-50 text-amber-700 flex items-center justify-center mb-1 group-hover:scale-105 transition-transform">
                      <Activity className="w-5 h-5" />
                    </div>
                    <span className="text-[11px] font-medium text-neutral-800">Review Queue</span>
                  </button>

                  <button
                    onClick={() => {
                      setAppsMenuOpen(false);
                      onOpenWorkspace();
                    }}
                    className="flex flex-col items-center justify-center p-2.5 rounded-2xl hover:bg-emerald-50/50 transition-colors cursor-pointer group text-center"
                  >
                    <div className="w-10 h-10 rounded-2xl bg-blue-50 text-blue-700 flex items-center justify-center mb-1 group-hover:scale-105 transition-transform">
                      <Code2 className="w-5 h-5" />
                    </div>
                    <span className="text-[11px] font-medium text-neutral-800">API Explorer</span>
                  </button>

                  <button
                    onClick={() => {
                      setAppsMenuOpen(false);
                      onOpenWorkspace();
                    }}
                    className="flex flex-col items-center justify-center p-2.5 rounded-2xl hover:bg-emerald-50/50 transition-colors cursor-pointer group text-center"
                  >
                    <div className="w-10 h-10 rounded-2xl bg-emerald-50 text-emerald-700 flex items-center justify-center mb-1 group-hover:scale-105 transition-transform">
                      <Sparkles className="w-5 h-5" />
                    </div>
                    <span className="text-[11px] font-medium text-neutral-800">AI Triage</span>
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* User Profile Avatar / Sign In Button */}
          {currentUser.subject === 'anonymous' ? (
            <button
              onClick={() => onOpenAuth('general')}
              className="px-4 py-2 rounded-full bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs transition-colors cursor-pointer shadow-xs"
            >
              Sign In
            </button>
          ) : (
            <div className="relative">
              <button
                onClick={() => {
                  setUserMenuOpen(!userMenuOpen);
                  setAppsMenuOpen(false);
                }}
                className="flex items-center gap-2 p-1 rounded-full hover:ring-2 hover:ring-emerald-300 transition-all cursor-pointer"
              >
                <div className="w-7 h-7 rounded-full bg-emerald-600 text-white text-xs font-semibold flex items-center justify-center shadow-xs">
                  {currentUser.subject.charAt(0).toUpperCase()}
                </div>
              </button>

              {userMenuOpen && (
                <div className="absolute right-0 mt-2 w-64 rounded-3xl bg-white shadow-2xl border border-neutral-200/90 py-3 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                  <div className="px-5 py-3 border-b border-neutral-100 text-center">
                    <div className="w-11 h-11 rounded-full bg-emerald-600 text-white text-base font-bold flex items-center justify-center mx-auto mb-2 shadow-xs">
                      {currentUser.subject.charAt(0).toUpperCase()}
                    </div>
                    <div className="font-semibold text-neutral-900 truncate">{currentUser.subject}</div>
                    <div className="text-[11px] text-emerald-700 font-mono uppercase mt-0.5">
                      {currentUser.role.replace('_', ' ')}
                    </div>
                  </div>

                  <div className="py-2 px-2">
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        handleActionSubmit();
                      }}
                      className="w-full text-left px-4 py-2 rounded-xl hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2.5 cursor-pointer"
                    >
                      <Send className="w-4 h-4 text-emerald-600" />
                      <span>Submit Claim</span>
                    </button>
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        onOpenWorkspace();
                      }}
                      className="w-full text-left px-4 py-2 rounded-xl hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2.5 cursor-pointer"
                    >
                      <LayoutGrid className="w-4 h-4 text-neutral-400" />
                      <span>Workspace Desk</span>
                    </button>
                  </div>

                  <div className="border-t border-neutral-100 pt-2 px-2">
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        logout();
                      }}
                      className="w-full text-left px-4 py-2 rounded-xl text-red-600 hover:bg-red-50 font-medium cursor-pointer"
                    >
                      Sign Out
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </header>

      {/* Main Center Area: Authentic Electoral Integrity Portal */}
      <main className="flex-1 flex flex-col items-center justify-center px-4 max-w-3xl mx-auto w-full pt-8 pb-16 space-y-6">
        {/* Platform Identity: Emerald Shield Emblem & Authoritative Typography */}
        <div className="text-center select-none space-y-2 mb-1">
          <div className="inline-flex items-center justify-center w-14 h-14 sm:w-16 sm:h-16 rounded-3xl bg-gradient-to-tr from-emerald-600 via-teal-500 to-cyan-500 text-white shadow-xl shadow-emerald-500/15 mb-2">
            <ShieldCheck className="w-8 h-8 sm:w-9 sm:h-9" />
          </div>
          <div className="text-4xl sm:text-6xl font-extrabold tracking-tight text-neutral-950">
            <span>Electoral</span>
            <span className="text-emerald-600">Verify</span>
          </div>
          <p className="text-xs sm:text-sm text-neutral-500 font-medium max-w-md mx-auto">
            Decentralized fact-checking, AI claim extraction, and cryptographic proofs for Nigerian elections.
          </p>
        </div>

        {/* Stadium Pill Search Bar with Continuous Rotating Emerald/Teal/Cyan Gradient Border */}
        <form onSubmit={handleSearchSubmit} className="w-full max-w-2xl">
          <div className="continuous-gradient-border rounded-full flex items-center px-4 sm:px-5 py-2.5 shadow-xs hover:shadow-md transition-shadow bg-white">
            {/* Quick Action Plus Button */}
            <button
              type="button"
              onClick={handleActionSubmit}
              className="p-1.5 rounded-full hover:bg-emerald-50 text-neutral-400 hover:text-emerald-700 transition-colors cursor-pointer mr-2 flex-shrink-0"
              title="Submit claim or upload evidence"
            >
              <Plus className="w-5 h-5" />
            </button>

            <input
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                if (e.target.value.trim().length > 0) setHasSearched(true);
              }}
              placeholder={
                aiMode
                  ? 'Ask AI Verify about any election rumor, candidate statement, or BVAS report...'
                  : 'Search verified claims, election rumors, BVAS updates...'
              }
              className="w-full bg-transparent text-sm sm:text-base text-neutral-900 placeholder-neutral-400 focus:outline-none"
            />

            {searchQuery && (
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setHasSearched(false);
                }}
                className="p-1 rounded-full text-neutral-400 hover:text-neutral-700 transition-colors cursor-pointer mr-2 flex-shrink-0"
                aria-label="Clear search query"
              >
                <X className="w-4 h-4" />
              </button>
            )}

            {/* Right-side icon cluster: Mic, Camera & AI Mode pill */}
            <div className="flex items-center gap-1.5 text-neutral-400 pl-1">
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('BVAS Accreditation');
                  setHasSearched(true);
                }}
                className="p-1.5 rounded-full hover:bg-neutral-100 hover:text-neutral-700 cursor-pointer transition-colors"
                title="Voice search simulation"
              >
                <Mic className="w-4 h-4" />
              </button>

              <button
                type="button"
                onClick={handleActionSubmit}
                className="p-1.5 rounded-full hover:bg-neutral-100 hover:text-neutral-700 cursor-pointer transition-colors"
                title="Submit evidence"
              >
                <Camera className="w-4 h-4" />
              </button>

              {/* AI Verification Mode Pill Button */}
              <button
                type="button"
                onClick={() => setAiMode(!aiMode)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-xs font-medium cursor-pointer transition-all ml-1 ${
                  aiMode
                    ? 'bg-emerald-50 border-emerald-300 text-emerald-800 shadow-2xs'
                    : 'bg-neutral-100 hover:bg-neutral-200/80 border-neutral-200/90 text-neutral-700'
                }`}
                title="Toggle AI Verification Mode"
              >
                <Sparkles className={`w-3.5 h-3.5 ${aiMode ? 'text-emerald-600' : 'text-neutral-500'}`} />
                <span>AI Mode</span>
              </button>
            </div>
          </div>
        </form>

        {/* System Capabilities Action Chips: Specific to Our Real Platform Features */}
        <div className="flex flex-wrap items-center justify-center gap-2 sm:gap-3 pt-1 text-xs">
          <button
            onClick={handleActionSubmit}
            className="px-4 py-2 rounded-full border border-neutral-200/90 bg-white hover:bg-emerald-50/60 hover:border-emerald-300 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs flex items-center gap-2 group"
          >
            <Send className="w-3.5 h-3.5 text-emerald-600 group-hover:scale-110 transition-transform" />
            <span>Submit Claim</span>
          </button>

          <button
            onClick={onOpenWorkspace}
            className="px-4 py-2 rounded-full border border-neutral-200/90 bg-white hover:bg-cyan-50/60 hover:border-cyan-300 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs flex items-center gap-2 group"
          >
            <ShieldCheck className="w-3.5 h-3.5 text-cyan-600 group-hover:scale-110 transition-transform" />
            <span>Blockchain Anchor</span>
          </button>

          <button
            onClick={() => {
              setSearchQuery('');
              setHasSearched(true);
            }}
            className="px-4 py-2 rounded-full border border-neutral-200/90 bg-white hover:bg-teal-50/60 hover:border-teal-300 text-neutral-800 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs flex items-center gap-2 group"
          >
            <Compass className="w-3.5 h-3.5 text-teal-600 group-hover:scale-110 transition-transform" />
            <span>Public Feed</span>
          </button>

          <button
            onClick={handleLucky}
            className="px-4 py-2 rounded-full border border-neutral-200/90 bg-white hover:bg-neutral-100 text-neutral-700 font-medium transition-all cursor-pointer shadow-2xs hover:shadow-xs"
          >
            Random Fact-Check
          </button>
        </div>

        {/* Multilingual Support Line: Native Nigerian Translation Pipeline */}
        <div className="text-xs sm:text-[13px] text-neutral-600 pt-2 select-none flex items-center justify-center gap-1.5 flex-wrap">
          <span className="flex items-center gap-1 text-neutral-500">
            <Globe className="w-3.5 h-3.5 text-emerald-600" />
            <span>Verified in Nigerian languages:</span>
          </span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Hausa');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:text-emerald-900 font-medium hover:underline cursor-pointer px-1"
          >
            Hausa
          </button>
          <span className="text-neutral-300">·</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Igbo');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:text-emerald-900 font-medium hover:underline cursor-pointer px-1"
          >
            Igbo
          </button>
          <span className="text-neutral-300">·</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Èdè Yorùbá');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:text-emerald-900 font-medium hover:underline cursor-pointer px-1"
          >
            Èdè Yorùbá
          </button>
          <span className="text-neutral-300">·</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Nigerian Pidgin');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:text-emerald-900 font-medium hover:underline cursor-pointer px-1"
          >
            Nigerian Pidgin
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
                Searching verified registry...
              </div>
            ) : filteredReports.length === 0 ? (
              <div className="text-center py-8 bg-white/95 rounded-2xl border border-neutral-200 p-6 space-y-2">
                <FileCheck2 className="w-6 h-6 text-neutral-400 mx-auto" />
                <div className="text-xs font-semibold text-neutral-800">No verified reports found</div>
                <button
                  onClick={handleActionSubmit}
                  className="mt-2 inline-flex items-center gap-1.5 px-3.5 py-1.5 bg-emerald-600 text-white rounded-xl text-xs font-semibold hover:bg-emerald-700 transition-colors cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" />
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

      {/* Two-Tier Minimalist Footer with Arbitrum Sepolia Network Anchor Details */}
      <footer className="w-full border-t border-neutral-200/80 bg-white/70 backdrop-blur-md text-xs text-neutral-500 mt-auto select-none">
        <div className="max-w-7xl mx-auto px-6 sm:px-8 py-3 border-b border-neutral-200/50 text-[12px] text-neutral-600 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span className="font-semibold text-neutral-800">Nigeria 2026 Elections</span>
            <span className="text-neutral-400 hidden sm:inline">· Independent Fact-Checking Infrastructure</span>
          </div>
          <div className="text-[11px] font-mono text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
            Arbitrum Sepolia: 421614
          </div>
        </div>

        <div className="max-w-7xl mx-auto px-6 sm:px-8 py-3.5 flex flex-col sm:flex-row items-center justify-between gap-3 text-[12px]">
          <div className="flex items-center gap-5 sm:gap-6 flex-wrap justify-center sm:justify-start">
            <button onClick={onOpenWorkspace} className="hover:text-emerald-700 cursor-pointer transition-colors">
              About
            </button>
            <button onClick={onOpenWorkspace} className="hover:text-emerald-700 cursor-pointer transition-colors">
              Transparency
            </button>
            <button onClick={onOpenWorkspace} className="hover:text-emerald-700 cursor-pointer transition-colors">
              Methodology
            </button>
            <button onClick={onOpenWorkspace} className="hover:text-emerald-700 cursor-pointer transition-colors">
              How Verification Works
            </button>
          </div>

          <div className="text-neutral-400 hidden lg:block text-center text-[11px]">
            RFC 8785 Canonical Merkle Trees · Zero-Mock Cryptographic Anchors
          </div>

          <div className="flex items-center gap-5 sm:gap-6">
            <span className="hover:text-neutral-900 cursor-pointer transition-colors">Privacy</span>
            <span className="hover:text-neutral-900 cursor-pointer transition-colors">Terms</span>
            <span className="hover:text-neutral-900 cursor-pointer transition-colors">Settings</span>
          </div>
        </div>
      </footer>
    </div>
  );
};
