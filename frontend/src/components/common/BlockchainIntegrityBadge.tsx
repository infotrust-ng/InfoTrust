import React, { useState } from 'react';
import { CheckCircle2, Clock3, ExternalLink, Loader2, ShieldCheck, X, XCircle } from 'lucide-react';
import type { ReportVerificationResult } from '../../services/api';
import { useSay } from '../../context/AccessibilityContext';
import { describeAnchor } from '../../services/chainNetworks';

export type IntegrityStatus = 'PENDING' | 'SUBMITTED' | 'CONFIRMED' | 'FAILED' | 'UNAVAILABLE';

export interface MerkleProofPackage {
  report_hash?: string;
  merkle_root?: string;
  batch_id?: string;
  transaction_hash?: string;
  block_number?: number;
  chain_id?: number;
  contract_address?: string;
  confirmation_status?: string;
  leaf_index?: number;
  leaf_count?: number;
  proof?: {
    siblings?: string[];
    directions?: string[];
  };
}

interface BlockchainIntegrityBadgeProps {
  status: IntegrityStatus;
  proofPackage?: MerkleProofPackage | null;
  calculatedHash?: string;
  verification?: ReportVerificationResult | null;
  verificationError?: string | null;
  verifying?: boolean;
  onVerify: () => void;
}

const styles: Record<IntegrityStatus, string> = {
  PENDING: 'bg-amber-50 text-amber-800 border-amber-200',
  SUBMITTED: 'bg-blue-50 text-blue-800 border-blue-200',
  CONFIRMED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  FAILED: 'bg-red-50 text-red-800 border-red-200',
  UNAVAILABLE: 'bg-neutral-100 text-neutral-700 border-neutral-200',
};

function compact(value?: string) {
  if (!value) return 'Not available';
  return value.length > 30 ? `${value.slice(0, 16)}…${value.slice(-10)}` : value;
}

