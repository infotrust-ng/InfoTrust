import React, { useState } from 'react';
import { ApiProvider, useApi } from './context/ApiContext';
import { AccessibilityProvider } from './context/AccessibilityContext';
import { AccessibilityToolbar } from './components/common/AccessibilityToolbar';
import { FloatingMobileNav } from './components/layout/FloatingMobileNav';
import { Navbar } from './components/layout/Navbar';
import { NavTab, Sidebar } from './components/layout/Sidebar';
import { Footer } from './components/layout/Footer';
import { FeedView } from './components/endpoints/FeedView';
import { ReportView } from './components/endpoints/ReportView';
import { SubmissionsView } from './components/endpoints/SubmissionsView';
import { ReviewView } from './components/endpoints/ReviewView';
import { SourcesView } from './components/endpoints/SourcesView';
import { NotificationsView } from './components/endpoints/NotificationsView';
import { AuthView } from './components/endpoints/AuthView';
import { HealthView } from './components/endpoints/HealthView';
import { LiveDemoView } from './components/endpoints/LiveDemoView';
import { ApiExplorerView } from './components/endpoints/ApiExplorerView';
import { PublicPortalView } from './components/endpoints/PublicPortalView';
import { AuthPageView } from './components/endpoints/AuthPageView';
import { X, ArrowLeft } from 'lucide-react';

