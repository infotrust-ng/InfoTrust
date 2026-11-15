import React, { useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { UserRole } from '../../types/api';
import { Shield, ArrowLeft, ArrowRight, UserCheck, ShieldCheck, KeyRound, Sparkles } from 'lucide-react';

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

  return (
    <div className="min-h-[75vh] flex flex-col items-center justify-center px-4 py-8">
      {/* Back button */}
      <div className="w-full max-w-md mb-4">
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs text-neutral-500 hover:text-neutral-900 font-medium transition-colors cursor-pointer"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Search</span>
        </button>
      </div>

      {/* Main Google-style Sign-In Card */}
      <div className="w-full max-w-md bg-white/95 backdrop-blur-md rounded-3xl border border-neutral-200/90 shadow-xl p-8 sm:p-10 space-y-6">
        {/* Brand header */}
        <div className="text-center space-y-3">
          <div className="w-12 h-12 rounded-2xl bg-neutral-900 mx-auto flex items-center justify-center text-white shadow-sm">
            <Shield className="w-6 h-6 text-emerald-400" />
          </div>

          <div className="space-y-1">
            <h1 className="text-2xl font-bold text-neutral-950 tracking-tight">
              Sign In
            </h1>
            <p className="text-xs text-neutral-500 max-w-xs mx-auto leading-relaxed">
              to continue to Electoral Verify Nigeria
            </p>
          </div>

          {intent === 'submit' && (
            <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px] font-medium text-left">
              <Sparkles className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0" />
              <span>Authentication required to submit claims and media evidence.</span>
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
          <div className="space-y-4 pt-2">
            <div className="p-4 rounded-2xl bg-neutral-50 border border-neutral-200 space-y-2">
              <div className="text-[10px] uppercase font-semibold text-neutral-400 tracking-wider">
                Currently Signed In
              </div>
              <div className="font-semibold text-neutral-900 text-sm truncate">
                {currentUser.subject}
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-mono uppercase bg-emerald-100 text-emerald-800 px-2.5 py-0.5 rounded-full font-semibold">
                  Role: {currentUser.role}
                </span>
              </div>
            </div>

            <div className="flex flex-col gap-2 pt-2">
              <button
                onClick={onSuccess}
                className="w-full py-2.5 px-4 bg-neutral-900 hover:bg-neutral-800 text-white font-semibold text-xs rounded-xl flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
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
          /* Sign in role options */
          <div className="space-y-4">
            <div className="space-y-2">
              <div className="text-[11px] font-medium text-neutral-400">
                Choose an account or persona:
              </div>

              {/* Citizen */}
              <button
                onClick={() => handleSelectRole('public_user')}
                disabled={loading}
                className="w-full text-left p-3.5 rounded-2xl border border-neutral-200 hover:border-neutral-400 hover:bg-neutral-50/80 transition-all flex items-center justify-between cursor-pointer group"
              >
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-emerald-50 flex items-center justify-center text-emerald-700 text-xs font-bold">
                    K
                  </div>
                  <div>
                    <div className="text-xs font-semibold text-neutral-900 group-hover:text-black">
                      Citizen Observer
                    </div>
                    <div className="text-[11px] text-neutral-400 font-mono">
                      citizen-kemi@lagos.ng
                    </div>
                  </div>
                </div>
                <span className="text-[10px] font-mono text-neutral-400 bg-neutral-100 px-2 py-0.5 rounded">
                  public_user
                </span>
              </button>

              {/* Reviewer */}
              <button
                onClick={() => handleSelectRole('reviewer')}
                disabled={loading}
                className="w-full text-left p-3.5 rounded-2xl border border-neutral-200 hover:border-neutral-400 hover:bg-neutral-50/80 transition-all flex items-center justify-between cursor-pointer group"
              >
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-cyan-50 flex items-center justify-center text-cyan-700 text-xs font-bold">
                    A
                  </div>
                  <div>
                    <div className="text-xs font-semibold text-neutral-900 group-hover:text-black">
                      Fact Reviewer
                    </div>
                    <div className="text-[11px] text-neutral-400 font-mono">
                      reviewer-amina@elections.ng
                    </div>
                  </div>
                </div>
                <span className="text-[10px] font-mono text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                  reviewer
                </span>
              </button>

              {/* Admin */}
              <button
                onClick={() => handleSelectRole('admin')}
                disabled={loading}
                className="w-full text-left p-3.5 rounded-2xl border border-neutral-200 hover:border-neutral-400 hover:bg-neutral-50/80 transition-all flex items-center justify-between cursor-pointer group"
              >
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-purple-50 flex items-center justify-center text-purple-700 text-xs font-bold">
                    C
                  </div>
                  <div>
                    <div className="text-xs font-semibold text-neutral-900 group-hover:text-black">
                      Electoral Admin
                    </div>
                    <div className="text-[11px] text-neutral-400 font-mono">
                      admin-chidi@inecnigeria.org
                    </div>
                  </div>
                </div>
                <span className="text-[10px] font-mono text-purple-700 bg-purple-50 px-2 py-0.5 rounded border border-purple-200">
                  admin
                </span>
              </button>
            </div>

            {/* Custom login accordion */}
            <details className="text-xs group border-t border-neutral-100 pt-3">
              <summary className="text-neutral-500 hover:text-neutral-900 cursor-pointer font-medium flex items-center justify-between py-1">
                <span>Enter custom account ID</span>
                <span className="text-[10px] text-neutral-400">Expand</span>
              </summary>
              <form onSubmit={handleCustomLogin} className="space-y-3 pt-3">
                <input
                  type="text"
                  value={customSubject}
                  onChange={(e) => setCustomSubject(e.target.value)}
                  placeholder="e.g. monitor@yopmail.com"
                  className="w-full px-3 py-2 rounded-xl border border-neutral-200 text-xs text-neutral-900 focus:outline-none focus:border-neutral-900"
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
                    className="flex-1 py-1.5 px-3 bg-neutral-900 text-white rounded-xl text-xs font-semibold hover:bg-neutral-800 disabled:opacity-50 cursor-pointer"
                  >
                    Generate Token
                  </button>
                </div>
              </form>
            </details>
          </div>
        )}

        {/* Footer info */}
        <div className="pt-2 border-t border-neutral-100 text-center text-[11px] text-neutral-400 font-mono">
          <span>Nonpartisan Verification Infrastructure • Nigeria 2026</span>
        </div>
      </div>
    </div>
  );
};
