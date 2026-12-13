import React, { useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { resolveDefaultApiBaseUrl } from '../../services/api';
import { EndpointPill } from '../common/EndpointPill';
import { CodeBlock } from '../common/CodeBlock';
import { Play } from 'lucide-react';

interface EndpointSpec {
  id: string;
  group: string;
  method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  path: string;
  description: string;
  defaultHeaders?: Record<string, string>;
  defaultBody?: string;
  queryParams?: Record<string, string>;
}

export const ALL_ENDPOINTS: EndpointSpec[] = [
  // Health
  {
    id: 'health_live',
    group: 'Health',
    method: 'GET',
    path: '/api/v1/health/live',
    description: 'Process liveness probe.',
  },
  {
    id: 'health_ready',
    group: 'Health',
    method: 'GET',
    path: '/api/v1/health/ready',
    description: 'PostgreSQL connection check.',
  },
  {
    id: 'metrics',
    group: 'Health',
    method: 'GET',
    path: '/metrics',
    description: 'Prometheus metrics scrape target.',
  },

  // Auth
  {
    id: 'auth_dev_token',
    group: 'Auth',
    method: 'POST',
    path: '/api/v1/auth/dev-token',
    description: 'Issue dev JWT access token.',
    defaultBody: JSON.stringify({ subject: 'citizen-kemi@example.org', role: 'public_user' }, null, 2),
  },
  {
    id: 'auth_me',
    group: 'Auth',
    method: 'GET',
    path: '/api/v1/auth/me',
    description: 'Return authenticated principal.',
  },

  // Feed
  {
    id: 'feed_get',
    group: 'Feed',
    method: 'GET',
    path: '/api/v1/feed',
    description: 'Incremental verified feed.',
  },

  // QA
  {
    id: 'qa_ask',
    group: 'QA',
    method: 'POST',
    path: '/api/v1/qa/ask',
    description: 'Grounded electoral question answering with multi-language and citation statements.',
    defaultBody: JSON.stringify(
      {
        text: 'What is the requirement for voting in off-cycle governorship elections?',
        selected_language: 'en',
        entered_by: 'keyboard',
      },
      null,
      2
    ),
  },

  // Reports
  {
    id: 'reports_get',
    group: 'Reports',
    method: 'GET',
    path: '/api/v1/reports/a0000001-0000-0000-0000-000000000001',
    description: 'Get public report payload.',
  },
  {
    id: 'reports_versions',
    group: 'Reports',
    method: 'GET',
    path: '/api/v1/reports/a0000001-0000-0000-0000-000000000001/versions',
    description: 'Version history timeline.',
  },
  {
    id: 'reports_manifest',
    group: 'Reports',
    method: 'GET',
    path: '/api/v1/reports/a0000001-0000-0000-0000-000000000001/manifest',
    description: 'Cryptographic report manifest and claim hashes.',
  },
  {
    id: 'reports_verify',
    group: 'Reports',
    method: 'POST',
    path: '/api/v1/reports/a0000001-0000-0000-0000-000000000001/verify',
    description: 'Verify report integrity against client-provided manifest.',
    defaultBody: JSON.stringify(
      {
        manifest: {},
        version: 1,
      },
      null,
      2
    ),
  },
  {
    id: 'reports_publish',
    group: 'Reports',
    method: 'POST',
    path: '/api/v1/reports/a0000001-0000-0000-0000-000000000001/publish',
    description: 'Publish report version.',
    defaultBody: JSON.stringify({ change_reason: 'Updated verification findings.' }, null, 2),
  },

  // Submissions
  {
    id: 'submissions_create',
    group: 'Submissions',
    method: 'POST',
    path: '/api/v1/submissions',
    description: 'Submit claim (202 Accepted).',
    defaultHeaders: { 'Idempotency-Key': 'client-key-' + Date.now().toString(36) },
    defaultBody: JSON.stringify(
      {
        type: 'text',
        text: 'INEC announced postponement of off-cycle elections in Edo and Ondo states.',
        language: 'en',
      },
      null,
      2
    ),
  },
  {
    id: 'submissions_get',
    group: 'Submissions',
    method: 'GET',
    path: '/api/v1/submissions/s0000001-0000-0000-0000-000000000001',
    description: 'Submission status and link.',
  },
  {
    id: 'submissions_result',
    group: 'Submissions',
    method: 'GET',
    path: '/api/v1/submissions/s0000001-0000-0000-0000-000000000001/result',
    description: 'Submission outcome.',
  },

  // Sources
  {
    id: 'sources_public',
    group: 'Sources',
    method: 'GET',
    path: '/api/v1/sources',
    description: 'Approved public sources directory.',
  },
  {
    id: 'sources_admin_list',
    group: 'Sources',
    method: 'GET',
    path: '/api/v1/admin/sources',
    description: 'Admin sources registry.',
  },
  {
    id: 'sources_admin_create',
    group: 'Sources',
    method: 'POST',
    path: '/api/v1/admin/sources',
    description: 'Create and register a new verified information source.',
    defaultBody: JSON.stringify(
      {
        name: 'INEC Official Portal',
        base_url: 'https://inecnigeria.org',
        publisher: 'Independent National Electoral Commission',
        source_type: 'official',
        jurisdiction: 'Nigeria',
        allowed_domains: ['inecnigeria.org'],
        allowed_paths: ['/news', '/press-releases'],
        crawl_method: 'rss',
        rate_limit_per_minute: 30,
        crawl_interval_seconds: 3600,
        priority: 1,
        is_enabled: true,
      },
      null,
      2
    ),
  },
  {
    id: 'sources_seed',
    group: 'Sources',
    method: 'POST',
    path: '/api/v1/admin/sources/seed',
    description: 'Seed starter sources.',
  },
  {
    id: 'sources_admin_get',
    group: 'Sources',
    method: 'GET',
    path: '/api/v1/admin/sources/11111111-1111-4111-8111-111111111111',
    description: 'Retrieve admin details and crawl health for a source.',
  },
  {
    id: 'sources_admin_patch',
    group: 'Sources',
    method: 'PATCH',
    path: '/api/v1/admin/sources/11111111-1111-4111-8111-111111111111',
    description: 'Update source configuration, priority, or crawler parameters.',
    defaultBody: JSON.stringify(
      {
        is_enabled: true,
        priority: 2,
        rate_limit_per_minute: 60,
      },
      null,
      2
    ),
  },
  {
    id: 'sources_admin_delete',
    group: 'Sources',
    method: 'DELETE',
    path: '/api/v1/admin/sources/11111111-1111-4111-8111-111111111111',
    description: 'Deactivate and delete source registry record.',
  },
  {
    id: 'sources_crawl',
    group: 'Sources',
    method: 'POST',
    path: '/api/v1/admin/sources/11111111-1111-4111-8111-111111111111/crawl',
    description: 'Trigger crawler task.',
  },

  // Review
  {
    id: 'review_queue',
    group: 'Review',
    method: 'GET',
    path: '/api/v1/review/queue?limit=20',
    description: 'Pending review queue.',
  },
  {
    id: 'review_unextracted',
    group: 'Review',
    method: 'GET',
    path: '/api/v1/review/unextracted?limit=20',
    description: 'Unextracted submissions requiring manual claim triage.',
  },
  {
    id: 'review_claim_detail',
    group: 'Review',
    method: 'GET',
    path: '/api/v1/review/claims/c1111111-0000-0000-0000-000000000001',
    description: 'Claim and evidence detail.',
  },
  {
    id: 'review_claim_corrections',
    group: 'Review',
    method: 'POST',
    path: '/api/v1/review/claims/c1111111-0000-0000-0000-000000000001/corrections',
    description: 'Submit reviewer correction or amendment on a claim.',
    defaultBody: JSON.stringify(
      {
        label: 'CONTRADICTED',
        summary: 'Evidence directly refutes the claim according to official gazette.',
        uncertainty: null,
        reason: 'Primary documentation confirms election date unchanged.',
      },
      null,
      2
    ),
  },
  {
    id: 'review_decision',
    group: 'Review',
    method: 'POST',
    path: '/api/v1/review/assessments/b1111111-0000-0000-0000-000000000001/decision',
    description: 'Approve, reject or request changes.',
    defaultBody: JSON.stringify(
      {
        decision: 'approve',
        reason: 'Verified against primary evidence.',
      },
      null,
      2
    ),
  },

  // Notifications
  {
    id: 'notifications_history',
    group: 'Notifications',
    method: 'GET',
    path: '/api/v1/notifications?limit=50',
    description: 'User notification deliveries.',
  },
  {
    id: 'preferences_update',
    group: 'Notifications',
    method: 'PUT',
    path: '/api/v1/preferences/notifications',
    description: 'Update alert subscriptions.',
    defaultBody: JSON.stringify(
      {
        subscriptions: [
          { topic: 'INEC Guidelines & Timetable', location_scope: 'National', enabled: true },
        ],
      },
      null,
      2
    ),
  },
];

export const ApiExplorerView: React.FC = () => {
  const { token, currentUser } = useApi();

  const [selectedEndpoint, setSelectedEndpoint] = useState<EndpointSpec>(ALL_ENDPOINTS[0]);
  const [requestPath, setRequestPath] = useState(ALL_ENDPOINTS[0].path);
  const [requestBody, setRequestBody] = useState(ALL_ENDPOINTS[0].defaultBody || '');
  const [customHeaders, setCustomHeaders] = useState<string>(
    JSON.stringify(ALL_ENDPOINTS[0].defaultHeaders || {}, null, 2)
  );

  const [executing, setExecuting] = useState(false);
  const [responseStatus, setResponseStatus] = useState<number | null>(null);
  const [responseLatency, setResponseLatency] = useState<number | null>(null);
  const [responseBody, setResponseBody] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSelectEndpoint = (ep: EndpointSpec) => {
    setSelectedEndpoint(ep);
    setRequestPath(ep.path);
    setRequestBody(ep.defaultBody || '');
    setCustomHeaders(JSON.stringify(ep.defaultHeaders || {}, null, 2));
    setResponseStatus(null);
    setResponseBody(null);
    setErrorMsg(null);
  };

  const handleExecuteRequest = async () => {
    setExecuting(true);
    setErrorMsg(null);
    setResponseStatus(null);
    setResponseBody(null);

    let parsedHeaders: Record<string, string> = {};
    try {
      if (customHeaders.trim()) {
        parsedHeaders = JSON.parse(customHeaders);
      }
    } catch {
      setErrorMsg('Invalid JSON headers');
      setExecuting(false);
      return;
    }

    const start = performance.now();
    try {
      const headers: Record<string, string> = {
        Accept: 'application/json',
        ...parsedHeaders,
      };

      if (token) {
        headers['Authorization'] = `Bearer ${token}`;
      }

      if (selectedEndpoint.method !== 'GET' && requestBody.trim()) {
        headers['Content-Type'] = 'application/json';
      }

      // Production serves the PWA from Vercel and the API from Render; a bare
      // fetch('/api/v1/...') would hit the static host and return index.html.
      const res = await fetch(`${resolveDefaultApiBaseUrl()}${requestPath}`, {
        method: selectedEndpoint.method,
        headers,
        body: selectedEndpoint.method !== 'GET' && requestBody.trim() ? requestBody : undefined,
      });

      const latency = Math.round(performance.now() - start);
      setResponseLatency(latency);
      setResponseStatus(res.status);

      const contentType = res.headers.get('content-type') || '';
      if (contentType.includes('text/plain') || contentType.includes('application/openmetrics-text')) {
        const text = await res.text();
        setResponseBody(text);
      } else {
        const json = await res.json();
        setResponseBody(JSON.stringify(json, null, 2));
      }
    } catch (err: any) {
      const latency = Math.round(performance.now() - start);
      setResponseLatency(latency);
      setErrorMsg(err.message || 'Request failed');
    } finally {
      setExecuting(false);
    }
  };

  const groups = Array.from(new Set(ALL_ENDPOINTS.map(e => e.group)));

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">API Console</h1>
            <span className="text-xs font-mono text-neutral-500 bg-neutral-100 px-2 py-0.5 rounded">
              {ALL_ENDPOINTS.length} Endpoints
            </span>
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Test request envelopes against backend routes.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        {/* Selector */}
        <div className="md:col-span-4 bg-white rounded-2xl border border-neutral-200 shadow-xs p-3 space-y-3 max-h-[600px] overflow-y-auto">
          {groups.map(group => (
            <div key={group} className="space-y-1">
              <div className="text-[10px] font-semibold text-neutral-500 uppercase px-2">{group}</div>
              {ALL_ENDPOINTS.filter(e => e.group === group).map(ep => {
                const isSelected = selectedEndpoint.id === ep.id;
                return (
                  <button
                    key={ep.id}
                    onClick={() => handleSelectEndpoint(ep)}
                    className={`w-full text-left px-2 py-1.5 rounded-lg text-xs font-mono transition-colors flex items-center justify-between cursor-pointer ${
                      isSelected ? 'bg-neutral-900 text-white font-semibold' : 'hover:bg-neutral-50 text-neutral-700'
                    }`}
                  >
                    <span className="font-semibold mr-1.5">{ep.method}</span>
                    <span className="truncate text-[11px] opacity-80">{ep.path}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </div>

        {/* Console */}
        <div className="md:col-span-8 bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold text-neutral-900">{selectedEndpoint.method}</span>
            <input
              type="text"
              value={requestPath}
              onChange={e => setRequestPath(e.target.value)}
              className="flex-1 font-mono text-xs px-2.5 py-1.5 border border-neutral-200 rounded-lg bg-neutral-50"
            />
            <button
              onClick={handleExecuteRequest}
              disabled={executing}
              className="flex items-center gap-1 px-3 py-1.5 bg-neutral-900 hover:bg-neutral-800 disabled:opacity-40 text-white text-xs font-semibold rounded-lg cursor-pointer transition-colors"
            >
              <Play className="w-3 h-3" />
              <span>{executing ? '...' : 'Send'}</span>
            </button>
          </div>

          {selectedEndpoint.method !== 'GET' && (
            <div className="space-y-1">
              <span className="text-[10px] font-semibold text-neutral-500 uppercase">Body (JSON)</span>
              <textarea
                rows={3}
                value={requestBody}
                onChange={e => setRequestBody(e.target.value)}
                className="w-full text-xs font-mono p-2 border border-neutral-200 rounded-lg bg-neutral-50"
              />
            </div>
          )}

          <div className="pt-2 border-t border-neutral-100 space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold text-neutral-900">
              <span>Response</span>
              {responseStatus !== null && (
                <div className="font-mono text-[11px] flex items-center gap-2">
                  <span className={responseStatus < 300 ? 'text-emerald-700' : 'text-red-700'}>
                    HTTP {responseStatus}
                  </span>
                  <span className="text-neutral-500">{responseLatency}ms</span>
                </div>
              )}
            </div>

            {errorMsg && (
              <div className="p-2.5 bg-red-50 text-red-800 text-xs rounded-lg">{errorMsg}</div>
            )}

            {responseBody ? (
              <CodeBlock code={responseBody} language="json" maxHeight="max-h-80" />
            ) : (
              <div className="py-8 text-center text-xs text-neutral-500">
                Execute request to inspect response payload.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
