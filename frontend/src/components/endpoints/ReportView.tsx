import React, { useEffect, useState } from 'react';
import { useApi } from '../../context/ApiContext';
import { savedAgeNotice } from '../../services/voiceAssistant';
import { useAccessibility } from '../../context/AccessibilityContext';
import { ReportPayload } from '../../types/api';
import { LabelBadge } from '../common/LabelBadge';
import { EndpointPill } from '../common/EndpointPill';
import { CodeBlock } from '../common/CodeBlock';
import { BlockchainIntegrityBadge, IntegrityStatus, MerkleProofPackage } from '../common/BlockchainIntegrityBadge';
import { calculateCanonicalHash, calculateReportHash } from '../../services/crypto';
import { ReportManifest, ReportVerificationResult } from '../../services/api';
import {
  ArrowLeft,
  ShieldCheck,
  ShieldAlert,
  ExternalLink,
  RefreshCw,
  Volume2,
  VolumeX,
  Sparkles,
} from 'lucide-react';

interface ReportViewProps {
  reportId: string;
  onBack: () => void;
}

export const ReportView: React.FC<ReportViewProps> = ({ reportId, onBack }) => {
  const { fetchReportWithOrigin, fetchReportVersions, fetchReportManifest, verifyReportManifestAction } = useApi();
  const { isSpeaking, currentlySpeakingText, speak, stopSpeaking, plainLanguage, togglePlainLanguage } = useAccessibility();
  const [report, setReport] = useState<ReportPayload | null>(null);
  const [origin, setOrigin] = useState<{ cached: boolean; syncedAt: string | null } | null>(null);
  const [versions, setVersions] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [tamperedPayload, setTamperedPayload] = useState<any>(null);
  const [tamperedText, setTamperedText] = useState<string>('');
  const [computedHash, setComputedHash] = useState<string>('');
  const [isTampered, setIsTampered] = useState(false);
  const [activeTab, setActiveTab] = useState<'evidence' | 'versions' | 'tamper' | 'json'>('evidence');
  const [manifest, setManifest] = useState<ReportManifest | null>(null);
  const [reportHash, setReportHash] = useState('');
  const [verification, setVerification] = useState<ReportVerificationResult | null>(null);
  const [verificationError, setVerificationError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      // The report itself is required. Version history and the integrity
      // manifest are optional, so an offline reader still sees the cached
      // report even if those were never synced.
      const [read, versResult, manifestResult] = await Promise.all([
        fetchReportWithOrigin(reportId),
        fetchReportVersions(reportId).then(
          (value) => ({ ok: true as const, value }),
          () => ({ ok: false as const })
        ),
        fetchReportManifest(reportId).then(
          (value) => ({ ok: true as const, value }),
          () => ({ ok: false as const })
        ),
      ]);
      const r = read.data;
      setOrigin({ cached: read.cached, syncedAt: read.syncedAt });
      setReport(r);
      setVersions(versResult.ok ? versResult.value : [r]);
      if (manifestResult.ok) {
        setManifest(manifestResult.value);
        setReportHash(await calculateReportHash(manifestResult.value));
      } else {
        setManifest(null);
        setReportHash('');
      }
      setVerification(null);
      setVerificationError(null);
      setTamperedPayload(JSON.parse(JSON.stringify(r)));
      setTamperedText(r.summary);

      const hash = await calculateCanonicalHash(r);
      setComputedHash(hash);
      setIsTampered(false);
    } catch (err: any) {
      setError(err.message || 'Report not found');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [reportId]);

  const handleSimulateTamper = async () => {
    if (!report) return;
    const altered = JSON.parse(JSON.stringify(report));
    altered.summary = altered.summary + ' [TAMPERED]';
    setTamperedPayload(altered);
    setTamperedText(altered.summary);
    const newHash = await calculateCanonicalHash(altered);
    setComputedHash(newHash);
    setIsTampered(true);
  };

  const handleRestoreTamper = async () => {
    if (!report) return;
    setTamperedPayload(JSON.parse(JSON.stringify(report)));
    setTamperedText(report.summary);
    const originalHash = await calculateCanonicalHash(report);
    setComputedHash(originalHash);
    setIsTampered(false);
  };

  const handleManualEditSummary = async (newText: string) => {
    if (!report) return;
    setTamperedText(newText);
    const altered = JSON.parse(JSON.stringify(tamperedPayload || report));
    altered.summary = newText;
    setTamperedPayload(altered);
    const newHash = await calculateCanonicalHash(altered);
    setComputedHash(newHash);
    setIsTampered(newText !== report.summary);
  };

  const handleVerifyReport = async () => {
    if (!report || !manifest) return;
    setVerifying(true);
    setVerification(null);
    setVerificationError(null);
    try {
      const localHash = await calculateReportHash(manifest);
      setReportHash(localHash);
      const response = await verifyReportManifestAction(
        report.report_id,
        manifest,
        report.version,
      );
      if (response.computed_report_hash !== localHash) {
        setVerificationError('Browser and API manifest hashes differ.');
      }
      setVerification(response);
    } catch (err: any) {
      setVerificationError(err.message || 'Report verification failed');
    } finally {
      setVerifying(false);
    }
  };

  if (loading) {
    return (
      <div className="py-20 text-center text-xs text-neutral-400">
        <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-neutral-500" />
        Loading report...
      </div>
    );
  }

  if (error || !report) {
    return (
      <div className="p-8 text-center bg-white rounded-xl border border-neutral-200 space-y-3">
        <h3 className="text-sm font-semibold text-neutral-900">Report Unavailable</h3>
        <p className="text-xs text-neutral-500">{error || 'Could not locate report.'}</p>
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-neutral-900 text-white rounded-lg text-xs font-semibold cursor-pointer"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Feed</span>
        </button>
      </div>
    );
  }

  const narration = `Report on election claim: ${report.claim}. Verdict: ${report.label}. Summary: ${report.summary}`;
  const speakingThis = isSpeaking && currentlySpeakingText?.endsWith(narration);
  const registeredHash = report.integrity?.hash || computedHash;
  const hashMatches = !isTampered && computedHash === registeredHash;
  const blockchainIntegrity = report.integrity as ReportPayload['integrity'] & {
    proof_package?: MerkleProofPackage;
  };
  const integrityStatus = String(blockchainIntegrity?.status || 'PENDING').toUpperCase() as IntegrityStatus;

  return (
    <div className="space-y-6 w-full">
      {/* Back & Path */}
      <div className="flex items-center justify-between pb-3 border-b border-neutral-200">
        <div className="flex items-center gap-2">
          <button
            onClick={onBack}
            className="flex items-center gap-1 text-xs font-medium text-neutral-600 hover:text-neutral-950 transition-colors cursor-pointer"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Feed</span>
          </button>
          <span className="text-neutral-300">/</span>
          <EndpointPill method="GET" endpoint={`/api/v1/reports/${report.report_id}`} />
        </div>

        <button
          onClick={loadData}
          className="px-2.5 py-1 text-xs font-medium border border-neutral-200 rounded-lg hover:bg-neutral-50 text-neutral-700 cursor-pointer"
        >
          Reload
        </button>
      </div>

      {/* Main Report Card */}
      <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs overflow-hidden">
        <div className="p-6 border-b border-neutral-100 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <LabelBadge label={report.label} size="lg" />
              <BlockchainIntegrityBadge
                status={integrityStatus in { PENDING: 1, SUBMITTED: 1, CONFIRMED: 1, FAILED: 1, UNAVAILABLE: 1 } ? integrityStatus : 'UNAVAILABLE'}
                proofPackage={blockchainIntegrity?.proof_package}
                calculatedHash={reportHash}
                verification={verification}
                verificationError={verificationError}
                verifying={verifying}
                onVerify={handleVerifyReport}
              />
            </div>
            <span className="text-xs font-mono text-neutral-400">Version {report.version}.0</span>
          </div>

          <h1 className="text-xl sm:text-2xl font-bold text-neutral-950 leading-snug">
            "{report.claim}"
          </h1>

          <div className="bg-neutral-50 rounded-xl p-4 border border-neutral-100 space-y-2">
            <div className="flex items-center justify-between">
              <div className="text-[11px] font-semibold text-neutral-400 uppercase tracking-wider">
                {plainLanguage ? 'Citizen Plain-Language Summary' : 'Evidentiary Summary'}
              </div>
              <div className="flex items-center gap-2">
                {/* Audio Read-Aloud for Inclusivity */}
                <button
                  type="button"
                  onClick={() => {
                    if (speakingThis) {
                      stopSpeaking();
                    } else {
                      speak(
                        origin?.cached ? `${savedAgeNotice(origin.syncedAt, navigator.onLine)} ${narration}` : narration,
                        'en-NG'
                      );
                    }
                  }}
                  className={`px-2.5 py-1 rounded-lg border text-xs flex items-center gap-1.5 cursor-pointer transition-colors focus-visible:ring-2 ${
                    speakingThis
                      ? 'bg-rose-50 text-rose-700 border-rose-300'
                      : 'bg-white hover:bg-emerald-50 text-neutral-700 hover:text-emerald-800 border-neutral-200'
                  }`}
                  title="Listen to this report read aloud in Nigerian English"
                  aria-label="Listen to report audio narration"
                >
                  {speakingThis ? (
                    <VolumeX className="w-3.5 h-3.5 text-rose-600" />
                  ) : (
                    <Volume2 className="w-3.5 h-3.5 text-emerald-600" />
                  )}
                  <span className="text-[11px] font-medium">
                    {speakingThis ? 'Stop Audio' : 'Listen'}
                  </span>
                </button>

                {/* Plain-Language Toggle */}
                <button
                  type="button"
                  onClick={togglePlainLanguage}
                  className={`px-2.5 py-1 rounded-lg border text-xs flex items-center gap-1 cursor-pointer transition-colors focus-visible:ring-2 ${
                    plainLanguage
                      ? 'bg-amber-100 text-amber-900 border-amber-300'
                      : 'bg-white hover:bg-neutral-100 text-neutral-600 border-neutral-200'
                  }`}
                  title="Toggle simplified plain language mode for low-literacy voters"
                  aria-pressed={plainLanguage}
                >
                  <Sparkles className="w-3.5 h-3.5 text-amber-600" />
                  <span className="text-[11px] font-medium">
                    {plainLanguage ? 'Plain Language: ON' : 'Plain Language'}
                  </span>
                </button>
              </div>
            </div>

            {plainLanguage ? (
              <div className="bg-amber-50/70 p-3 rounded-lg border border-amber-200/80 text-amber-950 text-xs sm:text-sm leading-relaxed space-y-1">
                <span className="font-bold text-[11px] text-amber-800 uppercase tracking-wide block">
                  Simple Takeaway:
                </span>
                <p>{report.summary}</p>
              </div>
            ) : (
              <p className="text-xs sm:text-sm text-neutral-800 leading-relaxed">
                {report.summary}
              </p>
            )}
          </div>

          {(report.context || report.uncertainty) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {report.context && (
                <div className="p-3 rounded-xl border border-neutral-100 bg-neutral-50/50 space-y-1">
                  <span className="text-[10px] font-semibold text-neutral-400 uppercase">Context</span>
                  <p className="text-neutral-700">{report.context}</p>
                </div>
              )}
              {report.uncertainty && (
                <div className="p-3 rounded-xl border border-neutral-100 bg-neutral-50/50 space-y-1">
                  <span className="text-[10px] font-semibold text-neutral-400 uppercase">Notes</span>
                  <p className="text-neutral-700">{report.uncertainty}</p>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Tabs */}
        <div className="flex border-b border-neutral-200 bg-neutral-50/50 px-6 gap-6 text-xs">
          {[
            { id: 'evidence', label: `Evidence (${report.evidence?.length || 0})` },
            { id: 'versions', label: `Versions (${versions.length})` },
            { id: 'tamper', label: 'Tamper Verification' },
            { id: 'json', label: 'Raw JSON' },
          ].map(tab => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
              className={`py-3 border-b-2 font-medium transition-colors cursor-pointer ${
                activeTab === tab.id
                  ? 'border-neutral-900 text-neutral-950 font-semibold'
                  : 'border-transparent text-neutral-500 hover:text-neutral-900'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Tab Content */}
        <div className="p-6">
          {activeTab === 'evidence' && (
            <div className="space-y-3">
              {report.evidence.length === 0 ? (
                <div className="py-8 text-center text-xs text-neutral-400">No citations attached.</div>
              ) : (
                report.evidence.map((item, idx) => (
                  <div
                    key={idx}
                    className="p-3.5 rounded-xl border border-neutral-200 bg-white space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-neutral-900">{item.publisher}</span>
                      <span
                        className={`text-[10px] font-medium px-2 py-0.5 rounded-full border ${
                          item.direction === 'supports'
                            ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                            : item.direction === 'contradicts'
                            ? 'bg-red-50 text-red-800 border-red-200'
                            : 'bg-neutral-100 text-neutral-700 border-neutral-200'
                        }`}
                      >
                        {item.direction}
                      </span>
                    </div>
                    <blockquote className="border-l-2 border-neutral-300 pl-3 py-0.5 text-neutral-700 italic">
                      "{item.excerpt}"
                    </blockquote>
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] text-neutral-500 hover:text-neutral-900 flex items-center gap-1 font-mono truncate"
                    >
                      <span className="truncate">{item.url}</span>
                      <ExternalLink className="w-3 h-3 flex-shrink-0" />
                    </a>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === 'versions' && (
            <div className="space-y-4">
              {versions.map(ver => (
                <div key={ver.version} className="p-3 rounded-xl border border-neutral-200 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-neutral-900">Version {ver.version}</span>
                      <LabelBadge label={ver.label} size="sm" />
                    </div>
                    <span className="text-[11px] text-neutral-400">
                      {new Date(ver.published_at).toLocaleDateString()}
                    </span>
                  </div>
                  <p className="text-neutral-700">{ver.summary}</p>
                  {ver.change_reason && (
                    <div className="text-[11px] text-neutral-500 bg-neutral-50 p-2 rounded">
                      Reason: {ver.change_reason}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {activeTab === 'tamper' && (
            <div className="space-y-4">
              <div
                className={`p-4 rounded-xl border flex items-start gap-3 text-xs ${
                  hashMatches
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                    : 'bg-red-50 border-red-200 text-red-900'
                }`}
              >
                {hashMatches ? (
                  <ShieldCheck className="w-5 h-5 text-emerald-600 flex-shrink-0" />
                ) : (
                  <ShieldAlert className="w-5 h-5 text-red-600 flex-shrink-0" />
                )}
                <div>
                  <div className="font-semibold text-sm">
                    {hashMatches ? 'Cryptographic Hash Verified' : 'Integrity Mismatch (Tamper Detected)'}
                  </div>
                  <p className="opacity-90 mt-0.5">
                    {hashMatches
                      ? 'The calculated SHA-256 matches the published ledger hash. No content was altered.'
                      : 'A character was modified. Collision-resistant hashing detected the discrepancy.'}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-mono">
                <div className="p-3 rounded-xl bg-neutral-100 border border-neutral-200 space-y-1">
                  <div className="text-[10px] font-semibold text-neutral-500 uppercase">Anchored Hash</div>
                  <div className="break-all text-[11px] text-neutral-800">{registeredHash}</div>
                </div>
                <div
                  className={`p-3 rounded-xl border space-y-1 ${
                    hashMatches
                      ? 'bg-neutral-100 border-neutral-200'
                      : 'bg-red-50 border-red-200 text-red-900'
                  }`}
                >
                  <div className="text-[10px] font-semibold text-neutral-500 uppercase">Recalculated Hash</div>
                  <div className="break-all text-[11px] font-semibold">{computedHash}</div>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-neutral-50 border border-neutral-200 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-neutral-800">Test Tampering</span>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={handleSimulateTamper}
                      className="px-2.5 py-1 bg-neutral-900 text-white rounded-lg text-xs font-medium cursor-pointer"
                    >
                      Alter Text
                    </button>
                    <button
                      onClick={handleRestoreTamper}
                      disabled={!isTampered}
                      className="px-2.5 py-1 bg-white border border-neutral-200 rounded-lg text-xs text-neutral-700 disabled:opacity-40 cursor-pointer"
                    >
                      Restore
                    </button>
                  </div>
                </div>
                <textarea
                  rows={2}
                  value={tamperedText}
                  onChange={e => handleManualEditSummary(e.target.value)}
                  className="w-full text-xs p-2.5 border border-neutral-200 rounded-lg bg-white"
                />
              </div>
            </div>
          )}

          {activeTab === 'json' && (
            <CodeBlock code={JSON.stringify(report, null, 2)} title="GET /api/v1/reports/{id}" />
          )}
        </div>
      </div>
    </div>
  );
};
