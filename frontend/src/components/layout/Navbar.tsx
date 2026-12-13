import React, { useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { ChevronDown, Menu, X, Globe, Eye } from 'lucide-react';
import { NavTab } from './Sidebar';
import { InfoTrustLogo } from '../common/InfoTrustLogo';

const TAB_META: Record<NavTab, { title: string; endpoint: string }> = {
  portal: { title: 'Citizen Search', endpoint: 'Public Interface' },
  feed: { title: 'Verified Feed', endpoint: 'GET /feed' },
  report: { title: 'Report & Audit', endpoint: 'GET /reports/{id}' },
  submissions: { title: 'Submit Claim', endpoint: 'POST /submissions' },
  review: { title: 'Review Queue', endpoint: 'GET /review/queue' },
  sources: { title: 'Approved Sources', endpoint: 'GET /sources' },
  notifications: { title: 'Notifications', endpoint: 'GET /notifications' },
  auth: { title: 'Authentication', endpoint: 'POST /auth/dev-token' },
  health: { title: 'System Health', endpoint: 'GET /health/live' },
  demo: { title: 'Audit Walkthrough', endpoint: 'Section 16' },
  'api-explorer': { title: 'API Console', endpoint: '15 Endpoints' },
};

interface NavbarProps {
  activeTab: NavTab;
  mobileMenuOpen: boolean;
  onToggleMobileMenu: () => void;
  onSwitchToPublic: () => void;
  onOpenA11y?: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({
  activeTab,
  mobileMenuOpen,
  onToggleMobileMenu,
  onSwitchToPublic,
  onOpenA11y,
}) => {
  const {
    currentUser,
    switchPersona,
    devAuthEnabled,
    serverLive,
    serverLatency,
    checkHealth,
    logout,
  } = useApi();

  const [dropdownOpen, setDropdownOpen] = useState(false);
  const currentMeta = TAB_META[activeTab] || { title: 'Electoral Platform', endpoint: '/api/v1' };

  return (
    <header className="sticky top-0 z-40 bg-white/95 backdrop-blur-md border-b border-neutral-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-14">
          {/* Left: Brand */}
          <div className="flex items-center gap-3">
            <button
              onClick={onToggleMobileMenu}
              className="lg:hidden p-1.5 rounded-lg text-neutral-600 hover:text-neutral-950 hover:bg-neutral-100 cursor-pointer"
              aria-label="Toggle navigation menu"
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>

            <div
              onClick={onSwitchToPublic}
              className="cursor-pointer"
              role="link"
              tabIndex={0}
              aria-label="infoTrust Home"
            >
              <InfoTrustLogo size="sm" showWordmark={true} />
            </div>
          </div>

          {/* Right: Controls */}
          <div className="flex items-center gap-2.5 sm:gap-3 text-xs">
            {/* Active section badge on desktop */}
            <div className="hidden md:flex items-center gap-2 mr-1">
              <span className="font-semibold text-neutral-800 text-xs">
                {currentMeta.title}
              </span>
              <span className="font-mono text-[10px] text-neutral-400 bg-neutral-100 px-2 py-0.5 rounded border border-neutral-200">
                {currentMeta.endpoint}
              </span>
            </div>

            {/* Switch to Public Search Portal Button */}
            <button
              onClick={onSwitchToPublic}
              className="flex items-center gap-1.5 px-3 py-1 rounded-lg border border-neutral-200 bg-neutral-50 hover:bg-neutral-100 text-neutral-800 font-medium text-[11px] transition-colors cursor-pointer focus-visible:ring-2"
              title="Return to Citizen Public Search Portal"
            >
              <Globe className="w-3.5 h-3.5 text-emerald-600" />
              <span>Public Portal</span>
            </button>

            {/* Accessibility Quick Preferences */}
            {onOpenA11y && (
              <button
                onClick={onOpenA11y}
                className="p-1.5 rounded-lg border border-neutral-200 bg-neutral-50 hover:bg-emerald-50 text-neutral-700 hover:text-emerald-800 transition-colors cursor-pointer focus-visible:ring-2"
                title="Accessibility Preferences (Contrast, Font scaling, Speech, Motion)"
                aria-label="Open accessibility and inclusivity preferences"
              >
                <Eye className="w-4 h-4 text-emerald-600" />
              </button>
            )}

            {/* Live API Health Probe */}
            <button
              onClick={() => checkHealth()}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-neutral-200 text-neutral-700 hover:bg-neutral-50 transition-colors cursor-pointer"
              title="Click to re-probe backend API health"
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  serverLive === true
                    ? 'bg-emerald-600'
                    : serverLive === false
                    ? 'bg-red-600'
                    : 'bg-neutral-400'
                }`}
              />
              <span className="font-medium text-[11px]">
                {serverLive === true
                  ? `API (${serverLatency}ms)`
                  : serverLive === false
                  ? 'API Offline'
                  : 'Probing API'}
              </span>
            </button>

            {/* Persona Switcher Dropdown */}
            <div className="relative">
              <button
                onClick={() => setDropdownOpen(!dropdownOpen)}
                className="flex items-center gap-2 px-2.5 py-1 rounded-lg border border-neutral-200 bg-white hover:bg-neutral-50 text-neutral-800 transition-colors cursor-pointer"
              >
                <span className="w-1.5 h-1.5 rounded-full bg-neutral-900" />
                <span className="font-medium text-[11px] truncate max-w-[110px] sm:max-w-[140px]">
                  {currentUser.subject}
                </span>
                <span className="text-[10px] font-mono uppercase text-neutral-400 bg-neutral-100 px-1.5 py-0.2 rounded hidden sm:inline-block">
                  {currentUser.role.replace('_', ' ')}
                </span>
                <ChevronDown className="w-3 h-3 text-neutral-400" />
              </button>

              {dropdownOpen && (
                <div className="absolute right-0 mt-1.5 w-64 rounded-xl bg-white shadow-xl border border-neutral-200 py-1.5 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                  <div className="px-3 py-1.5 border-b border-neutral-100">
                    <div className="text-[10px] text-neutral-400 uppercase font-semibold">Active Session</div>
                    <div className="font-medium text-neutral-900 truncate mt-0.5">{currentUser.subject}</div>
                    <div className="text-[11px] text-neutral-500 font-mono mt-0.5">Role: {currentUser.role}</div>
                  </div>

                  <div className="py-1">
                    <div className="px-3 py-1 text-[10px] text-neutral-400 uppercase font-semibold">
                      {devAuthEnabled ? 'Switch Persona' : 'Demo personas'}
                    </div>
                    {devAuthEnabled ? (
                      <>
                    <button
                      onClick={() => {
                        switchPersona('public_user');
                        setDropdownOpen(false);
                      }}
                      className="w-full text-left px-3 py-1.5 hover:bg-neutral-50 flex items-center justify-between cursor-pointer"
                    >
                      <div>
                        <div className="font-medium text-neutral-900">Citizen</div>
                        <div className="text-[10px] text-neutral-400">citizen-kemi@example.org</div>
                      </div>
                      <span className="text-[10px] text-neutral-400 font-mono">public_user</span>
                    </button>
                    <button
                      onClick={() => {
                        switchPersona('reviewer');
                        setDropdownOpen(false);
                      }}
                      className="w-full text-left px-3 py-1.5 hover:bg-neutral-50 flex items-center justify-between cursor-pointer"
                    >
                      <div>
                        <div className="font-medium text-neutral-900">Fact Reviewer</div>
                        <div className="text-[10px] text-neutral-400">reviewer-amina@example.org</div>
                      </div>
                      <span className="text-[10px] text-neutral-400 font-mono">reviewer</span>
                    </button>
                    <button
                      onClick={() => {
                        switchPersona('admin');
                        setDropdownOpen(false);
                      }}
                      className="w-full text-left px-3 py-1.5 hover:bg-neutral-50 flex items-center justify-between cursor-pointer"
                    >
                      <div>
                        <div className="font-medium text-neutral-900">System Admin</div>
                        <div className="text-[10px] text-neutral-400">admin-chidi@example.org</div>
                      </div>
                      <span className="text-[10px] text-neutral-400 font-mono">admin</span>
                    </button>
                      </>
                    ) : (
                      <p className="px-3 py-2 text-[11px] text-neutral-500 leading-relaxed">
                        Demo personas are disabled on this deployment. Sign in with a reviewer token issued by the
                        InfoTrust operator.
                      </p>
                    )}
                  </div>

                  <div className="border-t border-neutral-100 pt-1">
                    <button
                      onClick={() => {
                        logout();
                        setDropdownOpen(false);
                      }}
                      className="w-full text-left px-3 py-1.5 hover:bg-neutral-50 text-red-600 font-medium cursor-pointer"
                    >
                      Sign Out (Anonymous)
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
};
