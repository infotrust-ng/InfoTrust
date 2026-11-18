import React, { useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { UserRole } from '../../types/api';
import {
  Shield,
  ArrowLeft,
  ArrowRight,
  UserCheck,
  ShieldCheck,
  KeyRound,
  Sparkles,
  UserPlus,
  LogIn,
  CheckCircle2,
  Lock,
  Globe,
  MapPin,
} from 'lucide-react';

interface AuthPageViewProps {
  onBack: () => void;
  onSuccess: () => void;
  intent?: 'submit' | 'general';
}

export const AuthPageView: React.FC<AuthPageViewProps> = ({
  onBack,
  onSuccess,
  intent = 'general',
}) => {
  const { currentUser, switchPersona, loginDev, logout } = useApi();
  const [authMode, setAuthMode] = useState<'signin' | 'register'>('signin');

  // Register Form State
  const [registerName, setRegisterName] = useState('');
  const [registerEmail, setRegisterEmail] = useState('');
  const [registerState, setRegisterState] = useState('Lagos');
  const [registerRole, setRegisterRole] = useState<UserRole>('public_user');

  // Custom Sign-in State
  const [customSubject, setCustomSubject] = useState('');
  const [customRole, setCustomRole] = useState<UserRole>('public_user');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSelectRole = async (role: UserRole) => {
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

  const handleCustomLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customSubject.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await loginDev(customSubject.trim(), customRole);
      onSuccess();
    } catch (err: any) {
      setError(err.message || 'Failed to authenticate');
    } finally {
      setLoading(false);
    }
  };

  const handleRegisterSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const identifier = registerEmail.trim() || `${registerName.trim().toLowerCase().replace(/\s+/g, '.') || 'observer'}@${registerState.toLowerCase().replace(/\s+/g, '')}.ng`;
    setLoading(true);
    setError(null);
    try {
      await loginDev(identifier, registerRole);
      onSuccess();
    } catch (err: any) {
      setError(err.message || 'Registration failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-[80vh] flex flex-col items-center justify-center px-4 py-8">
      {/* Back button */}
      <div className="w-full max-w-md mb-4 flex items-center justify-between">
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs text-neutral-500 hover:text-emerald-700 font-medium transition-colors cursor-pointer"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Search</span>
        </button>

        <span className="text-[11px] font-mono text-neutral-400">
          ElectoralVerify · Auth
        </span>
      </div>

      {/* Main Authentic Auth Card */}
      <div className="w-full max-w-md bg-white/95 backdrop-blur-md rounded-3xl border border-neutral-200/90 shadow-xl p-7 sm:p-9 space-y-6">
        {/* Brand Header */}
        <div className="text-center space-y-2.5">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-emerald-600 to-teal-500 mx-auto flex items-center justify-center text-white shadow-lg shadow-emerald-500/15">
            <ShieldCheck className="w-6 h-6 text-white" />
          </div>

          <div className="space-y-1">
            <h1 className="text-2xl font-bold text-neutral-950 tracking-tight">
              {currentUser.subject !== 'anonymous'
                ? 'Active Observer Session'
                : authMode === 'signin'
                ? 'Sign In to Electoral Verify'
                : 'Register as Observer'}
            </h1>
            <p className="text-xs text-neutral-500">
              {currentUser.subject !== 'anonymous'
                ? 'Manage your electoral verification credentials'
                : 'Cryptographic session attribution for claims and evidence'}
            </p>
          </div>

          {intent === 'submit' && currentUser.subject === 'anonymous' && (
            <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-[11px] font-medium text-left">
              <Sparkles className="w-4 h-4 text-emerald-600 flex-shrink-0" />
              <span>Sign in or register to submit a claim and track verification pipeline results.</span>
            </div>
          )}
        </div>

        {error && (
          <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs">
            {error}
          </div>
        )}

        {/* If already authenticated */}
        {currentUser.subject !== 'anonymous' ? (
          <div className="space-y-4 pt-1">
            <div className="p-4 rounded-2xl bg-neutral-50 border border-neutral-200 space-y-2">
              <div className="text-[10px] uppercase font-semibold text-neutral-400 tracking-wider">
                Current Active Session
              </div>
              <div className="font-semibold text-neutral-900 text-sm truncate">
                {currentUser.subject}
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-mono uppercase bg-emerald-100 text-emerald-800 px-2.5 py-0.5 rounded-full font-semibold">
                  Role: {currentUser.role}
                </span>
                <span className="text-[10px] text-emerald-700 flex items-center gap-1 font-medium">
                  <CheckCircle2 className="w-3 h-3" /> Ready
                </span>
              </div>
            </div>

            <div className="flex flex-col gap-2 pt-2">
              <button
                onClick={onSuccess}
                className="w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs rounded-xl flex items-center justify-center gap-1.5 transition-colors cursor-pointer shadow-xs"
              >
                <span>Continue to {intent === 'submit' ? 'Submit Claim' : 'Platform'}</span>
                <ArrowRight className="w-4 h-4" />
              </button>
              <button
                onClick={() => logout()}
                className="w-full py-2 px-4 border border-neutral-200 hover:bg-neutral-50 text-red-600 font-semibold text-xs rounded-xl transition-colors cursor-pointer"
              >
                Sign Out
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-5">
            {/* Mode Switcher: Sign In vs Register (Accessible Tablist) */}
            <div role="tablist" aria-label="Authentication modes" className="grid grid-cols-2 p-1 bg-neutral-100 rounded-2xl text-xs font-semibold">
              <button
                type="button"
                role="tab"
                id="tab-signin"
                aria-selected={authMode === 'signin'}
                aria-controls="panel-signin"
                onClick={() => {
                  setAuthMode('signin');
                  setError(null);
                }}
                className={`py-2 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 focus-visible:ring-2 ${
                  authMode === 'signin'
                    ? 'bg-white text-neutral-950 shadow-2xs font-bold'
                    : 'text-neutral-500 hover:text-neutral-900'
                }`}
              >
                <LogIn className="w-3.5 h-3.5" />
                <span>Sign In</span>
              </button>

              <button
                type="button"
                role="tab"
                id="tab-register"
                aria-selected={authMode === 'register'}
                aria-controls="panel-register"
                onClick={() => {
                  setAuthMode('register');
                  setError(null);
                }}
                className={`py-2 rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1.5 focus-visible:ring-2 ${
                  authMode === 'register'
                    ? 'bg-white text-neutral-950 shadow-2xs font-bold'
                    : 'text-neutral-500 hover:text-neutral-900'
                }`}
              >
                <UserPlus className="w-3.5 h-3.5" />
                <span>Register Observer</span>
              </button>
            </div>

            {authMode === 'signin' ? (
              /* ================= SIGN IN TAB ================= */
              <div id="panel-signin" role="tabpanel" aria-labelledby="tab-signin" className="space-y-4">
                <div className="space-y-2">
                  <div className="text-[11px] font-medium text-neutral-400">
                    Quick-access verified personas:
                  </div>

                  {/* Citizen Observer */}
                  <button
                    onClick={() => handleSelectRole('public_user')}
                    disabled={loading}
                    className="w-full text-left p-3.5 rounded-2xl border border-neutral-200 hover:border-emerald-400 hover:bg-emerald-50/40 transition-all flex items-center justify-between cursor-pointer group"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-emerald-100 flex items-center justify-center text-emerald-800 text-xs font-bold">
                        K
                      </div>
                      <div>
                        <div className="text-xs font-semibold text-neutral-900 group-hover:text-emerald-950">
                          Citizen Observer (Kemi)
                        </div>
                        <div className="text-[11px] text-neutral-400 font-mono">
                          citizen-kemi@lagos.ng
                        </div>
                      </div>
                    </div>
                    <span className="text-[10px] font-mono text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                      public_user
                    </span>
                  </button>

                  {/* Fact Reviewer */}
                  <button
                    onClick={() => handleSelectRole('reviewer')}
                    disabled={loading}
                    className="w-full text-left p-3.5 rounded-2xl border border-neutral-200 hover:border-teal-400 hover:bg-teal-50/40 transition-all flex items-center justify-between cursor-pointer group"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-teal-100 flex items-center justify-center text-teal-800 text-xs font-bold">
                        A
                      </div>
                      <div>
                        <div className="text-xs font-semibold text-neutral-900 group-hover:text-teal-950">
                          Fact Reviewer (Amina)
                        </div>
                        <div className="text-[11px] text-neutral-400 font-mono">
                          reviewer-amina@elections.ng
                        </div>
                      </div>
                    </div>
                    <span className="text-[10px] font-mono text-teal-800 bg-teal-50 px-2 py-0.5 rounded border border-teal-200">
                      reviewer
                    </span>
                  </button>

                  {/* Electoral Admin */}
                  <button
                    onClick={() => handleSelectRole('admin')}
                    disabled={loading}
                    className="w-full text-left p-3.5 rounded-2xl border border-neutral-200 hover:border-cyan-400 hover:bg-cyan-50/40 transition-all flex items-center justify-between cursor-pointer group"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-cyan-100 flex items-center justify-center text-cyan-800 text-xs font-bold">
                        C
                      </div>
                      <div>
                        <div className="text-xs font-semibold text-neutral-900 group-hover:text-cyan-950">
                          Electoral Admin (Chidi)
                        </div>
                        <div className="text-[11px] text-neutral-400 font-mono">
                          admin-chidi@inecnigeria.org
                        </div>
                      </div>
                    </div>
                    <span className="text-[10px] font-mono text-cyan-800 bg-cyan-50 px-2 py-0.5 rounded border border-cyan-200">
                      admin
                    </span>
                  </button>
                </div>

                {/* Custom Token Accordion */}
                <details className="text-xs group border-t border-neutral-100 pt-3">
                  <summary className="text-neutral-500 hover:text-emerald-700 cursor-pointer font-medium flex items-center justify-between py-1">
                    <span className="flex items-center gap-1.5">
                      <KeyRound className="w-3.5 h-3.5 text-neutral-400" />
                      <span>Custom Account / JWT Token</span>
                    </span>
                    <span className="text-[10px] text-neutral-400">Expand</span>
                  </summary>
                  <form onSubmit={handleCustomLogin} className="space-y-3 pt-3">
                    <input
                      type="text"
                      value={customSubject}
                      onChange={(e) => setCustomSubject(e.target.value)}
                      placeholder="e.g. monitor@yopmail.com"
                      className="w-full px-3 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-900 focus:outline-none focus:border-emerald-600"
                    />
                    <div className="flex items-center gap-2">
                      <select
                        value={customRole}
                        onChange={(e) => setCustomRole(e.target.value as UserRole)}
                        className="px-2.5 py-1.5 rounded-xl border border-neutral-200 text-xs text-neutral-700 bg-white"
                      >
                        <option value="public_user">public_user</option>
                        <option value="reviewer">reviewer</option>
                        <option value="admin">admin</option>
                      </select>
                      <button
                        type="submit"
                        disabled={loading || !customSubject.trim()}
                        className="flex-1 py-1.5 px-3 bg-emerald-600 text-white rounded-xl text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
                      >
                        Generate Token
                      </button>
                    </div>
                  </form>
                </details>
              </div>
            ) : (
              /* ================= REGISTER OBSERVER TAB ================= */
              <div id="panel-register" role="tabpanel" aria-labelledby="tab-register">
                <form onSubmit={handleRegisterSubmit} className="space-y-3.5 text-xs">
                  <div>
                    <label htmlFor="reg-name" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                      Observer Name or Alias
                    </label>
                    <input
                      id="reg-name"
                      type="text"
                      required
                      autoComplete="name"
                      value={registerName}
                      onChange={(e) => setRegisterName(e.target.value)}
                      placeholder="e.g. Adebayo Johnson"
                      className="w-full px-3 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-900 focus:outline-none focus:border-emerald-600 focus-visible:ring-2"
                    />
                  </div>

                  <div>
                    <label htmlFor="reg-email" className="block text-[11px] font-semibold text-neutral-700 mb-1">
                      Observer Email or Contact
                    </label>
                    <input
                      id="reg-email"
                      type="email"
                      autoComplete="email"
                      value={registerEmail}
                      onChange={(e) => setRegisterEmail(e.target.value)}
                      placeholder="e.g. adebayo@observer.ng"
                      className="w-full px-3 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-900 focus:outline-none focus:border-emerald-600 focus-visible:ring-2"
                    />
                  </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                      State / Ward
                    </label>
                    <select
                      value={registerState}
                      onChange={(e) => setRegisterState(e.target.value)}
                      className="w-full px-2.5 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-800 bg-white"
                    >
                      <option value="Lagos">Lagos</option>
                      <option value="Kano">Kano</option>
                      <option value="Rivers">Rivers</option>
                      <option value="Abuja FCT">Abuja FCT</option>
                      <option value="Edo">Edo</option>
                      <option value="Ondo">Ondo</option>
                      <option value="Kaduna">Kaduna</option>
                      <option value="Anambra">Anambra</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-neutral-700 mb-1">
                      Observer Tier
                    </label>
                    <select
                      value={registerRole}
                      onChange={(e) => setRegisterRole(e.target.value as UserRole)}
                      className="w-full px-2.5 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-800 bg-white"
                    >
                      <option value="public_user">Citizen Observer</option>
                      <option value="reviewer">Media Reviewer</option>
                    </select>
                  </div>
                </div>

                <p className="text-[11px] text-neutral-400 pt-1 leading-relaxed">
                  By registering, your submitted claims and evidence will receive an authenticated cryptographic signature for audit tracing on Arbitrum Sepolia.
                </p>

                <button
                  type="submit"
                  disabled={loading || !registerName.trim()}
                  className="w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs rounded-xl flex items-center justify-center gap-1.5 transition-colors cursor-pointer shadow-xs disabled:opacity-50 mt-2"
                >
                  <UserCheck className="w-4 h-4" />
                  <span>Register & Activate Session</span>
                </button>
              </form>
            </div>
            )}
          </div>
        )}

        {/* Security & Attribution Notice */}
        <div className="pt-2 border-t border-neutral-100 flex items-center justify-center gap-2 text-[11px] text-neutral-400 select-none">
          <Lock className="w-3 h-3 text-emerald-600" />
          <span>Nonpartisan · RFC 8785 Cryptographic Proofs</span>
        </div>
      </div>
    </div>
  );
};
