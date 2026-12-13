import React, { useState, useRef } from 'react';
import { useApi } from '../../context/ApiContext';
import { UserRole } from '../../types/api';
import { InfoTrustLogo } from './InfoTrustLogo';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import {
  X,
  LogIn,
  UserPlus,
  ShieldCheck,
  UserCheck,
  KeyRound,
  Sparkles,
  ArrowRight,
  Shield,
} from 'lucide-react';

interface AuthModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
  intent?: 'submit' | 'general';
}

export const AuthModal: React.FC<AuthModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  intent = 'general',
}) => {
  const { switchPersona, loginDev, setCustomToken, currentUser, devAuthEnabled, authConfig } = useApi();
  const [authMode, setAuthMode] = useState<'signin' | 'register'>('signin');

  // Sign In State
  const [signInIdentifier, setSignInIdentifier] = useState('');
  const [signInRole, setSignInRole] = useState<UserRole>('public_user');

  // Register State
  const [registerName, setRegisterName] = useState('');
  const [registerEmail, setRegisterEmail] = useState('');
  const [registerRole, setRegisterRole] = useState<UserRole>('public_user');

  // Reviewer token (minted by the operator; verified by the backend)
  const [reviewerToken, setReviewerToken] = useState('');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const modalRef = useRef<HTMLDivElement>(null);

  // WCAG 2.2 Focus Trap and Escape listener
  useFocusTrap(modalRef, isOpen, onClose);

  if (!isOpen) return null;

  const handlePersonaSelect = async (role: UserRole) => {
    setLoading(true);
    setError(null);
    try {
      await switchPersona(role);
      onSuccess();
    } catch (err: any) {
      setError(err.message || 'Failed to authenticate');
    } finally {
      setLoading(false);
    }
  };

  const handleReviewerTokenSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await setCustomToken(reviewerToken);
      setReviewerToken('');
      onSuccess();
    } catch (err: any) {
      setError(err.message || 'Token rejected');
    } finally {
      setLoading(false);
    }
  };

  const handleSignInSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!signInIdentifier.trim()) {
      setError('Please enter your email or username');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await loginDev(signInIdentifier.trim(), signInRole);
      onSuccess();
    } catch (err: any) {
      setError(err.message || 'Sign in failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRegisterSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!registerName.trim()) {
      setError('Please enter your name');
      return;
    }
    const email = registerEmail.trim() || `${registerName.trim().toLowerCase().replace(/\s+/g, '.')}@infotrust.org`;
    setLoading(true);
    setError(null);
    try {
      await loginDev(email, registerRole);
      onSuccess();
    } catch (err: any) {
      setError(err.message || 'Registration failed');
    } finally {
      setLoading(false);
    }
  };

  // Always available: the operator-issued token is the only sign-in that exists
  // in production. It is verified by the backend before any identity is shown.
  const reviewerTokenForm = (
    <form onSubmit={handleReviewerTokenSubmit} className="space-y-2">
      <label htmlFor="reviewer-token" className="block text-[10px] uppercase font-bold text-neutral-400 tracking-wider">
        Sign in with a reviewer token
      </label>
      <input
        id="reviewer-token"
        type="password"
        autoComplete="off"
        spellCheck={false}
        value={reviewerToken}
        onChange={(e) => setReviewerToken(e.target.value)}
        placeholder="Paste the token issued by the InfoTrust operator"
        className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs font-mono text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
      />
      <button
        type="submit"
        disabled={loading || !reviewerToken.trim()}
        className="w-full py-2.5 px-4 bg-neutral-900 hover:bg-neutral-800 disabled:opacity-50 text-white font-bold text-xs rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5"
      >
        <KeyRound className="w-3.5 h-3.5" />
        <span>{loading ? 'Checking token...' : 'Verify token and sign in'}</span>
      </button>
      <p className="text-[10px] text-neutral-500">
        Your identity is confirmed by the server. Reviewer access is never created in the browser.
      </p>
    </form>
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/60 backdrop-blur-sm animate-in fade-in duration-150"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={modalRef}
        className="relative w-full max-w-md bg-white rounded-3xl shadow-2xl border border-neutral-200/90 overflow-hidden text-neutral-900 animate-in zoom-in-95 duration-150"
      >
        {/* Close Button */}
        <button
          onClick={onClose}
          className="absolute top-4 right-4 p-2 rounded-full text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100 transition-colors cursor-pointer z-10"
          aria-label="Close dialog"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="p-6 sm:p-8 space-y-5">
          {/* Brand Header */}
          <div className="text-center space-y-1.5 pt-1">
            <div className="flex justify-center mb-1">
              <InfoTrustLogo size="md" showWordmark={true} />
            </div>
            <h2 id="auth-modal-title" className="text-xl font-extrabold text-neutral-950 tracking-tight">
              {devAuthEnabled
                ? authMode === 'signin'
                  ? 'Welcome Back'
                  : 'Create an Account'
                : 'Reviewer Sign-In'}
            </h2>
            <p className="text-xs text-neutral-500 max-w-xs mx-auto">
              {devAuthEnabled
                ? intent === 'submit'
                  ? 'Sign in or register to submit a claim for multi-agent verification.'
                  : 'Sign in to access verified fact-checks and cryptographic tools.'
                : authConfig?.message ||
                  'Demo sign-in is disabled on this deployment. Use a token issued by the InfoTrust operator.'}
            </p>
          </div>

          {/* Mode Switcher Tabs (development only) */}
          {devAuthEnabled && (
          <div role="tablist" className="grid grid-cols-2 p-1 bg-neutral-100 rounded-2xl text-xs font-semibold">
            <button
              type="button"
              role="tab"
              aria-selected={authMode === 'signin'}
              onClick={() => {
                setAuthMode('signin');
                setError(null);
              }}
              className={`py-2 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 ${
                authMode === 'signin'
                  ? 'bg-white text-neutral-950 shadow-xs font-bold'
                  : 'text-neutral-500 hover:text-neutral-900'
              }`}
            >
              <LogIn className="w-3.5 h-3.5" />
              <span>Sign In</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={authMode === 'register'}
              onClick={() => {
                setAuthMode('register');
                setError(null);
              }}
              className={`py-2 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 ${
                authMode === 'register'
                  ? 'bg-white text-neutral-950 shadow-xs font-bold'
                  : 'text-neutral-500 hover:text-neutral-900'
              }`}
            >
              <UserPlus className="w-3.5 h-3.5" />
              <span>Register</span>
            </button>
          </div>
          )}

          {/* Error Banner */}
          {error && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-medium">
              {error}
            </div>
          )}

          {/* Form Body (development personas only) */}
          {devAuthEnabled && (authMode === 'signin' ? (
            /* ================= SIGN IN TAB ================= */
            <div className="space-y-4">
              <form onSubmit={handleSignInSubmit} className="space-y-3">
                <div>
                  <label htmlFor="signin-id" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                    Email or Username
                  </label>
                  <input
                    id="signin-id"
                    type="text"
                    required
                    value={signInIdentifier}
                    onChange={(e) => setSignInIdentifier(e.target.value)}
                    placeholder="e.g. adebayo@observer.ng or reviewer"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
                  />
                </div>

                <div className="flex items-center gap-2">
                  <select
                    value={signInRole}
                    onChange={(e) => setSignInRole(e.target.value as UserRole)}
                    className="px-3 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-700 bg-white focus:outline-none focus:border-neutral-800"
                    aria-label="Select role"
                  >
                    <option value="public_user">Citizen / Public</option>
                    <option value="reviewer">Fact-Checker / Reviewer</option>
                    <option value="admin">Platform Admin</option>
                  </select>

                  <button
                    type="submit"
                    disabled={loading || !signInIdentifier.trim()}
                    className="flex-1 py-2.5 px-4 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white font-bold text-xs rounded-xl transition-all cursor-pointer shadow-xs flex items-center justify-center gap-1.5"
                  >
                    <span>{loading ? 'Signing in...' : 'Sign In'}</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </form>

              {/* 1-Click Fast Personas */}
              <div className="pt-2 border-t border-neutral-100 space-y-2">
                <div className="text-[10px] uppercase font-bold text-neutral-400 tracking-wider">
                  Quick Demo Access:
                </div>
                <div className="grid grid-cols-1 gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => handlePersonaSelect('public_user')}
                    disabled={loading}
                    className="p-2 rounded-xl border border-neutral-200 hover:border-emerald-500 hover:bg-emerald-50/50 text-center transition-all cursor-pointer group"
                  >
                    <div className="font-semibold text-neutral-900 text-[11px] group-hover:text-emerald-800">Public User</div>
                    <div className="text-[9px] text-neutral-400">Citizen</div>
                  </button>

                </div>
              </div>
            </div>
          ) : (
            /* ================= REGISTER TAB ================= */
            <form onSubmit={handleRegisterSubmit} className="space-y-3">
              <div>
                <label htmlFor="reg-name" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Full Name
                </label>
                <input
                  id="reg-name"
                  type="text"
                  required
                  value={registerName}
                  onChange={(e) => setRegisterName(e.target.value)}
                  placeholder="e.g. Adebayo Johnson"
                  className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
                />
              </div>

              <div>
                <label htmlFor="reg-email" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Email Address
                </label>
                <input
                  id="reg-email"
                  type="email"
                  value={registerEmail}
                  onChange={(e) => setRegisterEmail(e.target.value)}
                  placeholder="e.g. adebayo@observer.ng"
                  className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Account Type
                </label>
                <select
                  value={registerRole}
                  onChange={(e) => setRegisterRole(e.target.value as UserRole)}
                  className="w-full px-3.5 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-700 bg-white focus:outline-none focus:border-neutral-800"
                >
                  <option value="public_user">Citizen / Public Contributor</option>
                  <option value="reviewer">Accredited Fact-Checker</option>
                </select>
              </div>

              <div className="pt-2">
                <button
                  type="submit"
                  disabled={loading || !registerName.trim()}
                  className="w-full py-2.5 px-4 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white font-bold text-xs rounded-xl transition-all cursor-pointer shadow-xs flex items-center justify-center gap-1.5"
                >
                  <span>{loading ? 'Creating Account...' : 'Create infoTrust Account'}</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </form>
          ))}
          <div className="pt-2 border-t border-neutral-100">
            {reviewerTokenForm}
          </div>
        </div>
      </div>
    </div>
  );
};
