import React, { useRef } from 'react';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { InfoTrustLogo } from './InfoTrustLogo';
import { SUBMISSIONS_OPEN } from '../../lib/features';
import {
  X,
  ShieldCheck,
  FileText,
  Lock,
  Scale,
  CheckCircle2,
} from 'lucide-react';

export type PolicyTopic =
  | 'terms'
  | 'privacy'
  | 'editorial'
  | 'cryptographic'
  | 'whistleblower';

interface PolicyModalProps {
  isOpen: boolean;
  onClose: () => void;
  initialTopic?: PolicyTopic;
}

export const PolicyModal: React.FC<PolicyModalProps> = ({
  isOpen,
  onClose,
  initialTopic = 'editorial',
}) => {
  const [activeTopic, setActiveTopic] = React.useState<PolicyTopic>(initialTopic);
  const modalRef = useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    setActiveTopic(initialTopic);
  }, [initialTopic]);

  useFocusTrap(modalRef, isOpen, onClose);

  if (!isOpen) return null;

  const topics: { id: PolicyTopic; label: string; icon: React.ElementType }[] = [
    { id: 'editorial', label: 'Editorial Guidelines', icon: ShieldCheck },
    { id: 'cryptographic', label: 'Cryptographic Assurance', icon: Lock },
    { id: 'privacy', label: 'Privacy & Data Protection', icon: FileText },
    { id: 'terms', label: 'Terms of Service', icon: Scale },
    { id: 'whistleblower', label: 'Civic & Whistleblower Shield', icon: CheckCircle2 },
  ];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="policy-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/70 backdrop-blur-xs animate-in fade-in duration-200"
    >
      <div
        ref={modalRef}
        className="bg-white rounded-3xl shadow-2xl border border-neutral-200 max-w-3xl w-full max-h-[90vh] flex flex-col overflow-hidden text-neutral-900"
      >
        {/* Header */}
        <div className="flex items-center justify-between p-5 sm:px-6 border-b border-neutral-100 bg-neutral-50/70">
          <div className="flex items-center gap-3">
            <InfoTrustLogo size="sm" />
            <div>
              <h2 id="policy-dialog-title" className="text-sm sm:text-base font-bold text-neutral-900">
                infoTrust Governance & Policy Framework
              </h2>
              <p className="text-[11px] text-neutral-500 font-mono">
                Nigeria 2026 Nonpartisan Verification Standards
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close policy dialog"
            className="p-2 text-neutral-500 hover:text-neutral-700 hover:bg-neutral-200/60 rounded-xl transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Segmented Navigation */}
        <div className="flex overflow-x-auto p-2 border-b border-neutral-100 bg-white gap-1 text-xs font-medium">
          {topics.map((t) => {
            const Icon = t.icon;
            const isSel = activeTopic === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setActiveTopic(t.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl whitespace-nowrap transition-colors cursor-pointer ${
                  isSel
                    ? 'bg-emerald-700 text-white font-semibold shadow-xs'
                    : 'text-neutral-600 hover:bg-neutral-100'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>

        {/* Content Body */}
        <div className="p-6 overflow-y-auto space-y-4 text-xs sm:text-sm text-neutral-700 leading-relaxed">
          {activeTopic === 'editorial' && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-200/80 text-emerald-950 space-y-1">
                <div className="font-bold text-xs uppercase tracking-wider flex items-center gap-1.5 text-emerald-900">
                  <ShieldCheck className="w-4 h-4 text-emerald-700" />
                  IFCN Code of Principles Compliance
                </div>
                <p className="text-xs text-emerald-800">
                  infoTrust operates under nonpartisan standards requiring primary source grounding, transparent evidence chains, and double-blind human editorial sign-off.
                </p>
              </div>

              <h3 className="font-bold text-neutral-950 text-sm">1. Evidentiary Hierarchy</h3>
              <p>
                Every published report requires verifiable primary documents from accredited electoral registries (e.g., INEC official gazettes, certified election timetables, Hansard parliamentary records, or C2PA-signed media). Purely subjective commentary or anonymous tips without secondary corroboration are rejected or classified as <code>INSUFFICIENT_EVIDENCE</code>.
              </p>

              <h3 className="font-bold text-neutral-950 text-sm">2. AI Hallucination Guardrails & Isolation</h3>
              <p>
                AI models provide automated ingestion, claim isolation, and semantic candidate retrieval. <strong>Unreviewed AI assessments are strictly isolated from the public</strong> and never presented as authoritative verdicts until verified by human reviewers.
              </p>

              <h3 className="font-bold text-neutral-950 text-sm">3. Transparent Corrections & Right of Reply</h3>
              <p>
                Any political party, candidate, or citizen can request a formal correction. If verified new evidence alters a verdict, the report publishes an append-only revision on-chain. Previous versions remain permanent and auditable.
              </p>
            </div>
          )}

          {activeTopic === 'cryptographic' && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-200/80 text-emerald-950 space-y-1">
                <div className="font-bold text-xs uppercase tracking-wider flex items-center gap-1.5 text-emerald-900">
                  <Lock className="w-4 h-4 text-emerald-700" />
                  RFC 8785 Deterministic Canonicalization Standard
                </div>
                <p className="text-xs text-emerald-800">
                  Published reports are hashed (SHA-256 over RFC 8785 canonical JSON) and queued for batched Merkle anchoring. Each report's proof states its network and anchor status; the current demonstration uses the Arbitrum Sepolia test network (chain ID 421614).
                </p>
              </div>

              <h3 className="font-bold text-neutral-950 text-sm">1. Immutability vs. Factual Grounding</h3>
              <p>
                Cryptographic integrity proves that a published report has not been retroactively altered or deleted. The hash provides tamper-evident provenance. It does not establish factual accuracy, which comes from evidence review and approval by an authorised reviewer.
              </p>

              <h3 className="font-bold text-neutral-950 text-sm">2. Offline Independent Verification</h3>
              <p>
                Anyone can check a published report with the open-source verifier in the repository's <code>blockchain/</code> package:
                <br />
                <code className="block bg-neutral-950 text-emerald-400 p-2.5 rounded-xl font-mono text-[11px] my-2 overflow-x-auto">
                  python -m integrity.verify manifest.json proof_package.json --rpc &lt;RPC URL for the proof's network&gt;
                </code>
                It recomputes the domain-separated report hash, checks the Merkle inclusion proof, and confirms the anchor on the network named in the proof. With <code>--offline</code> it checks only the hash and proof, and it does not accept transaction claims.
              </p>
            </div>
          )}

          {activeTopic === 'privacy' && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-2xl bg-neutral-100 border border-neutral-200 text-neutral-800 space-y-1">
                <div className="font-bold text-xs uppercase tracking-wider flex items-center gap-1.5 text-neutral-900">
                  <FileText className="w-4 h-4 text-neutral-700" />
                  Zero Citizen Surveillance Policy
                </div>
                <p className="text-xs text-neutral-600">
                  infoTrust collects only the text and media necessary to perform factual verification.
                </p>
              </div>

              <h3 className="font-bold text-neutral-950 text-sm">1. Submissions</h3>
              <p>
                {SUBMISSIONS_OPEN ? 'Sending a claim needs an account.' : 'Sending claims is not open yet. When it opens, it will need an account.'} Uploaded media is stripped of personal EXIF location data prior to forensic analysis to protect submitter safety.
              </p>

              <h3 className="font-bold text-neutral-950 text-sm">2. Data Retention</h3>
              <p>
                Raw user uploads are retained in secure, non-public object storage only as long as required to complete claim extraction and audit sign-off.
              </p>

              <h3 className="font-bold text-neutral-950 text-sm">3. Questions saved on your device</h3>
              <p>
                So that you can read them offline, this website saves your latest 50 questions and answers on your own device. It also keeps up to 20 questions that have no answer yet, for example because you were offline. InfoTrust does not receive this list. Anyone who uses the same device and browser can read it.
              </p>
              <ul className="list-disc pl-5 space-y-1">
                <li>Open “My past questions” to delete them, or to switch saving off.</li>
                <li>A question that seems to contain a phone number, NIN or voter card number is not saved.</li>
                <li>An answer with such a number is saved only if the number stands in the official source behind it, like INEC’s own line, and you did not type it.</li>
                <li>When you are online, the website sends the numbers of the sources behind your saved answers, to learn whether they are still in use. If our sources have changed, or after a week, it may ask up to five of your saved questions about dates again, to bring their answers up to date. Like any question, these go to the AI services that find the answer. Nothing we send with them says who you are.</li>
              </ul>
            </div>
          )}

          {activeTopic === 'terms' && (
            <div className="space-y-4">
              <h3 className="font-bold text-neutral-950 text-sm">1. Public Interest & Fair Use</h3>
              <p>
                infoTrust is provided free of charge as democratic civic infrastructure. All published verification reports, evidentiary citations, and cryptographic manifests are released under the Creative Commons Attribution 4.0 (CC BY 4.0) license for public, civic, and academic use.
              </p>

              <h3 className="font-bold text-neutral-950 text-sm">2. Non-Commercial API SLA</h3>
              <p>
                Public API consumers must respect fair use rate limits (60 req/min per IP) and identify their organization with a standard <code>User-Agent</code> header.
              </p>
            </div>
          )}

          {activeTopic === 'whistleblower' && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-200/80 text-emerald-950 space-y-1">
                <div className="font-bold text-xs uppercase tracking-wider flex items-center gap-1.5 text-emerald-900">
                  <CheckCircle2 className="w-4 h-4 text-emerald-700" />
                  Civic Observer Protection Protocol
                </div>
                <p className="text-xs text-emerald-800">
                  Encrypted channels and non-retained metadata protect election observers and field monitors.
                </p>
              </div>

              <h3 className="font-bold text-neutral-950 text-sm">1. Secure Submissions</h3>
              <p>
                Submissions over TLS 1.3 with client-side SHA-256 pre-hashing ensure zero intermediary tampering. Official communication can be conducted securely via <code>support@infotrust.ng</code>.
              </p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 sm:px-6 border-t border-neutral-100 bg-neutral-50 flex items-center justify-between">
          <span className="text-[11px] text-neutral-500 font-mono">
            Last Updated: November 2026 · infoTrust Foundation
          </span>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-neutral-900 hover:bg-neutral-800 text-white rounded-xl text-xs font-semibold transition-colors cursor-pointer"
          >
            Close Framework
          </button>
        </div>
      </div>
    </div>
  );
};
