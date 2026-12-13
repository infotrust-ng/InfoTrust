import React from 'react';
import {
  Search,
  Rss,
  FileCheck2,
  Send,
  ClipboardList,
  Database,
  Bell,
  KeyRound,
  HeartPulse,
  PlayCircle,
  Terminal,
} from 'lucide-react';
import { useApi } from '../../context/ApiContext';

export type NavTab =
  | 'portal'
  | 'feed'
  | 'report'
  | 'submissions'
  | 'review'
  | 'sources'
  | 'notifications'
  | 'auth'
  | 'health'
  | 'demo'
  | 'api-explorer';

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ activeTab, onSelectTab }) => {
  const { currentUser } = useApi();

  const navItems: {
    id: NavTab;
    label: string;
    endpoint: string;
    icon: React.ElementType;
    group: string;
    badge?: string;
  }[] = [
    {
      id: 'portal',
      label: 'Citizen Search',
      endpoint: 'Public Interface',
      icon: Search,
      group: 'Public Access',
    },
    {
      id: 'feed',
      label: 'Verified Feed',
      endpoint: 'GET /feed',
      icon: Rss,
      group: 'Public Access',
    },
    {
      id: 'report',
      label: 'Report & Audit',
      endpoint: 'GET /reports/{id}',
      icon: FileCheck2,
      group: 'Public Access',
    },
    {
      id: 'sources',
      label: 'Approved Sources',
      endpoint: 'GET /sources',
      icon: Database,
      group: 'Public Access',
    },
    {
      id: 'submissions',
      label: 'Submit Content',
      endpoint: 'POST /submissions',
      icon: Send,
      group: 'Citizen Verification',
    },
    {
      id: 'notifications',
      label: 'Alerts & Topics',
      endpoint: 'GET /notifications',
      icon: Bell,
      group: 'Citizen Verification',
    },
    {
      id: 'review',
      label: 'Review Queue',
      endpoint: 'GET /review/queue',
      icon: ClipboardList,
      group: 'Editorial & Ops',
      badge: currentUser.role === 'reviewer' || currentUser.role === 'admin' ? 'Active' : undefined,
    },
    {
      id: 'auth',
      label: 'Authentication',
      endpoint: 'POST /auth/dev-token',
      icon: KeyRound,
      group: 'System & Tools',
    },
    {
      id: 'health',
      label: 'System Health',
      endpoint: 'GET /health/live',
      icon: HeartPulse,
      group: 'System & Tools',
    },
    {
      id: 'demo',
      label: 'Audit Walkthrough',
      endpoint: 'Section 16 Story',
      icon: PlayCircle,
      group: 'Testing & Specs',
    },
    {
      id: 'api-explorer',
      label: 'API Console',
      endpoint: 'All 15 Endpoints',
      icon: Terminal,
      group: 'Testing & Specs',
    },
  ];

  const groups = Array.from(new Set(navItems.map(item => item.group)));

  return (
    <aside className="w-56 flex-shrink-0 sticky top-20 self-start space-y-4">
      {/* Animated Gradient Border Frame (No local blur aura) */}
      <div className="relative rounded-2xl p-[1.5px] overflow-hidden shadow-sm shadow-neutral-900/5">
        {/* Continuous Rotating Conic Gradient Beam */}
        <div
          className="absolute inset-[-150%] animate-spin-slow bg-[conic-gradient(from_0deg,#059669_0%,#10b981_16%,#38bdf8_32%,#e2e8f0_50%,#059669_66%,#06b6d4_82%,#10b981_100%)] pointer-events-none"
          aria-hidden="true"
        />

        {/* Inner Content Card (High-clarity white backdrop) */}
        <div className="relative z-10 bg-white rounded-[15px] p-2.5 space-y-4">
          {groups.map(groupName => (
            <div key={groupName} className="space-y-0.5">
              <div className="px-2.5 mb-1 text-[10px] font-semibold uppercase tracking-wider text-neutral-500">
                {groupName}
              </div>
              {navItems
                .filter(item => item.group === groupName)
                .map(item => {
                  const Icon = item.icon;
                  const isActive = activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => onSelectTab(item.id)}
                      aria-current={isActive ? 'page' : undefined}
                      className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium transition-all flex items-center justify-between cursor-pointer ${
                        isActive
                          ? 'bg-neutral-900 text-white font-semibold shadow-xs'
                          : 'text-neutral-600 hover:bg-neutral-100 hover:text-neutral-950'
                      }`}
                    >
                      <div className="flex items-center gap-2 truncate">
                        <Icon className={`w-3.5 h-3.5 flex-shrink-0 ${isActive ? 'text-white' : 'text-neutral-500'}`} />
                        <span className="truncate">{item.label}</span>
                      </div>
                      {item.badge && (
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                      )}
                    </button>
                  );
                })}
            </div>
          ))}
        </div>
      </div>

      <div className="px-3 py-1 text-[11px] text-neutral-500 flex items-center justify-between">
        <span>Nigeria 2026</span>
        <span className="font-mono text-[10px]">v1.0.0</span>
      </div>
    </aside>
  );
};
