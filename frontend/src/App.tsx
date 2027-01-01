import React, { useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { ApiProvider, useApi } from './context/ApiContext';
import { AccessibilityProvider } from './context/AccessibilityContext';
import { AccessibilityToolbar } from './components/common/AccessibilityToolbar';
import { FloatingBottomNav } from './components/layout/FloatingMobileNav';
import { Navbar } from './components/layout/Navbar';
import { NavTab, Sidebar } from './components/layout/Sidebar';
import { Footer } from './components/layout/Footer';
import { FeedView } from './components/endpoints/FeedView';
import { ReportView } from './components/endpoints/ReportView';
import { SubmissionsView } from './components/endpoints/SubmissionsView';
import { SUBMISSIONS_OPEN } from './lib/features';
import { ReviewView } from './components/endpoints/ReviewView';
import { SourcesView } from './components/endpoints/SourcesView';
import { NotificationsView } from './components/endpoints/NotificationsView';
import { HealthView } from './components/endpoints/HealthView';
import { LiveDemoView } from './components/endpoints/LiveDemoView';
import { ApiExplorerView } from './components/endpoints/ApiExplorerView';
import { PublicPortalView } from './components/endpoints/PublicPortalView';
import { AuthModal } from './components/common/AuthModal';
import { AppErrorBoundary } from './components/common/AppErrorBoundary';
import { OfflineNotice } from './components/common/OfflineNotice';
import { NewVersionNotice } from './components/common/NewVersionNotice';
import { canAccessTab, isAnonymous } from './lib/access';
import { VoiceMode } from './components/voice/VoiceMode';
import { PastQuestions } from './components/offline/PastQuestions';
import { useSavedAnswersUpkeep } from './hooks/useSavedAnswers';
import { handsFree } from './services/wake/handsFreeInstance';
import { X, ArrowLeft } from 'lucide-react';

const REPORT_PATH = /^\/reports\/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\/?$/;

/** Parse the small set of shareable paths this SPA supports. */
function parseRoute(pathname: string): { mode: 'portal' | 'report'; reportId: string | null } {
  const match = REPORT_PATH.exec(pathname);
  if (match) return { mode: 'report', reportId: match[1] };
  return { mode: 'portal', reportId: null };
}

const AppContent: React.FC = () => {
  const { currentUser, isOnline } = useApi();
  useSavedAnswersUpkeep(isOnline);
  const initialRoute = typeof window === 'undefined'
    ? { mode: 'portal' as const, reportId: null }
    : parseRoute(window.location.pathname);
  const [viewMode, setViewMode] = useState<'portal' | 'submissions' | 'report' | 'expert'>(initialRoute.mode);
  const [authIntent, setAuthIntent] = useState<'submit' | 'general'>('general');
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [pendingActionAfterAuth, setPendingActionAfterAuth] = useState<(() => void) | null>(null);
  const [publicReportId, setPublicReportId] = useState<string | null>(initialRoute.reportId);
  const [activeTab, setActiveTab] = useState<NavTab>('feed');
  const [selectedReportId, setSelectedReportId] = useState<string>(
    'a0000001-0000-0000-0000-000000000001'
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [a11yOpen, setA11yOpen] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  // True when "InfoTrust" opened voice: it starts listening without a tap.
  const [voiceWoken, setVoiceWoken] = useState(false);
  const [pastOpen, setPastOpen] = useState(false);
  // A past question to ask now; a new object each time, so the same one can be asked twice.
  const [askNow, setAskNow] = useState<{ question: string } | null>(null);
  const wake = useMemo(() => handsFree(), []);
  const wakeState = useSyncExternalStore(wake.subscribe, wake.getState);

  useEffect(() => {
    const stop = wake.onWake(() => {
      setVoiceWoken(true);
      setVoiceOpen(true);
    });
    return () => {
      stop();
    };
  }, [wake]);
  useEffect(() => {
    if (voiceOpen) wake.pause('voice');
    else wake.resume('voice');
  }, [voiceOpen, wake]);
  useEffect(() => {
    const onVisibility = () => (document.hidden ? wake.pause('hidden') : wake.resume('hidden'));
    const onActivate = () => wake.activate();
    onVisibility();
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('pointerdown', onActivate, true);
    window.addEventListener('keydown', onActivate, true);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('pointerdown', onActivate, true);
      window.removeEventListener('keydown', onActivate, true);
    };
  }, [wake]);

  // "V" enters the voice-first interface from anywhere except a text field.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (voiceOpen || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      const typing =
        target?.isContentEditable ||
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(target?.tagName || '');
      if (event.key.toLowerCase() === 'v' && !typing) {
        event.preventDefault();
        setVoiceOpen(true);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [voiceOpen]);

  /** Keep the URL shareable for the public report view (deep links, Back/Forward). */
  const showReport = (reportId: string) => {
    setPublicReportId(reportId);
    setViewMode('report');
    if (typeof window !== 'undefined') {
      const target = `/reports/${reportId}`;
      if (window.location.pathname !== target) window.history.pushState({ reportId }, '', target);
    }
  };

  const showPortal = () => {
    setPublicReportId(null);
    setViewMode('portal');
    if (typeof window !== 'undefined' && window.location.pathname !== '/') {
      window.history.pushState({}, '', '/');
    }
  };

  useEffect(() => {
    if (typeof window === 'undefined') return;
    // Normalise unsupported deep links (the host rewrites everything to index.html).
    if (window.location.pathname !== '/' && parseRoute(window.location.pathname).mode === 'portal') {
      window.history.replaceState({}, '', '/');
    }
    const onPopState = () => {
      const route = parseRoute(window.location.pathname);
      if (route.mode === 'report' && route.reportId) {
        setPublicReportId(route.reportId);
        setViewMode('report');
      } else {
        setPublicReportId(null);
        setViewMode('portal');
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const handleAuthSuccess = () => {
    setAuthModalOpen(false);
    if (authIntent === 'submit') {
      setViewMode('submissions');
    } else if (pendingActionAfterAuth) {
      pendingActionAfterAuth();
      setPendingActionAfterAuth(null);
    }
  };

  const handleSelectReport = (reportId: string) => {
    if (viewMode === 'portal' || viewMode === 'report') {
      showReport(reportId);
    } else {
      setSelectedReportId(reportId);
      setActiveTab('report');
    }
  };

  const handleSelectTab = (tab: NavTab) => {
    setMobileMenuOpen(false);

    if (tab === 'portal') {
      showPortal();
      return;
    }

    // Protected Route: submissions requires authentication
    if (tab === 'submissions') {
      if (!SUBMISSIONS_OPEN) return;
      if (currentUser.subject === 'anonymous') {
        setAuthIntent('submit');
        setPendingActionAfterAuth(() => () => setViewMode('submissions'));
        setAuthModalOpen(true);
        return;
      }
      setViewMode('submissions');
      return;
    }

    // Protected Route: notifications requires authentication
    if (tab === 'notifications') {
      if (currentUser.subject === 'anonymous') {
        setAuthIntent('general');
        setPendingActionAfterAuth(() => () => {
          setActiveTab('notifications');
          setViewMode('expert');
        });
        setAuthModalOpen(true);
        return;
      }
      setActiveTab('notifications');
      setViewMode('expert');
      return;
    }

    // Role-restricted pages: ask signed-out visitors to sign in. Signed-in accounts
    // without the role get the access message from the page guard below.
    if (!canAccessTab(tab, currentUser) && isAnonymous(currentUser)) {
      setAuthIntent('general');
      setPendingActionAfterAuth(() => () => {
        setActiveTab(tab);
        setViewMode('expert');
      });
      setAuthModalOpen(true);
      return;
    }

    if (tab === 'auth') {
      setAuthIntent('general');
      setAuthModalOpen(true);
      return;
    }

    setActiveTab(tab);
    setViewMode('expert');
  };

  // The signed-in bottom bar shares the corner with the voice button; the class
  // moves that button clear of it and keeps the footer readable above both.
  const showBottomNav = !isAnonymous(currentUser) && viewMode !== 'portal';
  const canReview = canAccessTab('review', currentUser);
  const tabAllowed = canAccessTab(activeTab, currentUser);

  return (
    <div className={`min-h-screen bg-[#fafafa] flex flex-col text-neutral-900 font-sans relative overflow-x-hidden ${showBottomNav ? 'has-bottom-nav' : ''} ${canReview ? 'can-review' : ''}`}>
      <OfflineNotice />
      <NewVersionNotice />
      {!voiceOpen && (
        <button
          type="button"
          className="voice-launcher"
          onClick={() => setVoiceOpen(true)}
          title="Talk to InfoTrust (V)"
          data-hands-free={wakeState}
        >
          <span className="voice-launcher__dot" aria-hidden="true" />
          <span>{wakeState === 'listening' ? 'Say “InfoTrust”' : 'Talk to InfoTrust'}</span>
          {wakeState === 'listening' && <span className="sr-only">, or tap to talk. Listening for InfoTrust on this device.</span>}
          <kbd className="hidden rounded border border-emerald-200/40 px-1.5 py-0.5 text-[10px] font-mono text-emerald-100/80 sm:inline">
            V
          </kbd>
        </button>
      )}
      {wakeState === 'waiting-for-tap' && !voiceOpen && (
        <p className="voice-wake-hint" role="status">
          Tap anywhere to start listening for “InfoTrust”.
        </p>
      )}
      <VoiceMode
        open={voiceOpen}
        autoStart={voiceWoken}
        handsFree={wake}
        onClose={() => {
          setVoiceOpen(false);
          setVoiceWoken(false);
        }}
        onOpenPastQuestions={() => {
          setVoiceOpen(false);
          setVoiceWoken(false);
          setPastOpen(true);
        }}
      />
      <PastQuestions
        open={pastOpen}
        isOnline={isOnline}
        onClose={() => setPastOpen(false)}
        onAsk={(question) => {
          setPastOpen(false);
          showPortal();
          setAskNow({ question });
        }}
      />
      {/* View Mode Router */}
      <AppErrorBoundary scope="section" resetKey={`${viewMode}:${publicReportId ?? ''}`}>
      {viewMode === 'portal' && (
        <PublicPortalView
          onSelectReport={handleSelectReport}
          onOpenWorkspace={() => setViewMode('expert')}
          onOpenA11y={() => setA11yOpen(true)}
          onOpenPastQuestions={() => setPastOpen(true)}
          askNow={askNow}
          onOpenAuth={(intent = 'general') => {
            setAuthIntent(intent);
            setAuthModalOpen(true);
          }}
          onSubmitClaim={() => {
            if (currentUser.subject === 'anonymous') {
              setAuthIntent('submit');
              setPendingActionAfterAuth(() => () => setViewMode('submissions'));
              setAuthModalOpen(true);
            } else {
              setViewMode('submissions');
            }
          }}
        />
      )}

      {viewMode === 'submissions' && (
        <div className="max-w-4xl mx-auto px-4 sm:px-6 w-full flex-1 pt-6 pb-12 space-y-4">
          <div className="flex items-center justify-between bg-white/95 backdrop-blur-md border border-neutral-200/80 rounded-2xl p-4 sm:px-6 shadow-xs">
            <button
              onClick={showPortal}
              className="flex items-center gap-2 text-xs font-semibold text-neutral-700 hover:text-neutral-950 px-3 py-1.5 rounded-lg hover:bg-neutral-100 transition-colors cursor-pointer"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Search</span>
            </button>
            <div className="flex items-center gap-2 text-xs text-neutral-500 font-mono">
              <span className="w-2 h-2 rounded-full bg-emerald-500" />
              <span>Citizen & Observer Verification Submission</span>
            </div>
          </div>
          <SubmissionsView />
          <Footer />
        </div>
      )}

      {viewMode === 'report' && (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 w-full flex-1 pt-6 pb-12 space-y-4">
          <div className="flex items-center justify-between bg-white/95 backdrop-blur-md border border-neutral-200/80 rounded-2xl p-4 sm:px-6 shadow-xs">
            <button
              onClick={showPortal}
              className="flex items-center gap-2 text-xs font-semibold text-neutral-700 hover:text-neutral-950 px-3 py-1.5 rounded-lg hover:bg-neutral-100 transition-colors cursor-pointer"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Search</span>
            </button>
            <div className="flex items-center gap-2 text-xs text-neutral-500 font-mono">
              <span className="w-2 h-2 rounded-full bg-emerald-500" />
              <span>Cryptographic Audit View</span>
            </div>
          </div>
          <ReportView
            reportId={publicReportId || selectedReportId}
            onBack={showPortal}
          />
          <Footer />
        </div>
      )}

      </AppErrorBoundary>

      {viewMode === 'expert' && (
        <>
          <Navbar
            activeTab={activeTab}
            mobileMenuOpen={mobileMenuOpen}
            onToggleMobileMenu={() => setMobileMenuOpen(!mobileMenuOpen)}
            onSwitchToPublic={showPortal}
            onOpenA11y={() => setA11yOpen(true)}
            onOpenAuth={() => {
              setAuthIntent('general');
              setAuthModalOpen(true);
            }}
          />

          {/* Centered Workspace Canvas: Sidebar replaced by Breno-style Floating Nav */}
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 w-full flex-1 pt-6 pb-12">
            {/* Slide-over Full Navigation Drawer (Triggered by Grip / Menu) */}
            {mobileMenuOpen && (
              <div className="fixed inset-0 z-50 flex">
                <div
                  className="fixed inset-0 bg-neutral-950/40 backdrop-blur-xs transition-opacity"
                  onClick={() => setMobileMenuOpen(false)}
                />
                <div className="relative w-72 bg-white text-neutral-900 h-full z-10 flex flex-col shadow-2xl border-r border-neutral-200 animate-in slide-in-from-left duration-200">
                  <div className="p-4 border-b border-neutral-100 flex items-center justify-between">
                    <span className="font-bold text-sm text-neutral-900">All Modules</span>
                    <button
                      onClick={() => setMobileMenuOpen(false)}
                      className="p-1 rounded-lg text-neutral-500 hover:text-neutral-900 hover:bg-neutral-100 cursor-pointer"
                    >
                      <X className="w-5 h-5" />
                    </button>
                  </div>
                  <div className="flex-1 overflow-y-auto p-3">
                    <Sidebar activeTab={activeTab} onSelectTab={handleSelectTab} />
                  </div>
                </div>
              </div>
            )}

            {/* Main Workspace Area */}
            <main className="flex-1 min-w-0">
              <AppErrorBoundary scope="section" resetKey={activeTab}>
              {activeTab === 'portal' && (
                <PublicPortalView
                  onSelectReport={handleSelectReport}
                  onOpenWorkspace={() => setViewMode('expert')}
                  onOpenPastQuestions={() => setPastOpen(true)}
                  onOpenAuth={() => {
                    setAuthIntent('general');
                    setAuthModalOpen(true);
                  }}
                  onSubmitClaim={() => setViewMode('submissions')}
                />
              )}
              {activeTab === 'feed' && <FeedView onSelectReport={handleSelectReport} />}
              {activeTab === 'report' && (
                <ReportView reportId={selectedReportId} onBack={() => setActiveTab('feed')} />
              )}
              {activeTab === 'submissions' && (
                currentUser.subject === 'anonymous' ? (
                  <div className="p-8 text-center bg-white/95 rounded-2xl border border-neutral-200 space-y-3">
                    <h3 className="font-bold text-sm text-neutral-900">Sign In Required</h3>
                    <p className="text-xs text-neutral-500 max-w-sm mx-auto">
                      Authentication is required to submit claims and upload evidence into the verification pipeline.
                    </p>
                    <button
                      onClick={() => {
                        setAuthIntent('submit');
                        setAuthModalOpen(true);
                      }}
                      className="px-4 py-2 bg-neutral-900 text-white rounded-xl text-xs font-semibold hover:bg-neutral-800 cursor-pointer"
                    >
                      Sign In to Continue
                    </button>
                  </div>
                ) : (
                  <SubmissionsView />
                )
              )}
              {!tabAllowed && (
                <div className="p-8 text-center bg-white/95 rounded-2xl border border-neutral-200 space-y-3">
                  <h3 className="font-bold text-sm text-neutral-900">
                    {activeTab === 'review' ? 'Reviewer Access Required' : 'Administrator Access Required'}
                  </h3>
                  <p className="text-xs text-neutral-500 max-w-sm mx-auto">
                    {activeTab === 'review'
                      ? 'Only accredited fact-checkers and administrators can review candidate claims and approve publication.'
                      : 'Only administrators can open this page.'}
                  </p>
                  <button
                    onClick={() => handleSelectTab('feed')}
                    className="px-4 py-2 bg-neutral-900 text-white rounded-xl text-xs font-semibold hover:bg-neutral-800 cursor-pointer"
                  >
                    Back to Verified Feed
                  </button>
                </div>
              )}
              {tabAllowed && activeTab === 'review' && <ReviewView />}
              {activeTab === 'sources' && <SourcesView />}
              {activeTab === 'notifications' && (
                <NotificationsView onSelectReport={handleSelectReport} />
              )}
              {tabAllowed && activeTab === 'health' && <HealthView />}
              {tabAllowed && activeTab === 'demo' && <LiveDemoView />}
              {tabAllowed && activeTab === 'api-explorer' && <ApiExplorerView />}
              </AppErrorBoundary>
            </main>
          </div>

          <Footer />
        </>
      )}

      {/* Breno-style Floating Bottom Navigation (Only after login, replaces sidebar) */}
      {showBottomNav && (
        <FloatingBottomNav
          activeTab={activeTab}
          onSelectTab={(tab) => handleSelectTab(tab)}
          onOpenMoreMenu={() => setMobileMenuOpen(true)}
          onAddContent={SUBMISSIONS_OPEN ? () => setViewMode('submissions') : undefined}
          onQuickVerify={canReview ? () => handleSelectTab('review') : undefined}
        />
      )}

      {/* Accessibility Preferences Modal */}
      <AccessibilityToolbar isOpen={a11yOpen} onClose={() => setA11yOpen(false)} />

      {/* Lightweight Quick Auth & Registration Popup Modal */}
      <AuthModal
        isOpen={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onSuccess={handleAuthSuccess}
        intent={authIntent}
      />
    </div>
  );
};

export default function App() {
  return (
    <AccessibilityProvider>
      <ApiProvider>
        <AppContent />
      </ApiProvider>
    </AccessibilityProvider>
  );
}
