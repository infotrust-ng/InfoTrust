import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import { EndpointPill } from '../common/EndpointPill';
import { CodeBlock } from '../common/CodeBlock';
import { Search, RefreshCw, ChevronRight, WifiOff, ExternalLink } from 'lucide-react';

interface FeedViewProps {
  onSelectReport: (reportId: string) => void;
}

export const FeedView: React.FC<FeedViewProps> = ({ onSelectReport }) => {
  const { fetchFeed, isOnline } = useApi();
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [topicFilter, setTopicFilter] = useState('');
  const [locationFilter, setLocationFilter] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [rawResponse, setRawResponse] = useState<any>(null);
  const [showJson, setShowJson] = useState(false);

  const loadFeed = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchFeed({
        topic: topicFilter || undefined,
        location: locationFilter || undefined,
      });
      setReports(res.items);
      setRawResponse(res);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch feed');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadFeed();
  }, [topicFilter, locationFilter]);

  const displayedReports = reports.filter(r => {
    if (!searchQuery) return true;
    const q = searchQuery.toLowerCase();
    return (
      r.claim.toLowerCase().includes(q) ||
      r.summary.toLowerCase().includes(q) ||
      r.label.toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6 w-full">
      {/* Top Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Verified Feed</h1>
            <EndpointPill method="GET" endpoint="/api/v1/feed" />
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Public verification updates and early warnings.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowJson(!showJson)}
            className="text-xs text-neutral-600 hover:text-neutral-900 transition-colors cursor-pointer px-2 py-1"
          >
            {showJson ? 'Hide JSON' : 'JSON'}
          </button>
          <button
            onClick={loadFeed}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-neutral-900 hover:bg-neutral-800 text-white transition-colors cursor-pointer"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {!isOnline && (
        <div className="bg-neutral-100 border border-neutral-200 rounded-xl p-3 flex items-center gap-2.5 text-neutral-800 text-xs">
          <WifiOff className="w-4 h-4 text-neutral-500 flex-shrink-0" />
          <span>Offline mode active. Displaying cached reports from local storage.</span>
        </div>
      )}

      {/* Filter and Search Bar */}
      <div className="bg-white p-3.5 rounded-xl border border-neutral-200 shadow-xs space-y-2.5">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-neutral-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search reports..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 text-xs border border-neutral-200 rounded-lg focus:outline-none focus:border-neutral-900 bg-neutral-50/50"
            />
          </div>

          <select
            value={topicFilter}
            onChange={e => setTopicFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs border border-neutral-200 rounded-lg focus:outline-none focus:border-neutral-900 bg-neutral-50/50 text-neutral-700"
          >
            <option value="">All Topics</option>
            <option value="elections">Election Schedule</option>
            <option value="accreditation">BVAS & Accreditation</option>
            <option value="pvc">PVC Collection</option>
            <option value="security">Security</option>
          </select>

          <select
            value={locationFilter}
            onChange={e => setLocationFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs border border-neutral-200 rounded-lg focus:outline-none focus:border-neutral-900 bg-neutral-50/50 text-neutral-700"
          >
            <option value="">All Regions</option>
            <option value="Lagos">Lagos</option>
            <option value="Kano">Kano</option>
            <option value="Rivers">Rivers</option>
            <option value="Edo">Edo</option>
            <option value="Ondo">Ondo</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 pt-1 text-xs">
          {['INEC Circulars', 'BVAS', 'Postponement Rumors', 'PVC Deadlines'].map(tag => (
            <button
              key={tag}
              onClick={() => setSearchQuery(tag === searchQuery ? '' : tag)}
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium border transition-colors cursor-pointer ${
                searchQuery === tag
                  ? 'bg-neutral-900 text-white border-neutral-900'
                  : 'bg-white text-neutral-600 border-neutral-200 hover:border-neutral-300'
              }`}
            >
              {tag}
            </button>
          ))}
        </div>
      </div>

      {showJson && rawResponse && (
        <CodeBlock code={JSON.stringify(rawResponse, null, 2)} title="GET /api/v1/feed" />
      )}

      {/* Feed List */}
      {loading ? (
        <div className="text-center py-12 text-xs text-neutral-400">
          <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-neutral-500" />
          Loading reports...
        </div>
      ) : error ? (
        <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-red-800 text-xs">
          {error}
        </div>
      ) : displayedReports.length === 0 ? (
        <div className="text-center py-12 bg-white rounded-xl border border-neutral-200 text-xs text-neutral-400">
          No reports match your filters.
        </div>
      ) : (
        <div className="space-y-3">
          {displayedReports.map(report => (
            <div
              key={report.report_id}
              className="bg-white rounded-xl border border-neutral-200 hover:border-neutral-300 shadow-xs p-4 sm:p-5 transition-all space-y-3"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1.5 flex-1">
                  <div className="flex items-center gap-2">
                    <LabelBadge label={report.label} size="sm" />
                    <span className="text-[11px] font-mono text-neutral-400">
                      v{report.version}
                    </span>
                  </div>
                  <h2 className="text-sm sm:text-base font-semibold text-neutral-950 leading-snug">
                    "{report.claim}"
                  </h2>
                </div>

                <button
                  onClick={() => onSelectReport(report.report_id)}
                  className="flex items-center gap-1 text-xs font-semibold text-neutral-600 hover:text-neutral-950 px-2.5 py-1.5 rounded-lg border border-neutral-200 hover:bg-neutral-50 transition-colors cursor-pointer"
                >
                  <span>Details</span>
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>

              <p className="text-xs text-neutral-700 leading-relaxed">
                {report.summary}
              </p>

              {report.evidence && report.evidence.length > 0 && (
                <div className="space-y-1.5 pt-1">
                  <div className="text-[10px] font-semibold text-neutral-400 uppercase tracking-wider">
                    Evidence ({report.evidence.length})
                  </div>
                  <div className="space-y-1">
                    {report.evidence.map((item, idx) => (
                      <div
                        key={idx}
                        className="p-2 rounded-lg bg-neutral-50 border border-neutral-100 flex items-center justify-between text-[11px]"
                      >
                        <div className="truncate max-w-md">
                          <span className="font-semibold text-neutral-900 mr-2">{item.publisher}:</span>
                          <span className="text-neutral-600 italic">"{item.excerpt}"</span>
                        </div>
                        <a
                          href={item.url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-neutral-400 hover:text-neutral-900 ml-2"
                        >
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex items-center justify-between text-[11px] text-neutral-400 pt-2 border-t border-neutral-100">
                <span>{new Date(report.published_at).toLocaleDateString()}</span>
                {report.integrity?.hash && (
                  <span className="font-mono text-[10px] text-neutral-400">
                    SHA-256: {report.integrity.hash.slice(0, 16)}...
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
