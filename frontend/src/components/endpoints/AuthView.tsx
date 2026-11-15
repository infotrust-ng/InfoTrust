import React, { useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { UserRole } from '../../types/api';
import { EndpointPill } from '../common/EndpointPill';
import { Copy, Check, LogOut } from 'lucide-react';

export const AuthView: React.FC = () => {
  const {
    currentUser,
    token,
    loginDev,
    setCustomToken,
    logout,
    switchPersona,
  } = useApi();

  const [devSubject, setDevSubject] = useState('citizen-kemi@lagos.ng');
  const [devRole, setDevRole] = useState<UserRole>('public_user');
  const [customJwt, setCustomJwt] = useState('');
  const [customSubject, setCustomSubject] = useState('lead-reviewer@elections.ng');
  const [customRole, setCustomRole] = useState<UserRole>('reviewer');

  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [copiedToken, setCopiedToken] = useState(false);

  const handleRequestDevToken = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setMessage(null);
    try {
      await loginDev(devSubject, devRole);
      setMessage({ type: 'success', text: `Token generated for ${devSubject}.` });
    } catch (err: any) {
      setMessage({ type: 'error', text: err.message || 'Request failed' });
    } finally {
      setLoading(false);
    }
  };

  const handleApplyCustomToken = (e: React.FormEvent) => {
    e.preventDefault();
    if (!customJwt.trim()) return;
    setCustomToken(customJwt.trim(), customSubject, customRole);
    setMessage({ type: 'success', text: 'Custom token applied.' });
  };

  const handleCopy = () => {
    if (!token) return;
    navigator.clipboard.writeText(token);
    setCopiedToken(true);
    setTimeout(() => setCopiedToken(false), 1500);
  };

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Authentication</h1>
            <EndpointPill method="POST" endpoint="/api/v1/auth/dev-token" />
            <EndpointPill method="GET" endpoint="/api/v1/auth/me" />
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            JSON Web Tokens and RBAC session credentials.
          </p>
        </div>

        {token && (
          <button
            onClick={logout}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-neutral-200 hover:bg-neutral-100 text-neutral-700 cursor-pointer self-start sm:self-center transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign Out</span>
          </button>
        )}
      </div>

      {message && (
        <div
          className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
            message.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-red-50 border-red-200 text-red-900'
          }`}
        >
          <span>{message.text}</span>
          <button onClick={() => setMessage(null)} className="font-bold cursor-pointer">
            &times;
          </button>
        </div>
      )}

      {/* Identity Card */}
      <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
          <span className="text-xs font-semibold text-neutral-900">Current Session</span>
          <span className="text-[11px] font-mono text-neutral-500 uppercase px-2 py-0.5 bg-neutral-100 rounded-full">
            {currentUser.role}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs">
          <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100">
            <span className="text-[10px] text-neutral-400 font-semibold uppercase">Subject</span>
            <div className="font-semibold text-neutral-900 truncate mt-0.5">{currentUser.subject}</div>
          </div>
          <div className="p-3 bg-neutral-50 rounded-xl border border-neutral-100">
            <span className="text-[10px] text-neutral-400 font-semibold uppercase">Audience</span>
            <div className="font-mono text-neutral-700 mt-0.5">election-api</div>
          </div>
        </div>

        {token && (
          <div className="space-y-1 text-xs">
            <div className="flex items-center justify-between text-[11px] text-neutral-500">
              <span>Bearer Token:</span>
              <button
                onClick={handleCopy}
                className="text-neutral-900 font-medium hover:underline flex items-center gap-1 cursor-pointer"
              >
                {copiedToken ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
                <span>{copiedToken ? 'Copied' : 'Copy'}</span>
              </button>
            </div>
            <div className="p-2.5 bg-neutral-950 text-neutral-300 font-mono text-[11px] rounded-xl break-all">
              {token}
            </div>
          </div>
        )}

        <div className="pt-2 border-t border-neutral-100 space-y-2">
          <span className="text-[10px] font-semibold text-neutral-400 uppercase">Test Personas</span>
          <div className="grid grid-cols-3 gap-2">
            {[
              { label: 'Citizen', role: 'public_user' as UserRole },
              { label: 'Reviewer', role: 'reviewer' as UserRole },
              { label: 'Admin', role: 'admin' as UserRole },
            ].map(p => (
              <button
                key={p.role}
                onClick={() => switchPersona(p.role)}
                className={`py-1.5 px-2 rounded-lg border text-xs font-medium transition-colors cursor-pointer ${
                  currentUser.role === p.role
                    ? 'border-neutral-900 bg-neutral-900 text-white font-semibold'
                    : 'border-neutral-200 hover:bg-neutral-50 text-neutral-700'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Inputs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-3">
          <h3 className="text-xs font-semibold text-neutral-900">Request Dev Token</h3>
          <form onSubmit={handleRequestDevToken} className="space-y-2.5 text-xs">
            <input
              type="text"
              value={devSubject}
              onChange={e => setDevSubject(e.target.value)}
              placeholder="Subject..."
              className="w-full p-2 border rounded-lg"
              required
            />
            <select
              value={devRole}
              onChange={e => setDevRole(e.target.value as UserRole)}
              className="w-full p-2 border rounded-lg"
            >
              <option value="public_user">public_user</option>
              <option value="reviewer">reviewer</option>
              <option value="admin">admin</option>
            </select>
            <button
              type="submit"
              disabled={loading}
              className="w-full py-1.5 bg-neutral-900 text-white font-semibold rounded-lg cursor-pointer"
            >
              {loading ? 'Requesting...' : 'Generate'}
            </button>
          </form>
        </div>

        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-3">
          <h3 className="text-xs font-semibold text-neutral-900">Apply Custom Token</h3>
          <form onSubmit={handleApplyCustomToken} className="space-y-2.5 text-xs">
            <textarea
              rows={2}
              value={customJwt}
              onChange={e => setCustomJwt(e.target.value)}
              placeholder="Paste JWT..."
              className="w-full p-2 border rounded-lg font-mono text-[11px]"
              required
            />
            <button
              type="submit"
              className="w-full py-1.5 bg-neutral-900 text-white font-semibold rounded-lg cursor-pointer"
            >
              Apply Token
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
