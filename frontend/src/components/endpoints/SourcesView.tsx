import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { CrawlMethod, SourceCreate, SourceRead, SourceType } from '../../types/api';
import { Plus, RefreshCw, ExternalLink } from 'lucide-react';

export const SourcesView: React.FC = () => {
  const {
    currentUser,
    switchPersona,
    fetchSources,
    createSourceAction,
    seedSourcesAction,
    patchSourceAction,
    deleteSourceAction,
    crawlSourceAction,
  } = useApi();

  const isAdmin = currentUser.role === 'admin';

  const [activeTab, setActiveTab] = useState<'public' | 'admin'>('public');
  // Falls back to the public list if the admin role is lost (for example on sign-out).
  const isAdminTab = isAdmin && activeTab === 'admin';
  const [sources, setSources] = useState<SourceRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const [showCreateModal, setShowCreateModal] = useState(false);
  const [formName, setFormName] = useState('');
  const [formBaseUrl, setFormBaseUrl] = useState('');
  const [formPublisher, setFormPublisher] = useState('');
  const [formSourceType, setFormSourceType] = useState<SourceType>('official');
  const [formAllowedDomains, setFormAllowedDomains] = useState('');
  const [formCrawlMethod, setFormCrawlMethod] = useState<CrawlMethod>('http');
  const [submittingForm, setSubmittingForm] = useState(false);

  const loadSources = async () => {
    setLoading(true);
    setNotice(null);
    try {
      const data = await fetchSources(isAdminTab);
      setSources(data);
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Failed to load sources' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSources();
  }, [activeTab, currentUser]);

  const handleSeed = async () => {
    setLoading(true);
    try {
      const seeded = await seedSourcesAction();
      setSources(seeded);
      setNotice({ type: 'success', text: `Seeded ${seeded.length} sources.` });
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Seed failed' });
    } finally {
      setLoading(false);
    }
  };

  const handleTriggerCrawl = async (sourceId: string, name: string) => {
    try {
      await crawlSourceAction(sourceId);
      setNotice({ type: 'success', text: `Crawl queued for "${name}".` });
      await loadSources();
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Crawl failed' });
    }
  };

  const handleToggleEnable = async (source: SourceRead) => {
    try {
      const willEnable = !source.is_enabled;
      await patchSourceAction(source.id, {
        is_enabled: willEnable,
        robots_policy_checked_at: willEnable ? new Date().toISOString() : undefined,
        terms_reviewed_at: willEnable ? new Date().toISOString() : undefined,
      });
      await loadSources();
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Update failed' });
    }
  };

  const handleCreateSource = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmittingForm(true);

    const domains = formAllowedDomains
      .split(',')
      .map(d => d.trim().toLowerCase())
      .filter(Boolean);

    if (domains.length === 0) {
      setNotice({ type: 'error', text: 'Allowed domain is required.' });
      setSubmittingForm(false);
      return;
    }

    try {
      const payload: SourceCreate = {
        name: formName,
        base_url: formBaseUrl,
        publisher: formPublisher,
        source_type: formSourceType,
        jurisdiction: 'Nigeria',
        allowed_domains: domains,
        crawl_method: formCrawlMethod,
        rate_limit_per_minute: 10,
        crawl_interval_seconds: 3600,
        priority: 50,
        is_enabled: true,
        robots_policy_checked_at: new Date().toISOString(),
        terms_reviewed_at: new Date().toISOString(),
      };

      await createSourceAction(payload);
      setShowCreateModal(false);
      setFormName('');
      setFormBaseUrl('');
      setFormPublisher('');
      setFormAllowedDomains('');
      await loadSources();
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Creation failed' });
    } finally {
      setSubmittingForm(false);
    }
  };

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Approved Sources</h1>
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Registry of verified official and news sources.
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-center">
          {isAdmin && (
          <div className="flex items-center bg-neutral-100 p-0.5 rounded-lg text-xs font-medium border border-neutral-200">
            <button
              onClick={() => setActiveTab('public')}
              className={`px-3 py-1 rounded-md transition-all cursor-pointer ${
                activeTab === 'public' ? 'bg-white text-neutral-900 font-semibold shadow-xs' : 'text-neutral-500'
              }`}
            >
              Public
            </button>
            <button
              onClick={() => setActiveTab('admin')}
              className={`px-3 py-1 rounded-md transition-all cursor-pointer ${
                activeTab === 'admin' ? 'bg-neutral-900 text-white font-semibold' : 'text-neutral-500'
              }`}
            >
              Admin
            </button>
          </div>
          )}
        </div>
      </div>

      {isAdminTab && (
        <div className="p-3.5 bg-neutral-900 text-white rounded-xl flex items-center justify-between text-xs">
          <span>Manage source domains, crawl schedules, and triggers.</span>
          <div className="flex items-center gap-2">
            <button
              onClick={handleSeed}
              disabled={loading || !isAdmin}
              className="px-2.5 py-1 bg-neutral-800 hover:bg-neutral-700 rounded-lg font-medium cursor-pointer"
            >
              Seed Sources
            </button>
            <button
              onClick={() => setShowCreateModal(true)}
              disabled={!isAdmin}
              className="px-2.5 py-1 bg-white text-neutral-950 font-semibold rounded-lg cursor-pointer"
            >
              Add Source
            </button>
          </div>
        </div>
      )}

      {notice && (
        <div
          className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
            notice.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-red-50 border-red-200 text-red-900'
          }`}
        >
          <span>{notice.text}</span>
          <button onClick={() => setNotice(null)} className="font-bold cursor-pointer">
            &times;
          </button>
        </div>
      )}

      {/* Grid */}
      {loading ? (
        <div className="py-8 text-center text-xs text-neutral-500">Loading sources...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {sources.map(s => (
            <div
              key={s.id}
              className="bg-white rounded-xl border border-neutral-200 p-4 space-y-2.5 text-xs shadow-xs"
            >
              <div className="flex items-center justify-between">
                <span className="text-[10px] uppercase font-semibold text-neutral-500">
                  {s.source_type}
                </span>
                <span className="flex items-center gap-1.5 text-[11px] font-medium text-neutral-600">
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${s.is_enabled ? 'bg-emerald-600' : 'bg-red-600'}`}
                  />
                  <span>{s.is_enabled ? 'Active' : 'Disabled'}</span>
                </span>
              </div>

              <div>
                <h3 className="font-semibold text-neutral-950 leading-snug">{s.name}</h3>
                <p className="text-neutral-500 text-[11px]">{s.publisher}</p>
              </div>

              <a
                href={s.base_url}
                target="_blank"
                rel="noreferrer"
                className="text-neutral-500 hover:text-neutral-950 flex items-center gap-1 font-mono text-[11px] truncate"
              >
                <span className="truncate">{s.base_url}</span>
                <ExternalLink className="w-3 h-3 flex-shrink-0" />
              </a>

              {isAdminTab && (
                <div className="pt-2 border-t border-neutral-100 flex items-center gap-2">
                  <button
                    onClick={() => handleTriggerCrawl(s.id, s.name)}
                    disabled={!s.is_enabled || !isAdmin}
                    className="flex-1 py-1 px-2 bg-neutral-900 hover:bg-neutral-800 disabled:opacity-40 text-white rounded-md text-[11px] font-medium cursor-pointer"
                  >
                    Crawl
                  </button>
                  <button
                    onClick={() => handleToggleEnable(s)}
                    disabled={!isAdmin}
                    className="py-1 px-2 border border-neutral-200 hover:bg-neutral-50 rounded-md text-[11px] font-medium cursor-pointer"
                  >
                    {s.is_enabled ? 'Disable' : 'Enable'}
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 space-y-3 shadow-lg border border-neutral-200 text-xs">
            <h3 className="font-semibold text-neutral-900">Add Source</h3>
            <form onSubmit={handleCreateSource} className="space-y-3">
              <input
                type="text"
                placeholder="Name..."
                value={formName}
                onChange={e => setFormName(e.target.value)}
                className="w-full p-2 border rounded-lg"
                required
              />
              <input
                type="text"
                placeholder="Publisher..."
                value={formPublisher}
                onChange={e => setFormPublisher(e.target.value)}
                className="w-full p-2 border rounded-lg"
                required
              />
              <input
                type="url"
                placeholder="Base URL..."
                value={formBaseUrl}
                onChange={e => setFormBaseUrl(e.target.value)}
                className="w-full p-2 border rounded-lg font-mono text-xs"
                required
              />
              <input
                type="text"
                placeholder="Allowed domains (comma separated)..."
                value={formAllowedDomains}
                onChange={e => setFormAllowedDomains(e.target.value)}
                className="w-full p-2 border rounded-lg font-mono text-xs"
                required
              />
              <div className="flex justify-end gap-2 pt-2 border-t border-neutral-100">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-3 py-1.5 border rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingForm}
                  className="px-3 py-1.5 bg-neutral-900 text-white font-semibold rounded-lg"
                >
                  Save
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
