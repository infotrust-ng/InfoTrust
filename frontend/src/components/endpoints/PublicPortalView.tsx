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
  MapPin,
  FileText,
  Radio,
  ChevronDown,
  CheckCircle2,
  Shield,
  Layers,
} from 'lucide-react';

interface PublicPortalViewProps {
  onSelectReport: (reportId: string) => void;
  onOpenWorkspace: () => void;
  onOpenAuth: (intent?: 'submit' | 'general') => void;
  onSubmitClaim: () => void;
  onOpenA11y?: () => void;
}

type SearchCategory = 'claim' | 'audio' | 'bvas';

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
  const [selectedState, setSelectedState] = useState('All Nigeria');
  const [searchCategory, setSearchCategory] = useState<SearchCategory>('claim');
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);

  const nigerianStates = [
    'All Nigeria',
    'Lagos',
    'Abuja (FCT)',
    'Kano',
    'Rivers',
    'Kaduna',
    'Oyo',
    'Enugu',
    'Edo',
    'Anambra',
    'Plateau',
    'Borno',
  ];

  const loadFeed = async () => {
    setLoading(true);
    try {
      const res = await fetchFeed();
      setReports(res.items);
    } catch {
      // Offline / fallback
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
    // Smooth scroll down to results if on mobile/small screen
    const resultsEl = document.getElementById('search-results-section');
    if (resultsEl) {
      resultsEl.scrollIntoView({ behavior: 'smooth' });
    }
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
      setVoiceNotice('Listening in English / Pidgin... Speak your election claim.');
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
    const matchesState =
      selectedState === 'All Nigeria' ||
      r.claim.toLowerCase().includes(selectedState.toLowerCase()) ||
      r.summary.toLowerCase().includes(selectedState.toLowerCase()) ||
      (r.context && r.context.toLowerCase().includes(selectedState.toLowerCase()));

    if (!searchQuery.trim()) return matchesState;

    const q = searchQuery.toLowerCase();
    const matchesQuery =
      r.claim.toLowerCase().includes(q) ||
      r.summary.toLowerCase().includes(q) ||
      r.label.toLowerCase().includes(q);

    return matchesState && matchesQuery;
  });

  return (
    <div className="min-h-screen flex flex-col justify-between pb-24 md:pb-0 bg-[#fafafa]">
      {/* WCAG Skip-to-content Link */}
      <a href="#search-input" className="skip-to-content">
        Skip to election verification search
      </a>

      {/* Screen Reader ARIA Live Region */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {isListening
          ? 'Microphone active. Speak your claim.'
          : loading
          ? 'Searching verified reports...'
          : hasSearched
          ? `${filteredReports.length} reports found.`
          : ''}
      </div>

      {/* =========================================================================
          HERO BANNER: Full-Bleed Realistic Photograph + Authentic Green Overlay
          ========================================================================= */}
      <div className="relative w-full min-h-[580px] sm:min-h-[640px] lg:min-h-[700px] flex flex-col justify-between text-white overflow-hidden shadow-lg">
        {/* Realistic Background Image */}
        <div className="absolute inset-0 z-0">
          <img
            src="/hero_bg.jpg"
            alt="Diverse Nigerian citizens voting peacefully at an official election polling station"
            className="w-full h-full object-cover object-center filter brightness-95"
          />
          {/* Authentic Emerald / Forest Green Tint Overlay (Matching User Reference) */}
          <div className="absolute inset-0 bg-gradient-to-r from-emerald-950/92 via-emerald-900/80 to-emerald-950/88 mix-blend-multiply" />
          <div className="absolute inset-0 bg-emerald-900/40" />
        </div>

        {/* ----------------- Top Navigation Bar (Overlaid on Hero) ----------------- */}
        <header
          role="banner"
          className="relative z-20 w-full flex items-center justify-between py-4 px-4 sm:px-8 lg:px-12 border-b border-white/15 select-none"
        >
          {/* Left: Brand Monogram & Wordmark */}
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
            <InfoTrustLogo size="sm" showWordmark={true} inverted={true} />
            <span className="hidden sm:inline-block text-[10px] font-semibold text-emerald-100 bg-white/15 border border-white/20 px-2 py-0.5 rounded-full uppercase tracking-wider ml-1">
              Nigeria 2026
            </span>
          </div>

          {/* Center Navigation Links (Matching Reference Style) */}
          <nav aria-label="Primary Navigation" className="hidden lg:flex items-center gap-7 text-xs font-semibold tracking-wide uppercase">
            <button
              onClick={() => {
                setSearchQuery('');
                setHasSearched(true);
              }}
              className="text-white hover:text-emerald-200 transition-colors cursor-pointer border-b-2 border-emerald-400 pb-0.5"
            >
              Verified Feed
            </button>
            <button
              onClick={onOpenWorkspace}
              className="text-white/80 hover:text-white transition-colors cursor-pointer"
            >
              How It Works
            </button>
            <button
              onClick={onOpenWorkspace}
              className="text-white/80 hover:text-white transition-colors cursor-pointer"
            >
              Audit Proofs
            </button>
            <button
              onClick={onOpenWorkspace}
              className="text-white/80 hover:text-white transition-colors cursor-pointer"
            >
              Transparency
            </button>
            <button
              onClick={onOpenWorkspace}
              className="text-white/80 hover:text-white transition-colors cursor-pointer"
            >
              Observers
            </button>
          </nav>

          {/* Right Action Buttons */}
          <div className="flex items-center gap-3 text-xs">
            {/* Accessibility Launcher */}
            {onOpenA11y && (
              <button
                onClick={onOpenA11y}
                className="p-2 rounded-full hover:bg-white/15 text-white/90 hover:text-white transition-colors cursor-pointer"
                title="Accessibility Preferences"
                aria-label="Accessibility preferences"
              >
                <Eye className="w-4 h-4" />
              </button>
            )}

            {/* Submit Claim Button */}
            <button
              onClick={handleActionSubmit}
              className="hidden sm:inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border border-white/40 hover:bg-white/10 text-white font-semibold transition-all cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Submit Claim</span>
            </button>

            {/* Login / User Profile Pill Button (Matching Reference) */}
            {currentUser.subject === 'anonymous' ? (
              <button
                onClick={() => onOpenAuth('general')}
                className="px-5 py-2 rounded-lg bg-white hover:bg-neutral-100 text-emerald-950 font-bold text-xs uppercase tracking-wider transition-all shadow-md cursor-pointer"
              >
                Sign In
              </button>
            ) : (
              <div className="relative">
                <button
                  onClick={() => setUserMenuOpen(!userMenuOpen)}
                  className="flex items-center gap-2 p-1 rounded-full bg-white/20 hover:bg-white/30 transition-all cursor-pointer"
                  aria-label={`User menu for ${currentUser.subject}`}
                  aria-expanded={userMenuOpen}
                >
                  <div className="w-7 h-7 rounded-full bg-white text-emerald-900 text-xs font-bold flex items-center justify-center shadow-xs">
                    {currentUser.subject.charAt(0).toUpperCase()}
                  </div>
                </button>

                {userMenuOpen && (
                  <div className="absolute right-0 mt-2 w-56 rounded-2xl bg-white text-neutral-900 shadow-2xl border border-neutral-200 py-2.5 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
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
                        <span>Workspace Desk</span>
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

        {/* ----------------- Hero Typography (Matching Reference Layout) ----------------- */}
        <div className="relative z-10 max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full pt-10 sm:pt-14 pb-8 space-y-4">
          <div className="max-w-3xl space-y-3 select-none">
            <p className="text-sm sm:text-base text-emerald-200/90 font-medium tracking-wide">
              Verified election facts across every Nigerian ward & voting unit
            </p>
            <h1 className="text-3xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight text-white leading-tight uppercase font-serif">
              FIND VERIFIED <br />
              <span className="text-white drop-shadow-md">ELECTION TRUTH</span>
            </h1>
          </div>
        </div>

        {/* ----------------- Signature Segmented Search Card Dock (Matching Reference Image) ----------------- */}
        <div className="relative z-20 max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full pb-8 sm:pb-12">
          <div className="bg-white rounded-2xl md:rounded-3xl shadow-2xl border border-white/20 text-neutral-900 overflow-hidden">
            <form onSubmit={handleSearchSubmit} role="search">
              <div className="flex flex-col lg:flex-row items-stretch divide-y lg:divide-y-0 lg:divide-x divide-neutral-200">
                {/* 1. Category / Mode Selector Tabs (Matching Sea / Land / Air from Reference) */}
                <div className="flex items-center justify-around lg:justify-start px-3 py-2 bg-neutral-50/80 lg:w-72 flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => setSearchCategory('claim')}
                    className={`flex-1 flex flex-col items-center justify-center py-2 px-3 rounded-xl transition-all cursor-pointer ${
                      searchCategory === 'claim'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <FileText className="w-5 h-5 mb-1" />
                    <span className="text-[10px] uppercase tracking-wider">TEXT CLAIM</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setSearchCategory('audio')}
                    className={`flex-1 flex flex-col items-center justify-center py-2 px-3 rounded-xl transition-all cursor-pointer ${
                      searchCategory === 'audio'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <Radio className="w-5 h-5 mb-1" />
                    <span className="text-[10px] uppercase tracking-wider">AUDIO NOTE</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setSearchCategory('bvas')}
                    className={`flex-1 flex flex-col items-center justify-center py-2 px-3 rounded-xl transition-all cursor-pointer ${
                      searchCategory === 'bvas'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <ShieldCheck className="w-5 h-5 mb-1" />
                    <span className="text-[10px] uppercase tracking-wider">BVAS POLLING</span>
                  </button>
                </div>

                {/* 2. Middle Segment 1: Claim or Candidate Input */}
                <div className="flex-1 px-5 py-3 flex flex-col justify-center">
                  <label htmlFor="search-input" className="text-[10px] uppercase font-bold text-neutral-400 tracking-wider mb-1 block">
                    Election Rumor or Statement
                  </label>
                  <div className="flex items-center gap-2">
                    <input
                      id="search-input"
                      type="text"
                      value={searchQuery}
                      onChange={(e) => {
                        setSearchQuery(e.target.value);
                        if (e.target.value.trim().length > 0) setHasSearched(true);
                      }}
                      placeholder="e.g. Voting postponed in Ward 3, BVAS malfunction..."
                      className="w-full text-xs sm:text-sm font-semibold text-neutral-900 placeholder-neutral-400 focus:outline-none"
                    />

                    {searchQuery && (
                      <button
                        type="button"
                        onClick={() => {
                          setSearchQuery('');
                          setHasSearched(false);
                        }}
                        className="p-1 rounded-full text-neutral-400 hover:text-neutral-700 transition-colors cursor-pointer"
                        aria-label="Clear query"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={handleMicClick}
                      className={`p-1.5 rounded-full cursor-pointer transition-colors ${
                        isListening
                          ? 'bg-rose-100 text-rose-600 animate-pulse'
                          : 'hover:bg-neutral-100 text-neutral-400 hover:text-neutral-700'
                      }`}
                      title="Voice Input"
                      aria-label="Voice search input"
                    >
                      <Mic className="w-4 h-4" />
                    </button>
                  </div>
                </div>

                {/* 3. Middle Segment 2: Nigerian State Dropdown */}
                <div className="px-5 py-3 lg:w-64 flex flex-col justify-center bg-white">
                  <label htmlFor="state-select" className="text-[10px] uppercase font-bold text-neutral-400 tracking-wider mb-1 block">
                    State or Ward Region
                  </label>
                  <div className="flex items-center gap-2">
                    <MapPin className="w-4 h-4 text-emerald-700 flex-shrink-0" />
                    <select
                      id="state-select"
                      value={selectedState}
                      onChange={(e) => {
                        setSelectedState(e.target.value);
                        setHasSearched(true);
                      }}
                      className="w-full text-xs sm:text-sm font-semibold text-neutral-900 bg-transparent focus:outline-none cursor-pointer"
                    >
                      {nigerianStates.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* 4. Action CTA Button (Matching Orange/Coral Accent from Reference) */}
                <div className="flex items-stretch">
                  <button
                    type="submit"
                    className="w-full lg:w-44 py-4 px-6 bg-orange-600 hover:bg-orange-700 text-white font-extrabold text-xs sm:text-sm uppercase tracking-wider transition-colors cursor-pointer flex items-center justify-center gap-2"
                  >
                    <span>CHECK CLAIM</span>
                    <Search className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </form>
          </div>

          {/* Voice Feedback Banner */}
          {voiceNotice && (
            <div
              className="mt-3 text-xs bg-emerald-50 text-emerald-900 border border-emerald-200 rounded-xl px-4 py-2 flex items-center justify-between"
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
        </div>
      </div>

      {/* =========================================================================
          CONTENT SECTION: Language Filter Pills & Trust Badges
          ========================================================================= */}
      <section className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-6">
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 py-3 border-b border-neutral-200/80 text-xs">
          {/* Nigerian Language Switcher Pills */}
          <div className="flex items-center gap-2 flex-wrap select-none">
            <span className="text-neutral-500 font-medium flex items-center gap-1.5">
              <Globe className="w-3.5 h-3.5 text-emerald-700" />
              <span>Available in:</span>
            </span>
            {['Hausa', 'Igbo', 'Èdè Yorùbá', 'Nigerian Pidgin'].map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => {
                  setSearchQuery(lang);
                  setHasSearched(true);
                }}
                className="px-2.5 py-1 rounded-full bg-white border border-neutral-200 hover:border-emerald-600 text-neutral-800 font-medium hover:text-emerald-700 transition-colors cursor-pointer"
              >
                {lang}
              </button>
            ))}
          </div>

          {/* Institutional Trust Badges */}
          <div className="flex items-center gap-4 text-[11px] text-neutral-500 font-mono">
            <span className="flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>RFC 8785 Proofs</span>
            </span>
            <span>&bull;</span>
            <span>Arbitrum Sepolia: 421614</span>
          </div>
        </div>
      </section>

      {/* =========================================================================
          SEARCH RESULTS SECTION: Verified Cards with Listen & Plain Summary
          ========================================================================= */}
      <main
        id="search-results-section"
        role="main"
        className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-6 space-y-4 flex-1"
      >
        <div className="flex items-center justify-between text-xs text-neutral-500">
          <span className="font-semibold text-neutral-800">
            {hasSearched
              ? `Verification Results (${filteredReports.length})`
              : `Recent Verified Reports (${filteredReports.length})`}
          </span>
          {hasSearched && (
            <button
              onClick={() => {
                setHasSearched(false);
                setSearchQuery('');
                setSelectedState('All Nigeria');
                stopSpeaking();
              }}
              className="text-emerald-700 hover:underline cursor-pointer"
            >
              Reset Filters
            </button>
          )}
        </div>

        {loading ? (
          <div className="text-center py-12 text-xs text-neutral-400">
            Searching verified registry...
          </div>
        ) : filteredReports.length === 0 ? (
          <div className="text-center py-12 bg-white rounded-2xl border border-neutral-200 p-8 space-y-3">
            <FileCheck2 className="w-8 h-8 text-neutral-400 mx-auto" />
            <div className="text-sm font-bold text-neutral-900">No verified reports found</div>
            <p className="text-xs text-neutral-500 max-w-sm mx-auto">
              No matching claims for your query. Submit this rumor to the pipeline for verification.
            </p>
            <button
              onClick={handleActionSubmit}
              className="mt-2 inline-flex items-center gap-1.5 px-4 py-2 bg-emerald-700 text-white rounded-xl text-xs font-semibold hover:bg-emerald-800 transition-colors cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              <span>Submit for Verification</span>
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredReports.map((report) => {
              const speakingThis = isSpeaking && currentlySpeakingText === report.summary;

              return (
                <article
                  key={report.report_id}
                  className="bg-white rounded-2xl border border-neutral-200/90 hover:border-emerald-600/60 p-5 transition-all shadow-xs hover:shadow-md space-y-3 flex flex-col justify-between group"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <LabelBadge label={report.label} size="sm" />
                      <div className="flex items-center gap-1.5">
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
                          className={`px-2 py-1 rounded-lg border text-xs flex items-center gap-1 cursor-pointer transition-colors ${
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
                      className="font-bold text-sm text-neutral-950 group-hover:text-emerald-800 transition-colors leading-snug cursor-pointer"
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
                        <p className="line-clamp-3">{report.summary}</p>
                      )}
                    </div>
                  </div>

                  <div className="pt-3 border-t border-neutral-100 flex items-center justify-between text-[11px] text-neutral-400">
                    <button
                      type="button"
                      onClick={() => onSelectReport(report.report_id)}
                      className="text-emerald-700 hover:underline font-semibold flex items-center gap-1 cursor-pointer"
                    >
                      <span>Audit Trail & Evidence</span>
                      <ExternalLink className="w-3 h-3" />
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </main>

      {/* =========================================================================
          BOTTOM FOOTER: Clean & Authoritative
          ========================================================================= */}
      <footer role="contentinfo" className="w-full border-t border-neutral-200/80 bg-white text-xs text-neutral-500 select-none mt-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 py-5 flex flex-col sm:flex-row items-center justify-between gap-3 text-[11px]">
          <div className="flex items-center gap-2 text-neutral-600">
            <span className="w-2 h-2 rounded-full bg-emerald-600" aria-hidden="true" />
            <span className="font-bold text-neutral-900 text-xs">infoTrust</span>
            <span>· Independent Electoral Intelligence</span>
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