const AppContent: React.FC = () => {
  const { currentUser } = useApi();
  const [viewMode, setViewMode] = useState<'portal' | 'auth' | 'submissions' | 'report' | 'expert'>('portal');
  const [authIntent, setAuthIntent] = useState<'submit' | 'general'>('general');
  const [publicReportId, setPublicReportId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<NavTab>('feed');
  const [selectedReportId, setSelectedReportId] = useState<string>(
    'a0000001-0000-0000-0000-000000000001'
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [a11yOpen, setA11yOpen] = useState(false);

  const handleSelectReport = (reportId: string) => {
    if (viewMode === 'portal' || viewMode === 'report') {
      setPublicReportId(reportId);
      setViewMode('report');
    } else {
      setSelectedReportId(reportId);
      setActiveTab('report');
    }
  };

  const handleSelectTab = (tab: NavTab) => {
    setMobileMenuOpen(false);

    if (tab === 'portal') {
      setViewMode('portal');
      setPublicReportId(null);
      return;
    }

    // Protected Route: submissions requires authentication
    if (tab === 'submissions') {
      if (currentUser.subject === 'anonymous') {
        setAuthIntent('submit');
        setViewMode('auth');
        return;
      }
      setViewMode('submissions');
      return;
    }

    // Protected Route: notifications requires authentication
    if (tab === 'notifications') {
      if (currentUser.subject === 'anonymous') {
        setAuthIntent('general');
        setViewMode('auth');
        return;
      }
      setActiveTab('notifications');
      setViewMode('expert');
      return;
    }

    // Protected Route: review requires reviewer or admin role
    if (tab === 'review') {
      if (currentUser.role !== 'reviewer' && currentUser.role !== 'admin') {
        setAuthIntent('general');
        setViewMode('auth');
        return;
      }
      setActiveTab('review');
      setViewMode('expert');
      return;
    }

    if (tab === 'auth') {
      setViewMode('auth');
      return;
    }

    setActiveTab(tab);
    setViewMode('expert');
  };

  return (
    <div className="min-h-screen bg-[#fafafa] flex flex-col text-neutral-900 font-sans relative overflow-x-hidden">
      {/* View Mode Router */}
      {viewMode === 'portal' && (
        <PublicPortalView
          onSelectReport={handleSelectReport}
          onOpenWorkspace={() => setViewMode('expert')}
          onOpenA11y={() => setA11yOpen(true)}
          onOpenAuth={(intent = 'general') => {
            setAuthIntent(intent);
            setViewMode('auth');
          }}
          onSubmitClaim={() => {
            if (currentUser.subject === 'anonymous') {
              setAuthIntent('submit');
              setViewMode('auth');
            } else {
              setViewMode('submissions');
            }
          }}
        />
      )}

      {viewMode === 'auth' && (
        <AuthPageView
          intent={authIntent}
          onBack={() => setViewMode('portal')}
          onSuccess={() => {
            if (authIntent === 'submit') {
              setViewMode('submissions');
            } else {
              setViewMode('portal');
            }
          }}
        />
      )}

      {viewMode === 'submissions' && (
        <div className="max-w-4xl mx-auto px-4 sm:px-6 w-full flex-1 pt-6 pb-12 space-y-4">
          <div className="flex items-center justify-between bg-white/95 backdrop-blur-md border border-neutral-200/80 rounded-2xl p-4 sm:px-6 shadow-xs">
            <button
              onClick={() => setViewMode('portal')}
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
              onClick={() => {
                setPublicReportId(null);
                setViewMode('portal');
              }}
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
            onBack={() => {
              setPublicReportId(null);
              setViewMode('portal');
            }}
          />
          <Footer />
        </div>
      )}

      {viewMode === 'expert' && (
        <>
          <Navbar
            activeTab={activeTab}
            mobileMenuOpen={mobileMenuOpen}
            onToggleMobileMenu={() => setMobileMenuOpen(!mobileMenuOpen)}
            onSwitchToPublic={() => {
              setViewMode('portal');
              setPublicReportId(null);
            }}
            onOpenA11y={() => setA11yOpen(true)}
          />

          {/* Boxed Centered Layout matching Navbar boundary */}
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 w-full flex-1 flex gap-6 lg:gap-8 pt-6 pb-12">
            {/* Desktop Sticky Sidebar (Only animated gradient border) */}
            <div className="hidden lg:block">
              <Sidebar activeTab={activeTab} onSelectTab={handleSelectTab} />
            </div>

            {/* Mobile Drawer */}
            {mobileMenuOpen && (
              <div className="fixed inset-0 z-50 lg:hidden flex">
                <div
                  className="fixed inset-0 bg-neutral-950/40 backdrop-blur-xs transition-opacity"
                  onClick={() => setMobileMenuOpen(false)}
                />
                <div className="relative w-64 bg-white text-neutral-900 h-full z-10 flex flex-col shadow-2xl border-r border-neutral-200 animate-in slide-in-from-left duration-200">
                  <div className="p-4 border-b border-neutral-100 flex items-center justify-between">
                    <span className="font-bold text-sm text-neutral-900">Navigation</span>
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
              {activeTab === 'portal' && (
                <PublicPortalView
                  onSelectReport={handleSelectReport}
                  onOpenWorkspace={() => setViewMode('expert')}
                  onOpenAuth={() => setViewMode('auth')}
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
                        setViewMode('auth');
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
              {activeTab === 'review' && (
                currentUser.role !== 'reviewer' && currentUser.role !== 'admin' ? (
                  <div className="p-8 text-center bg-white/95 rounded-2xl border border-neutral-200 space-y-3">
                    <h3 className="font-bold text-sm text-neutral-900">Reviewer Access Required</h3>
                    <p className="text-xs text-neutral-500 max-w-sm mx-auto">
                      Only accredited fact-checkers and administrators can review candidate claims and approve publication.
                    </p>
                    <button
                      onClick={() => {
                        setAuthIntent('general');
                        setViewMode('auth');
                      }}
                      className="px-4 py-2 bg-neutral-900 text-white rounded-xl text-xs font-semibold hover:bg-neutral-800 cursor-pointer"
                    >
                      Sign in as Reviewer
                    </button>
                  </div>
                ) : (
                  <ReviewView />
                )
              )}
              {activeTab === 'sources' && <SourcesView />}
              {activeTab === 'notifications' && (
                <NotificationsView onSelectReport={handleSelectReport} />
              )}
              {activeTab === 'auth' && <AuthView />}
              {activeTab === 'health' && <HealthView />}
              {activeTab === 'demo' && <LiveDemoView />}
              {activeTab === 'api-explorer' && <ApiExplorerView />}
            </main>
          </div>

          <Footer />
        </>
      )}

      {/* Breno-style Floating Bottom Navigation for Mobile & PWA */}
      <FloatingMobileNav
        currentView={viewMode === 'expert' ? activeTab : viewMode}
        onNavigate={(tab) => {
          if (tab === 'portal') {
            setViewMode('portal');
            setPublicReportId(null);
          } else if (tab === 'feed') {
            setViewMode('expert');
            setActiveTab('feed');
          } else if (tab === 'workspace') {
            setViewMode('expert');
            setActiveTab('review');
          } else if (tab === 'auth') {
            setViewMode('auth');
          }
        }}
        onSubmitClaim={() => {
          if (currentUser.subject === 'anonymous') {
            setAuthIntent('submit');
            setViewMode('auth');
          } else {
            setViewMode('submissions');
          }
        }}
        onOpenA11y={() => setA11yOpen(true)}
      />

      {/* Accessibility Preferences Modal */}
      <AccessibilityToolbar isOpen={a11yOpen} onClose={() => setA11yOpen(false)} />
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