export const BlockchainIntegrityBadge: React.FC<BlockchainIntegrityBadgeProps> = ({
  status,
  proofPackage,
  calculatedHash,
  verification,
  verificationError,
  verifying,
  onVerify,
}) => {
  const say = useSay();
  const [open, setOpen] = useState(false);
  const confirmed = status === 'CONFIRMED';
  const transactionHash = proofPackage?.transaction_hash;
  const anchor = describeAnchor(proofPackage);
  const networkLabel = anchor.networkName ?? 'an unrecognised network';
  const verified = verification?.hash_matches && verification.outcome === 'PROOF_VALID_OFFLINE';

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold cursor-pointer ${styles[status]}`}
        aria-label={`Blockchain integrity status: ${status}`}
      >
        {confirmed ? <ShieldCheck className="h-3.5 w-3.5" /> : <Clock3 className="h-3.5 w-3.5" />}
        {say(`Blockchain ${status}`)}
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-neutral-950/50 p-4" role="dialog" aria-modal="true">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-neutral-200 bg-white shadow-2xl">
            <div className="flex items-start justify-between border-b border-neutral-200 p-5">
              <div>
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-5 w-5 text-emerald-600" />
                  <h2 className="text-base font-bold text-neutral-950">{say('Blockchain Integrity Proof')}</h2>
                </div>
                <p className="mt-1 text-xs text-neutral-500">
                  {say('Integrity confirms publication history; it does not prove that a claim is true.')}
                </p>
              </div>
              <button type="button" onClick={() => setOpen(false)} className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100 cursor-pointer" aria-label="Close proof dialog">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-5 p-5 text-xs">
              <div className={`rounded-xl border p-3 ${styles[status]}`}>
                <div className="font-semibold">Anchor status: {status}</div>
                <div className="mt-1 opacity-80">
                  {status === 'PENDING' && say('The report is published while its anchor waits for batching.')}
                  {status === 'SUBMITTED' && say('The Merkle root was submitted and is awaiting confirmation depth.')}
                  {status === 'CONFIRMED' && `The report proof is included in a confirmed anchor on ${networkLabel}.`}
                  {status === 'FAILED' && say('The anchoring attempt failed and requires an operator retry.')}
                  {status === 'UNAVAILABLE' && say('Blockchain proof data is currently unavailable.')}
                </div>
              </div>

              {proofPackage && (
                <div
                  className={`rounded-xl border p-3 ${anchor.kind === 'production' && anchor.contractRecognised ? 'border-neutral-200 bg-neutral-50 text-neutral-800' : 'border-amber-200 bg-amber-50 text-amber-900'}`}
                  data-testid="anchor-network-notice"
                >
                  <div className="font-semibold">Network: {anchor.networkName ?? 'Unrecognised'}{anchor.chainId !== null ? ` (chain ID ${anchor.chainId})` : ''}</div>
                  <div className="mt-1 opacity-90">{anchor.notice}</div>
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {[
                  ['Report hash', proofPackage?.report_hash],
                  ['Merkle root', proofPackage?.merkle_root],
                  ['Transaction hash', transactionHash],
                  ['Block number', proofPackage?.block_number?.toString()],
                  ['Leaf position', proofPackage?.leaf_index !== undefined ? `${proofPackage.leaf_index + 1} of ${proofPackage.leaf_count}` : undefined],
                  ['Chain ID', proofPackage?.chain_id?.toString()],
                  ['Contract address', anchor.contractAddress ?? undefined],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl border border-neutral-200 bg-neutral-50 p-3">
                    <div className="text-[10px] font-semibold uppercase tracking-wide text-neutral-500">{label}</div>
                    <div className="mt-1 break-all font-mono text-[11px] text-neutral-800" title={value}>{compact(value)}</div>
                  </div>
                ))}
              </div>

              {proofPackage?.proof && (
                <div className="rounded-xl border border-neutral-200 p-3">
                  <div className="font-semibold text-neutral-900">Merkle inclusion path</div>
                  {proofPackage.proof.siblings?.length ? (
                    <ol className="mt-2 space-y-1.5 font-mono text-[11px] text-neutral-600">
                      {proofPackage.proof.siblings.map((sibling, index) => (
                        <li key={`${sibling}-${index}`} className="break-all rounded bg-neutral-50 px-2 py-1.5">
                          {index + 1}. {proofPackage.proof?.directions?.[index] || 'sibling'} — {sibling}
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="mt-1 text-neutral-500">Single-leaf batch; no sibling hashes are required.</p>
                  )}
                </div>
              )}

              <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="font-semibold text-neutral-900">{say('Verify this report')}</div>
                    <div className="mt-0.5 text-[11px] text-neutral-500">
                      {say('Recompute the manifest hash and validate its stored Merkle proof.')}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={onVerify}
                    disabled={verifying || !proofPackage}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3 py-2 font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
                  >
                    {verifying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                    {say('Verify Report')}
                  </button>
                </div>

                {(verification || verificationError) && (
                  <div className={`mt-3 flex items-start gap-2 rounded-lg border p-2.5 ${verified ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-red-200 bg-red-50 text-red-900'}`}>
                    {verified ? <CheckCircle2 className="mt-0.5 h-4 w-4 flex-none" /> : <XCircle className="mt-0.5 h-4 w-4 flex-none" />}
                    <div>
                      <div className="font-semibold">{verified ? say('Proof and manifest hash match') : say('Verification did not pass')}</div>
                      <div className="mt-0.5 text-[11px]">
                        {verificationError || verification?.outcome}
                        {verification && !verification.independently_verified && ' — offline proof check; use the network\'s block explorer for independent chain confirmation.'}
                      </div>
                      {calculatedHash && <div className="mt-1 break-all font-mono text-[10px]">Browser hash: {calculatedHash}</div>}
                    </div>
                  </div>
                )}
              </div>

              {(anchor.transactionUrl || anchor.contractUrl) && (
                <div className="flex flex-wrap gap-4">
                  {anchor.transactionUrl && (
                    <a href={anchor.transactionUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-semibold text-blue-700 hover:text-blue-900">
                      View transaction on {anchor.networkName} explorer
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                  {anchor.contractUrl && (
                    <a href={anchor.contractUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-semibold text-blue-700 hover:text-blue-900">
                      View contract
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
};
