import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { EndpointPill } from '../common/EndpointPill';
import { CodeBlock } from '../common/CodeBlock';
import { RefreshCw } from 'lucide-react';

export const HealthView: React.FC = () => {
  const {
    serverLive,
    serverReady,
    serverLatency,
    lastHealthCheck,
    checkHealth,
    fetchMetrics,
  } = useApi();

  const [metricsRaw, setMetricsRaw] = useState<string>('');
  const [loadingMetrics, setLoadingMetrics] = useState(false);
  const [metricsError, setMetricsError] = useState<string | null>(null);

  const loadMetrics = async () => {
    setLoadingMetrics(true);
    setMetricsError(null);
    try {
      const data = await fetchMetrics();
      setMetricsRaw(data);
    } catch (err: any) {
      setMetricsError(err.message || 'Failed to fetch metrics');
    } finally {
      setLoadingMetrics(false);
    }
  };

  useEffect(() => {
    loadMetrics();
  }, []);

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-neutral-900 tracking-tight">System Health</h1>
            <EndpointPill method="GET" endpoint="/api/v1/health/live" />
            <EndpointPill method="GET" endpoint="/api/v1/health/ready" />
          </div>
          <p className="text-xs text-neutral-500 mt-0.5">
            Process probes and telemetry metrics.
          </p>
        </div>

        <button
          onClick={() => {
            checkHealth();
            loadMetrics();
          }}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-neutral-900 hover:bg-neutral-800 text-white transition-colors cursor-pointer self-start sm:self-center"
        >
          <RefreshCw className="w-3 h-3" />
          <span>Check Health</span>
        </button>
      </div>

      {/* Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-2">
          <div className="flex items-center justify-between text-[11px] text-neutral-400 font-semibold uppercase">
            <span>Process Liveness</span>
            <span className={`w-2 h-2 rounded-full ${serverLive ? 'bg-emerald-600' : 'bg-red-600'}`} />
          </div>
          <div className="text-base font-bold text-neutral-900">
            {serverLive ? 'Running' : 'Unreachable'}
          </div>
          <div className="text-[11px] text-neutral-500">
            Latency: <strong className="font-mono text-neutral-800">{serverLatency !== null ? `${serverLatency}ms` : 'N/A'}</strong>
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-2">
          <div className="flex items-center justify-between text-[11px] text-neutral-400 font-semibold uppercase">
            <span>Database Readiness</span>
            <span className={`w-2 h-2 rounded-full ${serverReady ? 'bg-emerald-600' : 'bg-red-600'}`} />
          </div>
          <div className="text-base font-bold text-neutral-900">
            {serverReady ? 'Connected' : 'Unavailable'}
          </div>
          <div className="text-[11px] text-neutral-500">
            Probing: <span className="font-mono text-neutral-800">SELECT 1</span>
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-4 space-y-2">
          <div className="flex items-center justify-between text-[11px] text-neutral-400 font-semibold uppercase">
            <span>Last Check</span>
            <EndpointPill method="GET" endpoint="/metrics" />
          </div>
          <div className="text-base font-bold text-neutral-900">
            {lastHealthCheck || 'Recent'}
          </div>
          <div className="text-[11px] text-neutral-500">Prometheus telemetry active</div>
        </div>
      </div>

      {/* Metrics */}
      <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-3">
        <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
          <span className="text-xs font-semibold text-neutral-900">Prometheus Metrics</span>
          <button
            onClick={loadMetrics}
            disabled={loadingMetrics}
            className="text-xs text-neutral-500 hover:text-neutral-900 flex items-center gap-1 cursor-pointer"
          >
            <RefreshCw className={`w-3 h-3 ${loadingMetrics ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {metricsError ? (
          <div className="p-3 bg-red-50 text-red-800 rounded-lg text-xs">{metricsError}</div>
        ) : (
          <CodeBlock code={metricsRaw} language="plain" title="GET /metrics" maxHeight="max-h-80" />
        )}
      </div>
    </div>
  );
};
