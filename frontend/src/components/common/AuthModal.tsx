import React, { useRef, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { externalAuthConfigured } from '../../services/supabaseAuth';
import { InfoTrustLogo } from './InfoTrustLogo';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { ArrowRight, KeyRound, LogIn, Mail, ShieldCheck, UserPlus, X } from 'lucide-react';
import { SUBMISSIONS_OPEN } from '../../lib/features';

interface AuthModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
  intent?: 'submit' | 'general';
}

/**
 * The single sign-in surface for the portal and the expert workspace.
 *
 * Three mutually exclusive modes, chosen from verified capabilities:
 *  - real accounts (Supabase email/password) when the build has a project and the
 *    API verifies its JWTs;
 *  - development sign-in (server-issued demo tokens) when the API allows it;
 *  - operator-issued bearer token otherwise (always available).
 */
export const AuthModal: React.FC<AuthModalProps> = ({ isOpen, onClose, onSuccess, intent = 'general' }) => {
  const {
    currentUser,
    displayName,
    devAuthEnabled,
    externalAuthEnabled,
    authConfig,
    loginDev,
    switchPersona,
    setCustomToken,
    signInWithPassword,
    registerWithPassword,
    authNotice,
    dismissAuthNotice,
  } = useApi();

  const [mode, setMode] = useState<'signin' | 'register'>('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [devSubject, setDevSubject] = useState('');
  const [reviewerToken, setReviewerToken] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const modalRef = useRef<HTMLDivElement>(null);
  useFocusTrap(modalRef, isOpen, onClose);

  if (!isOpen) return null;

  const withFeedback = async (action: () => Promise<void>) => {
    setLoading(true);
    setError(null);
    setNotice(null);
    dismissAuthNotice();
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleAccountSubmit = (event: React.FormEvent) =>
    withFeedback(async () => {
      event.preventDefault();
      if (!email.trim() || !password) throw new Error('Enter your email and password.');
      if (mode === 'register') {
        if (password.length < 8) throw new Error('Choose a password of at least 8 characters.');
        const outcome = await registerWithPassword(email.trim(), password);
        if (outcome.needsConfirmation) {
          setMode('signin');
          setNotice('Account created. Check your email to confirm it, then sign in.');
          return;
        }
        onSuccess();
        return;
      }
      await signInWithPassword(email.trim(), password);
      onSuccess();
    });

  const handleDevSubmit = (event: React.FormEvent) =>
    withFeedback(async () => {
      event.preventDefault();
      if (!devSubject.trim()) throw new Error('Enter an email or username for the demo session.');
      await loginDev(devSubject.trim(), 'public_user');
      onSuccess();
    });

  const handleDemoCitizen = () =>
    withFeedback(async () => {
      await switchPersona('public_user');
      onSuccess();
    });

  const handleTokenSubmit = (event: React.FormEvent) =>
    withFeedback(async () => {
      event.preventDefault();
      await setCustomToken(reviewerToken);
      setReviewerToken('');
      onSuccess();
    });

  const title = externalAuthEnabled
    ? mode === 'register'
      ? 'Create your account'
      : 'Sign in to InfoTrust'
    : devAuthEnabled
      ? 'Development sign-in'
      : 'Reviewer sign-in';

  const subtitle = externalAuthEnabled
    ? intent === 'submit'
      ? 'Create a verified account to submit claims and follow their review.'
      : SUBMISSIONS_OPEN
        ? 'Sign in to submit claims, follow reviews and use the workspace.'
        : 'Sign in to follow topics and use the workspace.'
    : devAuthEnabled
      ? 'This deployment allows demo accounts. Reviewer and admin access still needs an operator token.'
      : authConfig?.message ||
        'Use a reviewer token issued by the InfoTrust operator. Reviewer access is never created in the browser.';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/60 backdrop-blur-sm animate-in fade-in duration-150"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={modalRef}
        className="relative w-full max-w-md bg-white rounded-3xl shadow-2xl border border-neutral-200/90 overflow-hidden text-neutral-900 animate-in zoom-in-95 duration-150"
      >
        <button
          onClick={onClose}
          className="absolute top-4 right-4 p-2 rounded-full text-neutral-500 hover:text-neutral-700 hover:bg-neutral-100 transition-colors cursor-pointer z-10"
          aria-label="Close dialog"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="p-6 sm:p-8 space-y-5">
          <div className="text-center space-y-1.5 pt-1">
            <div className="flex justify-center mb-1">
              <InfoTrustLogo size="md" showWordmark={true} />
            </div>
            <h2 id="auth-modal-title" className="text-xl font-extrabold text-neutral-950 tracking-tight">
              {title}
            </h2>
            <p className="text-xs text-neutral-500 max-w-xs mx-auto">{subtitle}</p>
          </div>

          {externalAuthEnabled && (
            <>
              <div role="tablist" aria-label="Sign in or create an account"
                   className="grid grid-cols-2 p-1 bg-neutral-100 rounded-2xl text-xs font-semibold"
                   onKeyDown={(event) => {
                     if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
                     event.preventDefault();
                     const values = ['signin', 'register'] as const;
                     const index = values.indexOf(mode);
                     const next = event.key === 'Home' ? 0
                       : event.key === 'End' ? values.length - 1
                       : event.key === 'ArrowRight' ? (index + 1) % values.length
                       : (index - 1 + values.length) % values.length;
                     setMode(values[next]);
                     setError(null);
                     setNotice(null);
                     document.getElementById(`auth-tab-${values[next]}`)?.focus();
                   }}>
                {(['signin', 'register'] as const).map((value) => (
                  <button
                    key={value}
                    type="button"
                    id={`auth-tab-${value}`}
                    role="tab"
                    aria-selected={mode === value}
                    aria-controls={`auth-panel-${value}`}
                    tabIndex={mode === value ? 0 : -1}
                    onClick={() => {
                      setMode(value);
                      setError(null);
                      setNotice(null);
                    }}
                    className={`py-2 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 ${
                      mode === value
                        ? 'bg-white text-neutral-950 shadow-xs font-bold'
                        : 'text-neutral-500 hover:text-neutral-900'
                    }`}
                  >
                    {value === 'signin' ? (
                      <>
                        <LogIn className="w-3.5 h-3.5" /> Sign in
                      </>
                    ) : (
                      <>
                        <UserPlus className="w-3.5 h-3.5" /> Create account
                      </>
                    )}
                  </button>
                ))}
              </div>

              <form onSubmit={handleAccountSubmit} className="space-y-3"
                    role="tabpanel" id={`auth-panel-${mode}`} aria-labelledby={`auth-tab-${mode}`}>
                <div>
                  <label htmlFor="auth-email" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                    Email address
                  </label>
                  <input
                    id="auth-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    placeholder="you@example.org"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
                  />
                </div>
                <div>
                  <label htmlFor="auth-password" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                    Password
                  </label>
                  <input
                    id="auth-password"
                    type="password"
                    required
                    autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder={mode === 'register' ? 'At least 8 characters' : 'Your password'}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading || !email.trim() || !password}
                  className="w-full py-2.5 px-4 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white font-bold text-xs rounded-xl transition-all cursor-pointer shadow-xs flex items-center justify-center gap-1.5"
                >
                  <Mail className="w-3.5 h-3.5" />
                  <span>
                    {loading
                      ? mode === 'register'
                        ? 'Creating account…'
                        : 'Signing in…'
                      : mode === 'register'
                        ? 'Create account'
                        : 'Sign in'}
                  </span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </form>
            </>
          )}

          {!externalAuthEnabled && devAuthEnabled && (
            <form onSubmit={handleDevSubmit} className="space-y-3">
              <div>
                <label htmlFor="dev-subject" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                  Email or username
                </label>
                <input
                  id="dev-subject"
                  type="text"
                  value={devSubject}
                  onChange={(event) => setDevSubject(event.target.value)}
                  placeholder="citizen@example.org"
                  className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
                />
              </div>
              <button
                type="submit"
                disabled={loading || !devSubject.trim()}
                className="w-full py-2.5 px-4 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white font-bold text-xs rounded-xl transition-all cursor-pointer"
              >
                {loading ? 'Signing in…' : 'Start demo session'}
              </button>
              <button
                type="button"
                onClick={handleDemoCitizen}
                disabled={loading}
                className="w-full py-2 px-4 border border-neutral-200 hover:border-emerald-400 hover:bg-emerald-50/50 disabled:opacity-50 text-neutral-700 rounded-xl text-xs font-medium transition-all cursor-pointer"
              >
                Use the demo citizen
              </button>
            </form>
          )}

          {externalAuthConfigured() && !externalAuthEnabled && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-[11px] leading-relaxed" role="status">
              This build has account sign-in configured, but the API does not enable it
              (JWT audience/JWKS). Use an operator-issued token below, or ask the operator to
              finish the Supabase configuration in <code>Docs/AUTH.md</code>.
            </div>
          )}

          {authNotice && (
            <div className="p-3 rounded-xl bg-sky-50 border border-sky-200 text-sky-800 text-xs font-medium" role="status">
              {authNotice}
            </div>
          )}

          {error && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-medium" role="alert">
              {error}
            </div>
          )}
          {notice && (
            <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-medium" role="status">
              {notice}
            </div>
          )}

          <form onSubmit={handleTokenSubmit} className="space-y-2 pt-3 border-t border-neutral-100">
            <label htmlFor="reviewer-token" className="block text-[10px] uppercase font-bold text-neutral-500 tracking-wider">
              Reviewer or administrator token
            </label>
            <input
              id="reviewer-token"
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={reviewerToken}
              onChange={(event) => setReviewerToken(event.target.value)}
              placeholder="Paste the token issued by the InfoTrust operator"
              className="w-full px-3.5 py-2.5 rounded-xl border border-neutral-200 text-xs font-mono text-neutral-900 placeholder-neutral-400 focus:outline-none focus:border-neutral-800"
            />
            <button
              type="submit"
              disabled={loading || !reviewerToken.trim()}
              className="w-full py-2.5 px-4 bg-neutral-900 hover:bg-neutral-800 disabled:opacity-50 text-white font-bold text-xs rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5"
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>{loading ? 'Checking token…' : 'Verify token and sign in'}</span>
            </button>
            <p className="text-[10px] text-neutral-500 flex items-start gap-1.5">
              <ShieldCheck className="w-3 h-3 mt-0.5 shrink-0" />
              <span>
                Your identity is confirmed by the server. Roles always come from the token
                {currentUser.subject !== 'anonymous' ? `; signed in as ${displayName}.` : '.'}
              </span>
            </p>
          </form>
        </div>
      </div>
    </div>
  );
};
