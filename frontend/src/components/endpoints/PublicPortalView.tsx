import React, { useEffect, useState, useRef } from 'react';
import { useApi } from '../../context/ApiContext';
import { useAccessibility } from '../../context/AccessibilityContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import { InfoTrustLogo } from '../common/InfoTrustLogo';
import { MediaLogosCarousel } from '../common/MediaLogosCarousel';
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
  Image as ImageIcon,
  Video,
  Upload,
  Cpu,
  Lock,
  ArrowRight,
  Menu,
  Check,
  Activity,
  FileSearch,
  Share2,
  Link2,
  Clipboard,
} from 'lucide-react';

interface PublicPortalViewProps {
  onSelectReport: (reportId: string) => void;
  onOpenWorkspace: () => void;
  onOpenAuth: (intent?: 'submit' | 'general') => void;
  onSubmitClaim: () => void;
  onOpenA11y?: () => void;
}

type VerificationType = 'text' | 'link' | 'media' | 'audio';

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

  // Search & Filter State
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedDomain, setSelectedDomain] = useState('All Domains');
  const [verificationType, setVerificationType] = useState<VerificationType>('text');
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);
  const [uploadedPreview, setUploadedPreview] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // App & Feed State
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);

  const verificationDomains = [
    'All Domains',
    'National Affairs & Politics',
    'Health & Medicine',
    'Economy & Markets',
    'Social Media & Viral Rumors',
    'Elections & Civic Affairs',
    'Science & Technology',
  ];

  const loadFeed = async () => {
    setLoading(true);
    try {
      const res = await fetchFeed();
      setReports(res.items);
    } catch {
      // Offline fallback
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
    setTimeout(() => {
      const resultsEl = document.getElementById('search-results-section');
      if (resultsEl) {
        resultsEl.scrollIntoView({ behavior: 'smooth' });
      }
    }, 100);
  };

  const handleActionSubmit = () => {
    if (currentUser.subject === 'anonymous') {
      onOpenAuth('submit');
    } else {
      onSubmitClaim();
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setUploadedFile(file);
      if (file.type.startsWith('image/')) {
        setUploadedPreview(URL.createObjectURL(file));
      } else {
        setUploadedPreview(null);
      }
      setSearchQuery((prev) => prev || `Verification request for: ${file.name}`);
    }
  };

  const handleMicClick = () => {
    if (isListening) {
      stopListening();
      setVoiceNotice(null);
    } else {
      setVoiceNotice('Listening... Speak your statement or claim.');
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

  // Helper to detect platform from entered URL or claim text
  const detectPlatform = (val: string) => {
    const lower = val.toLowerCase();
    if (lower.includes('youtube.com') || lower.includes('youtu.be')) {
      return { name: 'YouTube', color: 'bg-red-50 text-red-700 border-red-200' };
    }
    if (lower.includes('twitter.com') || lower.includes('x.com')) {
      return { name: 'X / Twitter', color: 'bg-neutral-100 text-neutral-900 border-neutral-300' };
    }
    if (lower.includes('facebook.com') || lower.includes('fb.watch')) {
      return { name: 'Facebook', color: 'bg-blue-50 text-blue-700 border-blue-200' };
    }
    if (lower.includes('instagram.com')) {
      return { name: 'Instagram', color: 'bg-pink-50 text-pink-700 border-pink-200' };
    }
    if (lower.includes('whatsapp.com') || lower.includes('wa.me')) {
      return { name: 'WhatsApp', color: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
    }
    if (lower.includes('tiktok.com')) {
      return { name: 'TikTok', color: 'bg-neutral-900 text-white border-neutral-800' };
    }
    if (lower.includes('t.me') || lower.includes('telegram.org')) {
      return { name: 'Telegram', color: 'bg-sky-50 text-sky-700 border-sky-200' };
    }
    if (lower.includes('reddit.com')) {
      return { name: 'Reddit', color: 'bg-orange-50 text-orange-700 border-orange-200' };
    }
    if (lower.includes('linkedin.com')) {
      return { name: 'LinkedIn', color: 'bg-blue-50 text-blue-800 border-blue-200' };
    }
    if (lower.includes('reuters.com')) {
      return { name: 'Reuters', color: 'bg-amber-50 text-amber-800 border-amber-200' };
    }
    if (lower.includes('bbc.com') || lower.includes('bbc.co.uk')) {
      return { name: 'BBC News', color: 'bg-red-50 text-red-900 border-red-200' };
    }
    if (lower.startsWith('http://') || lower.startsWith('https://')) {
      return { name: 'Web Source', color: 'bg-emerald-50 text-emerald-800 border-emerald-200' };
    }
    return null;
  };

  const detectedPlatform = detectPlatform(searchQuery);

  const handleSelectPlatform = (platformName: string) => {
    setVerificationType('link');
    setUploadedFile(null);
    setUploadedPreview(null);
    setSearchQuery('');
    const inputEl = document.getElementById('search-input');
    if (inputEl) {
      inputEl.focus();
      inputEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  };

  const handlePasteLink = async () => {
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText();
        if (text) {
          setVerificationType('link');
          setSearchQuery(text);
          setHasSearched(true);
        }
      }
    } catch {
      // Clipboard permission or fallback
    }
  };

  const scrollToSection = (id: string) => {
    setMobileMenuOpen(false);
    const element = document.getElementById(id);
    if (element) {
      element.scrollIntoView({ behavior: 'smooth' });
    }
  };

  const filteredReports = reports.filter((r) => {
    const matchesDomain =
      selectedDomain === 'All Domains' ||
      r.claim.toLowerCase().includes(selectedDomain.toLowerCase()) ||
      r.summary.toLowerCase().includes(selectedDomain.toLowerCase()) ||
      (r.context && r.context.toLowerCase().includes(selectedDomain.toLowerCase()));

    if (!searchQuery.trim()) return matchesDomain;

    const q = searchQuery.toLowerCase();
    const matchesQuery =
      r.claim.toLowerCase().includes(q) ||
      r.summary.toLowerCase().includes(q) ||
      r.label.toLowerCase().includes(q);

    return matchesDomain && matchesQuery;
  });

  return (
    <div className="min-h-screen flex flex-col justify-between bg-[#fafafa] font-sans">
      {/* WCAG Skip-to-content Link */}
      <a href="#search-input" className="skip-to-content">
        Skip to claim search
      </a>

      {/* Screen Reader ARIA Live Region */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {isListening
          ? 'Microphone active. Speak your claim.'
          : loading
          ? 'Searching verified registry...'
          : hasSearched
          ? `${filteredReports.length} reports found.`
          : ''}
      </div>

      {/* =========================================================================
          HERO & MEDIA CAROUSEL WRAPPER: Both fit inside the same initial 100vh fold
          ========================================================================= */}
      <div className="relative w-full min-h-screen lg:h-screen lg:max-h-screen flex flex-col justify-between text-white overflow-hidden shadow-md">
        {/* Realistic Background Image */}
        <div className="absolute inset-0 z-0">
          <img
            src="/hero_bg.jpg"
            alt="Universal investigative newsroom, data monitors, and media forensics center"
            className="w-full h-full object-cover object-center filter brightness-95"
          />
          {/* Authentic Emerald / Forest Green Tint Overlay */}
          <div className="absolute inset-0 bg-gradient-to-r from-emerald-950/92 via-emerald-900/82 to-emerald-950/88 mix-blend-multiply" />
          <div className="absolute inset-0 bg-emerald-900/40" />
        </div>

        {/* ----------------- Top Navigation Bar (Overlaid on Hero) ----------------- */}
        <header
          role="banner"
          className="relative z-30 w-full border-b border-white/15 select-none flex-shrink-0"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full flex items-center justify-between py-3 sm:py-3.5">
            {/* Left: Brand Monogram & Wordmark */}
            <div
              onClick={() => {
                setSearchQuery('');
                setHasSearched(false);
              }}
              className="flex items-center gap-2 cursor-pointer group"
              role="link"
              tabIndex={0}
              aria-label="veriFy Home"
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setSearchQuery('');
                  setHasSearched(false);
                }
              }}
            >
              <InfoTrustLogo size="sm" showWordmark={true} inverted={true} />
              <span className="hidden sm:inline-block text-[10px] font-semibold text-emerald-100 bg-white/15 border border-white/20 px-2 py-0.5 rounded-full uppercase tracking-wider ml-1">
                Truth Engine
              </span>
            </div>

            {/* Center Navigation Links: Smooth Scroll Anchor Links */}
            <nav aria-label="Landing Page Navigation" className="hidden lg:flex items-center gap-7 text-xs font-semibold tracking-wide uppercase">
              <button
                onClick={() => scrollToSection('why-us')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                Why Us
              </button>
              <button
                onClick={() => scrollToSection('services')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                Services
              </button>
              <button
                onClick={() => scrollToSection('how-it-works')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                How It Works
              </button>
              <button
                onClick={() => scrollToSection('audit-proofs')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                Audit Proofs
              </button>
              <button
                onClick={() => scrollToSection('transparency')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                Transparency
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

              {/* Login / User Profile Pill Button */}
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

              {/* Mobile Hamburger Button (Only on Public Page) */}
              <button
                onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
                className="lg:hidden p-2 rounded-lg bg-white/15 text-white hover:bg-white/25 transition-colors cursor-pointer"
                aria-label="Toggle mobile menu"
              >
                {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
              </button>
            </div>
          </div>
        </header>

        {/* ----------------- Mobile Slide-Over Drawer for Public Page ----------------- */}
        {mobileMenuOpen && (
          <div className="lg:hidden fixed inset-0 z-50 bg-neutral-950/70 backdrop-blur-sm animate-in fade-in duration-150">
            <div className="absolute top-0 right-0 w-72 h-full bg-white text-neutral-900 shadow-2xl p-6 flex flex-col justify-between">
              <div className="space-y-6">
                <div className="flex items-center justify-between pb-4 border-b border-neutral-100">
                  <InfoTrustLogo size="sm" showWordmark={true} />
                  <button
                    onClick={() => setMobileMenuOpen(false)}
                    className="p-1 rounded-lg text-neutral-500 hover:bg-neutral-100"
                    aria-label="Close menu"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                <nav className="flex flex-col gap-3 text-sm font-semibold uppercase tracking-wider text-neutral-700">
                  <button
                    onClick={() => scrollToSection('why-us')}
                    className="text-left py-2 hover:text-emerald-700"
                  >
                    Why Us
                  </button>
                  <button
                    onClick={() => scrollToSection('services')}
                    className="text-left py-2 hover:text-emerald-700"
                  >
                    Services
                  </button>
                  <button
                    onClick={() => scrollToSection('how-it-works')}
                    className="text-left py-2 hover:text-emerald-700"
                  >
                    How It Works
                  </button>
                  <button
                    onClick={() => scrollToSection('audit-proofs')}
                    className="text-left py-2 hover:text-emerald-700"
                  >
                    Audit Proofs
                  </button>
                  <button
                    onClick={() => scrollToSection('transparency')}
                    className="text-left py-2 hover:text-emerald-700"
                  >
                    Transparency
                  </button>
                </nav>
              </div>

              <div className="space-y-3 pt-6 border-t border-neutral-100">
                <button
                  onClick={() => {
                    setMobileMenuOpen(false);
                    handleActionSubmit();
                  }}
                  className="w-full py-2.5 px-4 rounded-xl border border-neutral-300 font-semibold text-xs flex items-center justify-center gap-2"
                >
                  <Plus className="w-4 h-4 text-emerald-700" />
                  <span>Submit Claim</span>
                </button>
                {currentUser.subject === 'anonymous' ? (
                  <button
                    onClick={() => {
                      setMobileMenuOpen(false);
                      onOpenAuth('general');
                    }}
                    className="w-full py-2.5 px-4 rounded-xl bg-emerald-700 text-white font-semibold text-xs flex items-center justify-center gap-2"
                  >
                    <span>Sign In</span>
                  </button>
                ) : (
                  <button
                    onClick={() => {
                      setMobileMenuOpen(false);
                      onOpenWorkspace();
                    }}
                    className="w-full py-2.5 px-4 rounded-xl bg-neutral-900 text-white font-semibold text-xs flex items-center justify-center gap-2"
                  >
                    <span>Open Workspace</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        )}

        {/* ----------------- Hero Typography & Docked Search Card ----------------- */}
        <div className="relative z-20 max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full my-auto py-2 sm:py-3 space-y-3 sm:space-y-4">
          <div className="max-w-3xl space-y-1 sm:space-y-1.5 select-none">
            <p className="text-xs sm:text-sm text-emerald-200/90 font-medium tracking-wide">
              Universal truth verification, media forensics & cryptographic integrity
            </p>
            <h1 className="text-2xl sm:text-4xl lg:text-5xl font-extrabold tracking-tight text-white leading-tight uppercase font-sans">
              FIND VERIFIED TRUTH. <br />
              <span className="text-white drop-shadow-md">VERIFY ANY CLAIM OR MEDIA</span>
            </h1>
          </div>

          {/* Signature Segmented Search Card with Image/Video Upload */}
          <div className="bg-white rounded-2xl md:rounded-3xl shadow-2xl border border-white/20 text-neutral-900 overflow-hidden">
            <form onSubmit={handleSearchSubmit} role="search">
              <div className="flex flex-col lg:flex-row items-stretch divide-y lg:divide-y-0 lg:divide-x divide-neutral-200">
                {/* 1. Category Tabs: TEXT CLAIM | LINK / URL | IMAGE / VIDEO | AUDIO NOTE */}
                <div className="flex items-center justify-around lg:justify-start px-2.5 py-1.5 bg-neutral-50/80 lg:w-[410px] flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setVerificationType('text');
                      setUploadedFile(null);
                      setUploadedPreview(null);
                    }}
                    className={`flex-1 flex flex-col items-center justify-center py-1.5 px-2 rounded-xl transition-all cursor-pointer ${
                      verificationType === 'text'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <FileText className="w-4 h-4 mb-0.5" />
                    <span className="text-[10px] uppercase tracking-wider">TEXT</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setVerificationType('link');
                      setUploadedFile(null);
                      setUploadedPreview(null);
                    }}
                    className={`flex-1 flex flex-col items-center justify-center py-1.5 px-2 rounded-xl transition-all cursor-pointer ${
                      verificationType === 'link'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <Link2 className="w-4 h-4 mb-0.5" />
                    <span className="text-[10px] uppercase tracking-wider">LINK / URL</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setVerificationType('media');
                      fileInputRef.current?.click();
                    }}
                    className={`flex-1 flex flex-col items-center justify-center py-1.5 px-2 rounded-xl transition-all cursor-pointer ${
                      verificationType === 'media'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <ImageIcon className="w-4 h-4 mb-0.5" />
                    <span className="text-[10px] uppercase tracking-wider">MEDIA</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setVerificationType('audio');
                      handleMicClick();
                    }}
                    className={`flex-1 flex flex-col items-center justify-center py-1.5 px-2 rounded-xl transition-all cursor-pointer ${
                      verificationType === 'audio'
                        ? 'bg-white text-emerald-800 shadow-xs border-b-2 border-emerald-600 font-bold'
                        : 'text-neutral-500 hover:text-neutral-900 font-medium'
                    }`}
                  >
                    <Radio className="w-4 h-4 mb-0.5" />
                    <span className="text-[10px] uppercase tracking-wider">AUDIO</span>
                  </button>

                  {/* Hidden file input for image/video upload */}
                  <input
                    type="file"
                    ref={fileInputRef}
                    onChange={handleFileChange}
                    accept="image/*,video/*"
                    className="hidden"
                  />
                </div>

                {/* 2. Middle Input Segment: Statement / Claim, Link URL, or Upload Attachment */}
                <div className="flex-1 px-4 py-2 sm:py-2.5 flex flex-col justify-center">
                  <div className="flex items-center justify-between mb-0.5">
                    <div className="flex items-center gap-2">
                      <label htmlFor="search-input" className="text-[10px] uppercase font-bold text-neutral-400 tracking-wider block">
                        {verificationType === 'link'
                          ? 'Public Post, Video, or Article URL'
                          : verificationType === 'media'
                          ? 'Attached Media Evidence / Context'
                          : verificationType === 'audio'
                          ? 'Voice Note Transcript or Audio Rumor'
                          : 'Statement, Claim, or Rumor Text'}
                      </label>

                      {/* Detected Platform Tag */}
                      {detectedPlatform && (
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-md border ${detectedPlatform.color} animate-in fade-in`}>
                          {detectedPlatform.name}
                        </span>
                      )}
                    </div>

                    {/* Direct Action: Upload File OR Paste from Clipboard */}
                    {verificationType === 'link' ? (
                      <button
                        type="button"
                        onClick={handlePasteLink}
                        className="text-[10px] text-emerald-700 hover:underline flex items-center gap-1 font-semibold cursor-pointer"
                      >
                        <Clipboard className="w-3 h-3" />
                        <span>Paste from Clipboard</span>
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        className="text-[10px] text-emerald-700 hover:underline flex items-center gap-1 font-semibold cursor-pointer"
                      >
                        <Upload className="w-3 h-3" />
                        <span>{uploadedFile ? 'Change File' : 'Upload Image / Video'}</span>
                      </button>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {/* Uploaded File Chip */}
                    {uploadedFile && (
                      <div className="flex items-center gap-1.5 bg-emerald-50 text-emerald-900 border border-emerald-200 px-2 py-0.5 rounded-lg text-xs font-medium flex-shrink-0">
                        {uploadedPreview ? (
                          <img src={uploadedPreview} alt="Preview" className="w-4 h-4 rounded object-cover" />
                        ) : (
                          <Video className="w-3.5 h-3.5 text-emerald-700" />
                        )}
                        <span className="max-w-[120px] truncate">{uploadedFile.name}</span>
                        <button
                          type="button"
                          onClick={() => {
                            setUploadedFile(null);
                            setUploadedPreview(null);
                          }}
                          className="text-emerald-700 hover:text-emerald-950 p-0.5"
                          aria-label="Remove uploaded file"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    )}

                    {verificationType === 'link' && (
                      <Link2 className="w-4 h-4 text-emerald-700 flex-shrink-0" />
                    )}

                    <input
                      id="search-input"
                      type="text"
                      value={searchQuery}
                      onChange={(e) => {
                        const val = e.target.value;
                        setSearchQuery(val);
                        if (val.trim().length > 0) setHasSearched(true);
                        // Auto-switch to link tab if a URL is pasted
                        if (
                          verificationType !== 'link' &&
                          (val.startsWith('http://') || val.startsWith('https://') || val.includes('youtube.com') || val.includes('x.com'))
                        ) {
                          setVerificationType('link');
                        }
                      }}
                      placeholder={
                        verificationType === 'link'
                          ? 'Paste YouTube, X/Twitter, WhatsApp, TikTok, Reuters, or BBC link...'
                          : verificationType === 'media'
                          ? 'Add caption or context for uploaded image/video...'
                          : 'Search public statements, viral claims, policy facts...'
                      }
                      className="w-full text-xs sm:text-sm font-semibold text-neutral-900 placeholder-neutral-400 focus:outline-none focus:ring-0 border-0 ring-0 shadow-none bg-transparent"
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

                {/* 3. Middle Segment: Verification Domain Selector */}
                <div className="px-4 py-2 sm:py-2.5 lg:w-60 flex flex-col justify-center bg-white">
                  <label htmlFor="domain-select" className="text-[10px] uppercase font-bold text-neutral-400 tracking-wider mb-0.5 block">
                    Domain / Category
                  </label>
                  <div className="flex items-center gap-2">
                    <Layers className="w-4 h-4 text-emerald-700 flex-shrink-0" />
                    <select
                      id="domain-select"
                      value={selectedDomain}
                      onChange={(e) => {
                        setSelectedDomain(e.target.value);
                        setHasSearched(true);
                      }}
                      className="w-full text-xs sm:text-sm font-semibold text-neutral-900 bg-transparent focus:outline-none focus:ring-0 border-0 ring-0 shadow-none cursor-pointer"
                    >
                      {verificationDomains.map((dom) => (
                        <option key={dom} value={dom}>
                          {dom}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* 4. Action CTA Button (Changed from Orange to OUR GREEN) */}
                <div className="flex items-stretch">
                  <button
                    type="submit"
                    className="w-full lg:w-40 py-3 sm:py-3.5 px-5 bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-xs sm:text-sm uppercase tracking-wider transition-colors cursor-pointer flex items-center justify-center gap-2 shadow-xs"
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
              className="mt-2 text-xs bg-emerald-50 text-emerald-900 border border-emerald-200 rounded-xl px-4 py-1.5 flex items-center justify-between"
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

        {/* ----------------- Media Logos Carousel: Docked in the same 100vh ----------------- */}
        <div className="relative z-30 w-full flex-shrink-0">
          <MediaLogosCarousel onSelectPlatform={handleSelectPlatform} />
        </div>
      </div>

      {/* =========================================================================
          DYNAMIC SEARCH RESULTS SECTION (Only visible when user actively searches)
          ========================================================================= */}
      {hasSearched && (
        <section
          id="search-results-section"
          aria-label="Search Results"
          className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-8 space-y-4"
        >
          <div className="flex items-center justify-between text-xs text-neutral-500 pb-2 border-b border-neutral-200">
            <span className="font-semibold text-neutral-800">
              Verified Records ({filteredReports.length})
            </span>
            <button
              onClick={() => {
                setHasSearched(false);
                setSearchQuery('');
                setSelectedDomain('All Domains');
                setUploadedFile(null);
                setUploadedPreview(null);
                stopSpeaking();
              }}
              className="text-emerald-700 hover:underline cursor-pointer font-medium"
            >
              Clear Results
            </button>
          </div>

          {loading ? (
            <div className="text-center py-12 text-xs text-neutral-400">
              Searching verified cryptographic registry...
            </div>
          ) : filteredReports.length === 0 ? (
            <div className="text-center py-12 bg-white rounded-2xl border border-neutral-200 p-8 space-y-3">
              <FileCheck2 className="w-8 h-8 text-neutral-400 mx-auto" />
              <div className="text-sm font-bold text-neutral-900">No verified reports matching query</div>
              <p className="text-xs text-neutral-500 max-w-sm mx-auto">
                This claim has not yet been processed. Submit it to our multi-agent pipeline for immediate analysis.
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
                        <span>Audit Trail & Proofs</span>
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

      {/* =========================================================================
          SECTION 1: WHY US (Why veriFy)
          ========================================================================= */}
      <section id="why-us" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80">
        <div className="max-w-3xl mb-12 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <Shield className="w-4 h-4" />
            <span>Why veriFy</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            Cryptographic Integrity in an Age of Disinformation
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            Unlike traditional fact-checking that relies on unverifiable claims, veriFy combines multimodal artificial intelligence, human editorial verification, and cryptographic anchoring on Arbitrum Sepolia.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="bg-white rounded-2xl border border-neutral-200 p-6 space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <h3 className="font-bold text-base text-neutral-900">Tamper-Proof Proofs</h3>
            <p className="text-xs text-neutral-600 leading-relaxed">
              Every fact-check is canonicalized via RFC 8785 and anchored into Merkle trees on Ethereum Arbitrum Sepolia. Anyone can mathematically verify verdicts offline.
            </p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-6 space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold">
              <Cpu className="w-5 h-5" />
            </div>
            <h3 className="font-bold text-base text-neutral-900">Multimodal Forensics</h3>
            <p className="text-xs text-neutral-600 leading-relaxed">
              Accepts text statements, images, manipulated videos, and audio voice notes. Grounded retrieval prevents hallucinations and abstains when evidence is insufficient.
            </p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-6 space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold">
              <Globe className="w-5 h-5" />
            </div>
            <h3 className="font-bold text-base text-neutral-900">Universal & Multilingual</h3>
            <p className="text-xs text-neutral-600 leading-relaxed">
              Covers national policy, health, financial rumors, and elections with native linguistic fidelity in Hausa, Igbo, Yorùbá, Nigerian Pidgin, and English.
            </p>
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 2: SERVICES (Platform Capabilities)
          ========================================================================= */}
      <section id="services" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80">
        <div className="max-w-3xl mb-12 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <Layers className="w-4 h-4" />
            <span>Core Capabilities</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            Comprehensive Verification Services
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            Enterprise and citizen solutions built for speed, evidentiary rigor, and complete transparency.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
          <div className="bg-white rounded-2xl border border-neutral-200 p-5 space-y-2.5">
            <FileSearch className="w-6 h-6 text-emerald-700" />
            <h4 className="font-bold text-sm text-neutral-900">Statement Fact-Check</h4>
            <p className="text-xs text-neutral-500 leading-relaxed">
              Cross-references public statements, speeches, and viral claims against official registries and archival sources.
            </p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-5 space-y-2.5">
            <ImageIcon className="w-6 h-6 text-emerald-700" />
            <h4 className="font-bold text-sm text-neutral-900">Media Forensics</h4>
            <p className="text-xs text-neutral-500 leading-relaxed">
              Examines uploaded images and screenshots for synthetic generation, metadata tampering, and misleading context.
            </p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-5 space-y-2.5">
            <Radio className="w-6 h-6 text-emerald-700" />
            <h4 className="font-bold text-sm text-neutral-900">Audio & Voice Notes</h4>
            <p className="text-xs text-neutral-500 leading-relaxed">
              Transcribes regional audio recordings and WhatsApp voice notes, identifying the primary claim with high fidelity.
            </p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-5 space-y-2.5">
            <Share2 className="w-6 h-6 text-emerald-700" />
            <h4 className="font-bold text-sm text-neutral-900">Developer API</h4>
            <p className="text-xs text-neutral-500 leading-relaxed">
              RESTful endpoints for newsrooms, civil society, and platforms to integrate automated claim queries and proofs.
            </p>
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 3: HOW IT WORKS (The 5-Stage Verification Pipeline)
          ========================================================================= */}
      <section id="how-it-works" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80 bg-neutral-50/50">
        <div className="max-w-3xl mb-12 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <Activity className="w-4 h-4" />
            <span>The Pipeline</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            How veriFy Verifies Information
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            A deterministic, multi-stage architecture designed to stop false consensus before publication.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
          <div className="bg-white rounded-2xl border border-neutral-200 p-4 space-y-2">
            <div className="text-[11px] font-mono font-bold text-emerald-700">01 / INGESTION</div>
            <h4 className="font-bold text-sm text-neutral-900">Omnichannel</h4>
            <p className="text-xs text-neutral-500">Citizen submits text, audio, image, or video file via web or WhatsApp.</p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-4 space-y-2">
            <div className="text-[11px] font-mono font-bold text-emerald-700">02 / TRIAGE</div>
            <h4 className="font-bold text-sm text-neutral-900">AI Extraction</h4>
            <p className="text-xs text-neutral-500">Extracts atomic verifiable claims. If ungrounded, safely abstains to review.</p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-4 space-y-2">
            <div className="text-[11px] font-mono font-bold text-emerald-700">03 / RETRIEVAL</div>
            <h4 className="font-bold text-sm text-neutral-900">Evidence Match</h4>
            <p className="text-xs text-neutral-500">Retrieves primary documentation from official and accredited repositories.</p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-4 space-y-2">
            <div className="text-[11px] font-mono font-bold text-emerald-700">04 / REVIEW</div>
            <h4 className="font-bold text-sm text-neutral-900">Human Sign-off</h4>
            <p className="text-xs text-neutral-500">Accredited fact-checkers verify and set definitive final verdict labels.</p>
          </div>

          <div className="bg-white rounded-2xl border border-neutral-200 p-4 space-y-2">
            <div className="text-[11px] font-mono font-bold text-emerald-700">05 / ANCHOR</div>
            <h4 className="font-bold text-sm text-neutral-900">On-Chain Proof</h4>
            <p className="text-xs text-neutral-500">Committed to Arbitrum Sepolia contract as an immutable Merkle root.</p>
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 4: AUDIT PROOFS & BLOCKCHAIN
          ========================================================================= */}
      <section id="audit-proofs" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 items-center">
          <div className="space-y-4">
            <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
              <Lock className="w-4 h-4" />
              <span>Cryptographic Proofs</span>
            </div>
            <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
              Zero-Mock Blockchain Transparency
            </h2>
            <p className="text-sm text-neutral-600 leading-relaxed">
              Every published report contains a deterministic JSON canonicalization (RFC 8785) with domain separation <code className="bg-neutral-100 px-1 py-0.5 rounded text-neutral-900">ELECTION_REPORT:v1</code>.
            </p>
            <ul className="space-y-2.5 text-xs text-neutral-700 font-medium">
              <li className="flex items-center gap-2">
                <Check className="w-4 h-4 text-emerald-700" />
                <span>Arbitrum Sepolia Anchor Smart Contract (Chain ID: 421614)</span>
              </li>
              <li className="flex items-center gap-2">
                <Check className="w-4 h-4 text-emerald-700" />
                <span>SHA-256 Merkle Tree batch root generation for instant offline audit</span>
              </li>
              <li className="flex items-center gap-2">
                <Check className="w-4 h-4 text-emerald-700" />
                <span>Dual verification mode: pure mathematics offline or live RPC on-chain</span>
              </li>
            </ul>
            <div className="pt-2">
              <button
                onClick={onOpenWorkspace}
                className="px-5 py-2.5 rounded-xl bg-neutral-900 hover:bg-neutral-800 text-white font-semibold text-xs transition-colors cursor-pointer"
              >
                Open Audit Workspace & Explorer
              </button>
            </div>
          </div>

          <div className="bg-neutral-900 text-neutral-200 rounded-2xl p-6 font-mono text-xs shadow-xl space-y-3">
            <div className="flex items-center justify-between text-neutral-400 pb-2 border-b border-neutral-800">
              <span>CANONICAL MANIFEST (RFC 8785)</span>
              <span className="text-emerald-400">0xVALID</span>
            </div>
            <pre className="text-[11px] leading-relaxed text-neutral-300 overflow-x-auto">
{`{
  "domain": "ELECTION_REPORT:v1",
  "report_id": "a0000001-0000-0000-0000-000000000001",
  "verdict": "SUPPORTED",
  "claim_hash": "0x4f8a91bc7d20...",
  "merkle_root": "0x89e217ab09c4...",
  "network": "arbitrum-sepolia",
  "block_committed": 14920831
}`}
            </pre>
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 5: TRANSPARENCY & METHODOLOGY
          ========================================================================= */}
      <section id="transparency" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80">
        <div className="max-w-3xl mb-10 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <CheckCircle2 className="w-4 h-4" />
            <span>Editorial Standards</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            Nonpartisan Verification Principles
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            veriFy operates under strict nonpartisan evidentiary guidelines:
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 text-xs text-neutral-600">
          <div className="space-y-2">
            <h4 className="font-bold text-sm text-neutral-900">1. Evidence Grounding</h4>
            <p>Every conclusion must point to publicly auditable documents, archival video, or official records. No anonymous or uncorroborated sources.</p>
          </div>
          <div className="space-y-2">
            <h4 className="font-bold text-sm text-neutral-900">2. Right of Reply & Correction</h4>
            <p>Any subject of a fact-check can request a formal review. Updated reports publish append-only cryptographic version histories.</p>
          </div>
          <div className="space-y-2">
            <h4 className="font-bold text-sm text-neutral-900">3. Safe Abstention</h4>
            <p>When evidence is insufficient or contradictory, the platform labels the claim as <code className="bg-neutral-100 px-1 py-0.5 rounded">INSUFFICIENT_EVIDENCE</code> rather than forcing an ambiguous verdict.</p>
          </div>
        </div>
      </section>

      {/* =========================================================================
          BOTTOM FOOTER: Clean & Authoritative
          ========================================================================= */}
      <footer role="contentinfo" className="w-full border-t border-neutral-200/80 bg-white text-xs text-neutral-500 select-none">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 py-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-[11px]">
          <div className="flex items-center gap-2 text-neutral-600">
            <span className="w-2 h-2 rounded-full bg-emerald-600" aria-hidden="true" />
            <span className="font-bold text-neutral-900 text-xs">veriFy</span>
            <span>· Universal Information Integrity</span>
          </div>

          <div className="font-mono text-neutral-400">
            Arbitrum Sepolia: 421614 · RFC 8785 Proofs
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
            <button onClick={() => scrollToSection('transparency')} className="hover:text-neutral-900 cursor-pointer">
              Transparency
            </button>
            <button onClick={() => scrollToSection('how-it-works')} className="hover:text-neutral-900 cursor-pointer">
              Methodology
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
};
