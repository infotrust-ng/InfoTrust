import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { NotificationHistoryItem, NotificationPreferenceInput } from '../../types/api';
import { EndpointPill } from '../common/EndpointPill';
import { RefreshCw, ExternalLink, Trash2, Plus } from 'lucide-react';

interface NotificationsViewProps {
  onSelectReport: (reportId: string) => void;
}

export const NotificationsView: React.FC<NotificationsViewProps> = ({ onSelectReport }) => {
  const { fetchNotifications, updatePreferencesAction, currentUser } = useApi();

  const [activeTab, setActiveTab] = useState<'history' | 'preferences'>('history');
  const [notifications, setNotifications] = useState<NotificationHistoryItem[]>([]);
  const [preferences, setPreferences] = useState<NotificationPreferenceInput[]>([
    { topic: 'INEC Guidelines & Timetable', location_scope: 'National', enabled: true },
    { topic: 'BVAS & Accreditation Technology', location_scope: 'National', enabled: true },
    { topic: 'Polling Unit Security & Safety Alerts', location_scope: 'Lagos', enabled: true },
    { topic: 'Results Collation Verification', location_scope: 'Rivers', enabled: false },
  ]);

  const [loading, setLoading] = useState(false);
  const [savingPrefs, setSavingPrefs] = useState(false);
  const [notice, setNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const [newTopic, setNewTopic] = useState('');
  const [newLocation, setNewLocation] = useState('');

  const loadNotifications = async () => {
    setLoading(true);
    try {
      const items = await fetchNotifications(50);
      setNotifications(items);
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Failed to load notifications' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadNotifications();
  }, [currentUser]);

  const handleTogglePreference = (index: number) => {
    setPreferences(prev =>
      prev.map((p, i) => (i === index ? { ...p, enabled: !p.enabled } : p))
    );
  };

  const handleRemovePreference = (index: number) => {
    setPreferences(prev => prev.filter((_, i) => i !== index));
  };

  const handleAddPreference = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTopic.trim()) return;

    setPreferences(prev => [
      ...prev,
      {
        topic: newTopic.trim(),
        location_scope: newLocation.trim() || null,
        enabled: true,
      },
    ]);
    setNewTopic('');
    setNewLocation('');
  };

  const handleSavePreferences = async () => {
    setSavingPrefs(true);
    setNotice(null);
    try {
      await updatePreferencesAction(preferences);
      setNotice({ type: 'success', text: 'Preferences saved.' });
    } catch (err: any) {
      setNotice({ type: 'error', text: err.message || 'Failed to save' });
    } finally {
      setSavingPrefs(false);
    }
  };

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Notifications</h1>
            <EndpointPill method="GET" endpoint="/api/v1/notifications" />
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            In-app alerts and delivery records.
          </p>
        </div>

        <div className="flex items-center bg-neutral-100 p-0.5 rounded-lg text-xs font-medium border border-neutral-200">
          <button
            onClick={() => setActiveTab('history')}
            className={`px-3 py-1 rounded-md transition-all cursor-pointer ${
              activeTab === 'history' ? 'bg-white text-neutral-900 font-semibold shadow-xs' : 'text-neutral-500'
            }`}
          >
            History ({notifications.length})
          </button>
          <button
            onClick={() => setActiveTab('preferences')}
            className={`px-3 py-1 rounded-md transition-all cursor-pointer ${
              activeTab === 'preferences' ? 'bg-neutral-900 text-white font-semibold' : 'text-neutral-500'
            }`}
          >
            Preferences
          </button>
        </div>
      </div>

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

      {/* History */}
      {activeTab === 'history' && (
        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-3">
          <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
            <span className="text-xs font-semibold text-neutral-900">Delivered Alerts</span>
            <button
              onClick={loadNotifications}
              disabled={loading}
              className="text-xs text-neutral-500 hover:text-neutral-900 flex items-center gap-1 cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
          </div>

          {loading ? (
            <div className="py-8 text-center text-xs text-neutral-400">Loading alerts...</div>
          ) : notifications.length === 0 ? (
            <div className="py-8 text-center text-xs text-neutral-400">No alerts delivered.</div>
          ) : (
            <div className="space-y-2">
              {notifications.map(item => (
                <div
                  key={item.id}
                  className="p-3 rounded-xl border border-neutral-200 bg-neutral-50/50 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="space-y-0.5">
                    <div className="font-semibold text-neutral-900 flex items-center gap-1.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-600" />
                      <span>Verified Report Published</span>
                    </div>
                    <div className="text-[11px] font-mono text-neutral-400">
                      ID: {item.report_id}
                    </div>
                  </div>

                  <button
                    onClick={() => onSelectReport(item.report_id)}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-lg border border-neutral-200 hover:bg-white text-neutral-700 text-xs font-medium transition-colors cursor-pointer"
                  >
                    <span>View</span>
                    <ExternalLink className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Preferences */}
      {activeTab === 'preferences' && (
        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
            <span className="text-xs font-semibold text-neutral-900">Subscription Topics</span>
            <button
              onClick={handleSavePreferences}
              disabled={savingPrefs}
              className="px-3 py-1 bg-neutral-900 hover:bg-neutral-800 text-white font-semibold text-xs rounded-lg cursor-pointer"
            >
              {savingPrefs ? 'Saving...' : 'Save'}
            </button>
          </div>

          <div className="space-y-2">
            {preferences.map((pref, idx) => (
              <div
                key={idx}
                className="p-3 rounded-xl border border-neutral-200 flex items-center justify-between gap-3 text-xs"
              >
                <div>
                  <div className="font-semibold text-neutral-900">{pref.topic}</div>
                  <div className="text-[11px] text-neutral-500">
                    Region: {pref.location_scope || 'National'}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleTogglePreference(idx)}
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium transition-colors cursor-pointer ${
                      pref.enabled
                        ? 'bg-neutral-900 text-white'
                        : 'bg-neutral-100 text-neutral-500'
                    }`}
                  >
                    {pref.enabled ? 'On' : 'Off'}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleRemovePreference(idx)}
                    className="text-neutral-400 hover:text-red-600 p-1 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <form onSubmit={handleAddPreference} className="flex gap-2 pt-2">
            <input
              type="text"
              placeholder="Topic..."
              value={newTopic}
              onChange={e => setNewTopic(e.target.value)}
              className="flex-1 px-3 py-1.5 text-xs border rounded-lg"
              required
            />
            <input
              type="text"
              placeholder="Region..."
              value={newLocation}
              onChange={e => setNewLocation(e.target.value)}
              className="w-32 px-3 py-1.5 text-xs border rounded-lg"
            />
            <button
              type="submit"
              className="px-3 py-1.5 bg-neutral-900 text-white rounded-lg text-xs font-medium cursor-pointer"
            >
              Add
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
