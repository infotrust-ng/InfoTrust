import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { useAccessibility } from '../../context/AccessibilityContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import { InfoTrustLogo } from '../common/InfoTrustLogo';
import {
  Search,
  Mic,
  X,
  Plus,
  Compass,
  FileCheck2,
  LayoutGrid,
  Send,
  ShieldCheck,
  ExternalLink,
  Globe,
  Volume2,
  VolumeX,
  Eye,
} from 'lucide-react';

interface PublicPortalViewProps {
  onSelectReport: (reportId: string) => void;
  onOpenWorkspace: () => void;
  onOpenAuth: (intent?: 'submit' | 'general') => void;
  onSubmitClaim: () => void;
  onOpenA11y?: () => void;
}

export const PublicPortalView: React.FC<PublicPortalViewProps> = ({
  onSelectReport,
  onOpenWorkspace,
  onOpenAuth,
  onSubmitClaim,
  onOpenA11y,
}) => {
  const { fetchFeed, currentUser, logout } = useApi();
  const {
    isSpeaking,
    currentlySpeakingText,
    speak,
    stopSpeaking,
    isListening,
    startListening,
    stopListening,
    plainLanguage,
  } = useAccessibility();

  const [searchQuery, setSearchQuery] = useState('');
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);

  const loadFeed = async () => {
    setLoading(true);
    try {
      const res = await fetchFeed();
      setReports(res.items);
    } catch {
      // Offline / initial fallback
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

  const handleMicClick = () => {
    if (isListening) {
      stopListening();
      setVoiceNotice(null);
    } else {
      setVoiceNotice('Listening in English / Pidgin... Speak now.');
      startListening(
        (transcript) => {
          setSearchQuery(transcript);
          setHasSearched(true);
          setVoiceNotice(`"${transcript}"`);
          setTimeout(() => setVoiceNotice(null), 3000);
        },
        (error) => {
          setVoiceNotice(String(error));
          setTimeout(() => setVoiceNotice(null), 3500);
        }
      );
    }
  };

  const filteredReports = reports.filter((r) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      r.claim.toLowerCase().includes(q) ||
      r.summary.toLowerCase().includes(q) ||
      r.label.toLowerCase().includes(q)
    );
  });

  return (
    <div className="min-h-screen flex flex-col justify-between pb-24 md:pb-0">
      {/* WCAG Skip-to-content Link */}
      <a href="#search-input" className="skip-to-content">
        Skip to search
      </a>

      {/* Screen Reader ARIA Live Region */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {isListening
          ? 'Listening for speech input.'
          : loading
          ? 'Searching verified reports...'
          : hasSearched
          ? `${filteredReports.length} reports found.`
          : ''}
      </div>

      {/* Top Header: Clean & Native App Bar */}
      <header
        role="banner"
        className="w-full flex items-center justify-between py-3.5 px-4 sm:px-8 border-b border-neutral-200/80 bg-white/95 backdrop-blur-md select-none sticky top-0 z-30"
      >
        {/* Left: InfoTrust Brand Monogram & Name */}
        <div
          onClick={() => {
            setSearchQuery('');
            setHasSearched(false);
          }}
          className="flex items-center gap-2 cursor-pointer group"
          role="link"
          tabIndex={0}
          aria-label="infoTrust Home"
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              setSearchQuery('');
              setHasSearched(false);
            }
          }}
        >
          <InfoTrustLogo size="sm" showWordmark={true} />
          <span className="hidden sm:inline-block text-[10px] font-semibold text-neutral-500 bg-neutral-100 border border-neutral-200 px-2 py-0.5 rounded-full uppercase tracking-wider ml-1">
            2026
          </span>
        </div>

        {/* Right: Clean Action Controls */}
        <div className="flex items-center gap-2.5 sm:gap-4 text-xs text-neutral-700">
          <button
            onClick={() => {
              setSearchQuery('');
              setHasSearched(true);
            }}
            className="hover:text-emerald-700 font-medium transition-colors cursor-pointer hidden md:block"
          >
            Verified Feed
          </button>

          <button
            onClick={onOpenWorkspace}
            className="hover:text-emerald-700 font-medium transition-colors cursor-pointer hidden sm:block"
          >
            Workspace
          </button>

          {/* Accessibility Settings Launcher */}
          {onOpenA11y && (
            <button
              onClick={onOpenA11y}
              className="p-2 rounded-full hover:bg-neutral-100 text-neutral-600 hover:text-neutral-900 transition-colors cursor-pointer"
              title="Accessibility & Preferences"
              aria-label="Accessibility preferences"
            >
              <Eye className="w-4 h-4" />
            </button>
          )}

          {/* User Sign In / Profile */}
          {currentUser.subject === 'anonymous' ? (
            <button
              onClick={() => onOpenAuth('general')}
              className="px-3.5 py-1.5 rounded-full bg-neutral-900 hover:bg-neutral-800 text-white font-semibold text-xs transition-colors cursor-pointer"
            >
              Sign In
            </button>
          ) : (
            <div className="relative">
              <button
                onClick={() => setUserMenuOpen(!userMenuOpen)}
                className="flex items-center gap-2 p-1 rounded-full hover:ring-2 hover:ring-emerald-300 transition-all cursor-pointer"
                aria-label={`User menu for ${currentUser.subject}`}
                aria-expanded={userMenuOpen}
              >
                <div className="w-7 h-7 rounded-full bg-emerald-700 text-white text-xs font-bold flex items-center justify-center">
                  {currentUser.subject.charAt(0).toUpperCase()}
                </div>
              </button>

              {userMenuOpen && (
                <div className="absolute right-0 mt-2 w-56 rounded-2xl bg-white shadow-xl border border-neutral-200 py-2.5 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                  <div className="px-4 py-2 border-b border-neutral-100">
                    <div className="font-semibold text-neutral-900 truncate">{currentUser.subject}</div>
                    <div className="text-[11px] text-emerald-700 font-mono uppercase mt-0.5">
                      {currentUser.role.replace('_', ' ')}
                    </div>
                  </div>

                  <div className="py-1">
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        handleActionSubmit();
                      }}
                      className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                    >
                      <Plus className="w-4 h-4 text-emerald-700" />
                      <span>Submit Claim</span>
                    </button>
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        onOpenWorkspace();
                      }}
                      className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                    >
                      <LayoutGrid className="w-4 h-4 text-neutral-400" />
                      <span>Workspace</span>
                    </button>
                  </div>

                  <div className="border-t border-neutral-100 pt-1">
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        logout();
                      }}
                      className="w-full text-left px-4 py-2 text-rose-600 hover:bg-rose-50 font-medium cursor-pointer"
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

      {/* Main Content Canvas: Minimal & Focused */}
      <main id="main-content" role="main" className="flex-1 flex flex-col items-center justify-center px-4 max-w-2xl mx-auto w-full pt-8 pb-12 space-y-6">
        {/* Brand Focus: Authentic infoTrust Seal & Bold Typographic Identity */}
        <div className="text-center select-none space-y-2 mb-2">
          <div className="inline-flex items-center justify-center mb-1">
            <InfoTrustLogo size="xl" showWordmark={false} />
          </div>
          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-neutral-950">
            info<span className="text-emerald-700">Trust</span>
          </h1>
          <p className="text-xs sm:text-sm text-neutral-500 font-medium">
            Verified Nigerian election intelligence
          </p>
        </div>

        {/* Premium Native App Stadium Search Bar */}
        <form onSubmit={handleSearchSubmit} role="search" className="w-full">
          <div className="rounded-full flex items-center px-4 sm:px-5 py-3 border border-neutral-300 hover:border-neutral-400 focus-within:border-emerald-700 focus-within:ring-4 focus-within:ring-emerald-700/10 shadow-xs hover:shadow-sm transition-all bg-white">
            <Search className="w-5 h-5 text-neutral-400 mr-3 flex-shrink-0" aria-hidden="true" />

            <label htmlFor="search-input" className="sr-only">
              Search verified election statements, polling centers, or candidate claims
            </label>
            <input
              id="search-input"
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                if (e.target.value.trim().length > 0) setHasSearched(true);
              }}
              placeholder="Search verified statements, candidates, BVAS..."
              className="w-full bg-transparent text-sm sm:text-base text-neutral-900 placeholder-neutral-400 focus:outline-none"
            />

            {searchQuery && (
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setHasSearched(false);
                }}
                className="p-1 rounded-full text-neutral-400 hover:text-neutral-700 transition-colors cursor-pointer mr-1.5 flex-shrink-0"
                aria-label="Clear search"
              >
                <X className="w-4 h-4" />
              </button>
            )}

            {/* Speech Microphone Trigger */}
            <button
              type="button"
              onClick={handleMicClick}
              className={`p-1.5 rounded-full cursor-pointer transition-colors ${
                isListening
                  ? 'bg-rose-100 text-rose-600 animate-pulse ring-2 ring-rose-400'
                  : 'hover:bg-neutral-100 text-neutral-400 hover:text-neutral-700'
              }`}
              title={isListening ? 'Listening (Speak now)' : 'Voice search'}
              aria-label={isListening ? 'Stop listening' : 'Start voice search'}
            >
              <Mic className="w-4 h-4" />
            </button>
          </div>
        </form>

        {/* Voice Feedback Banner */}
        {voiceNotice && (
          <div
            className="w-full text-xs bg-emerald-50 text-emerald-900 border border-emerald-200 rounded-xl px-3.5 py-2 flex items-center justify-between"
            role="status"
          >
            <div className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-emerald-600 animate-ping" />
              <span>{voiceNotice}</span>
            </div>
            <button
              onClick={() => setVoiceNotice(null)}
              className="text-emerald-700 p-0.5"
              aria-label="Dismiss notice"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Minimal Action Chips: Only Essential Shortcuts */}
        <nav aria-label="Quick actions" className="flex items-center justify-center gap-2 pt-1 text-xs">
          <button
            onClick={handleActionSubmit}
            className="px-3.5 py-1.5 rounded-full border border-neutral-200 bg-white hover:bg-neutral-50 text-neutral-800 font-medium transition-colors cursor-pointer shadow-2xs flex items-center gap-1.5"
          >
            <Plus className="w-3.5 h-3.5 text-emerald-700" />
            <span>Submit Claim</span>
          </button>

          <button
            onClick={() => {
              setSearchQuery('');
              setHasSearched(true);
            }}
            className="px-3.5 py-1.5 rounded-full border border-neutral-200 bg-white hover:bg-neutral-50 text-neutral-800 font-medium transition-colors cursor-pointer shadow-2xs flex items-center gap-1.5"
          >
            <FileCheck2 className="w-3.5 h-3.5 text-neutral-600" />
            <span>Public Feed</span>
          </button>

          <button
            onClick={onOpenWorkspace}
            className="px-3.5 py-1.5 rounded-full border border-neutral-200 bg-white hover:bg-neutral-50 text-neutral-800 font-medium transition-colors cursor-pointer shadow-2xs flex items-center gap-1.5"
          >
            <ShieldCheck className="w-3.5 h-3.5 text-neutral-600" />
            <span>Audit Proofs</span>
          </button>
        </nav>

        {/* Clean Multilingual Language Switcher */}
        <div className="text-xs text-neutral-500 pt-1 select-none flex items-center justify-center gap-1.5">
          <span className="text-neutral-400">Languages:</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Hausa');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:underline font-medium cursor-pointer"
          >
            Hausa
          </button>
          <span className="text-neutral-300" aria-hidden="true">·</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Igbo');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:underline font-medium cursor-pointer"
          >
            Igbo
          </button>
          <span className="text-neutral-300" aria-hidden="true">·</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Èdè Yorùbá');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:underline font-medium cursor-pointer"
          >
            Yorùbá
          </button>
          <span className="text-neutral-300" aria-hidden="true">·</span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('Nigerian Pidgin');
              setHasSearched(true);
            }}
            className="text-emerald-700 hover:underline font-medium cursor-pointer"
          >
            Pidgin
          </button>
        </div>

        {/* Dynamic Search Results */}
        {(hasSearched || searchQuery.trim().length > 0) && (
          <section aria-label="Verified Search Results" className="w-full pt-4 space-y-3">
            <div className="flex items-center justify-between text-xs text-neutral-400 px-1">
              <span>{filteredReports.length} verified records</span>
              <button
                onClick={() => {
                  setHasSearched(false);
                  setSearchQuery('');
                  stopSpeaking();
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
              <div className="text-center py-8 bg-white rounded-2xl border border-neutral-200 p-6 space-y-2">
                <FileCheck2 className="w-6 h-6 text-neutral-400 mx-auto" />
                <div className="text-xs font-semibold text-neutral-800">No verified reports found</div>
                <button
                  onClick={handleActionSubmit}
                  className="mt-2 inline-flex items-center gap-1.5 px-3.5 py-1.5 bg-neutral-900 text-white rounded-xl text-xs font-semibold hover:bg-neutral-800 transition-colors cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>Submit Claim</span>
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                {filteredReports.map((report) => {
                  const speakingThis = isSpeaking && currentlySpeakingText === report.summary;

                  return (
                    <article
                      key={report.report_id}
                      className="bg-white rounded-2xl border border-neutral-200/90 hover:border-neutral-300 p-4 transition-all shadow-2xs hover:shadow-xs space-y-2 group"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <LabelBadge label={report.label} size="sm" />
                        <div className="flex items-center gap-2">
                          {/* Audio Speech Read-Aloud Button */}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              if (speakingThis) {
                                stopSpeaking();
                              } else {
                                speak(
                                  `Claim: ${report.claim}. Verdict: ${report.label}. Summary: ${report.summary}`,
                                  'en-NG'
                                );
                              }
                            }}
                            className={`px-2 py-0.5 rounded-lg border text-xs flex items-center gap-1 cursor-pointer transition-colors ${
                              speakingThis
                                ? 'bg-rose-50 text-rose-700 border-rose-300'
                                : 'bg-neutral-50 hover:bg-neutral-100 text-neutral-600 border-neutral-200'
                            }`}
                            title="Listen"
                            aria-label={`Listen to verdict about ${report.claim}`}
                          >
                            {speakingThis ? (
                              <VolumeX className="w-3 h-3 text-rose-600" />
                            ) : (
                              <Volume2 className="w-3 h-3 text-neutral-600" />
                            )}
                            <span className="text-[10px] font-medium hidden sm:inline">
                              {speakingThis ? 'Stop' : 'Listen'}
                            </span>
                          </button>

                          <span className="text-[10px] font-mono text-neutral-400">
                            v{report.version}
                          </span>
                        </div>
                      </div>

                      <h2
                        onClick={() => onSelectReport(report.report_id)}
                        className="font-semibold text-sm text-neutral-950 group-hover:text-emerald-800 transition-colors leading-snug cursor-pointer"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') onSelectReport(report.report_id);
                        }}
                      >
                        "{report.claim}"
                      </h2>

                      {/* Summary with Plain-Language Mode */}
                      <div className="text-xs text-neutral-600 leading-relaxed">
                        {plainLanguage ? (
                          <div className="bg-neutral-50 p-2.5 rounded-xl border border-neutral-200 text-neutral-900 space-y-1">
                            <span className="font-bold text-[10px] text-neutral-500 uppercase tracking-wider block">
                              Plain Summary
                            </span>
                            <p>{report.summary}</p>
                          </div>
                        ) : (
                          <p className="line-clamp-2">{report.summary}</p>
                        )}
                      </div>

                      <div className="pt-1 flex items-center justify-between text-[11px] text-neutral-400">
                        <button
                          type="button"
                          onClick={() => onSelectReport(report.report_id)}
                          className="text-emerald-700 hover:underline font-medium flex items-center gap-1 cursor-pointer"
                        >
                          <span>Audit Trail</span>
                          <ExternalLink className="w-3 h-3" />
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </main>

      {/* Minimalist Bottom Bar */}
      <footer role="contentinfo" className="w-full border-t border-neutral-200/80 bg-white text-xs text-neutral-500 select-none">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 py-3 flex flex-col sm:flex-row items-center justify-between gap-2 text-[11px]">
          <div className="flex items-center gap-2 text-neutral-600">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-600" aria-hidden="true" />
            <span className="font-semibold text-neutral-800">infoTrust</span>
            <span>· Nigeria 2026</span>
          </div>

          <div className="font-mono text-neutral-400">
            Arbitrum Sepolia: 421614
          </div>

          <div className="flex items-center gap-4">
            {onOpenA11y && (
              <button
                onClick={onOpenA11y}
                className="text-neutral-600 hover:text-neutral-900 font-medium cursor-pointer"
              >
                Accessibility
              </button>
            )}
            <button onClick={onOpenWorkspace} className="hover:text-neutral-900 cursor-pointer">
              Transparency
            </button>
            <button onClick={onOpenWorkspace} className="hover:text-neutral-900 cursor-pointer">
              Methodology
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
};
