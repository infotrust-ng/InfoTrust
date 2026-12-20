/**
 * Which roles may open each workspace page. This decides what the interface
 * shows; the API enforces reviewer/admin permissions on its own.
 */
import type { UserRole } from '../types/api';
import type { NavTab } from '../components/layout/Sidebar';
import { SUBMISSIONS_OPEN } from './features.ts';

type Account = { subject: string; role: UserRole };

const RESTRICTED_TABS: Partial<Record<NavTab, readonly UserRole[]>> = {
  review: ['reviewer', 'admin'],
  health: ['admin'],
  demo: ['admin'],
  'api-explorer': ['admin'],
};

export function isAnonymous(account: Account): boolean {
  return account.subject === 'anonymous';
}

export function canAccessTab(tab: NavTab, account: Account): boolean {
  if (tab === 'submissions' && !SUBMISSIONS_OPEN) return false;
  const roles = RESTRICTED_TABS[tab];
  if (!roles) return true;
  return !isAnonymous(account) && roles.includes(account.role);
}

/** Menu entries: pages the account may open; "Sign In" only while signed out. */
export function showsInMenu(tab: NavTab, account: Account): boolean {
  if (tab === 'auth') return isAnonymous(account);
  return canAccessTab(tab, account);
}
