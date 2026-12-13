import React, { useState } from 'react';
import { LabelBadge } from '../common/LabelBadge';
import { calculateCanonicalHash } from '../../services/crypto';
import {
  RotateCcw,
  ArrowRight,
  ShieldCheck,
  ShieldAlert,
} from 'lucide-react';

export const LiveDemoView: React.FC = () => {
  const [currentStep, setCurrentStep] = useState(1);
  const [tamperedWord, setTamperedWord] = useState('');
  const [isTamperingActive, setIsTamperingActive] = useState(false);
  const [tamperedHash, setTamperedHash] = useState('');

  const demoSubmission = {
    type: 'text',
    text: 'INEC National Commissioner announces immediate postponement of gubernatorial elections across Edo and Ondo states.',
  };

  const demoExtraction = {
    claim_text: 'INEC announced postponement of off-cycle elections in Edo and Ondo states.',
    normalized: 'inec postpones edo ondo elections',
  };

  const demoEvidence = [
    {
      source: 'INEC Press Portal',
      excerpt: 'The Independent National Electoral Commission has NOT postponed elections in any state. All polls remain on schedule.',
      direction: 'contradicts',
    },
    {
      source: 'Premium Times Fact Check Desk',
      excerpt: 'Fact check confirms viral graphic claiming delay is forged.',
      direction: 'contradicts',
    },
  ];

  const demoReport = {
    report_id: 'rep-edo-ondo-2026',
    version: 1,
    claim: demoExtraction.claim_text,
    label: 'CONTRADICTED',
    summary: 'Official INEC records and statements confirm all off-cycle elections remain strictly on schedule. The notice is fabricated.',
    canonical_hash: '8f72a4c9b01283e76a541098de231fc7b90123efca45781290348712bcfe123a',
  };

  const handleTamperWord = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setTamperedWord(val);
    if (!val) {
      setIsTamperingActive(false);
      return;
    }
    setIsTamperingActive(true);
    const altered = {
      ...demoReport,
      summary: demoReport.summary.replace('Official', val),
    };
    const newHash = await calculateCanonicalHash(altered);
    setTamperedHash(newHash);
  };

  const steps = [
    'Submission',
    'Extraction',
    'Evidence',
    'AI Policy',
    'Review',
    'Publication',
    'Tamper Test',
  ];

  return (
    <div className="space-y-6 w-full">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-neutral-200">
        <div>
          <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Walkthrough</h1>
          <p className="text-xs text-neutral-500 mt-0.5">
            End-to-end verification and cryptographic audit flow.
          </p>
        </div>

        <button
          onClick={() => {
            setCurrentStep(1);
            setIsTamperingActive(false);
            setTamperedWord('');
          }}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-neutral-200 rounded-lg text-neutral-700 hover:bg-neutral-50 transition-colors cursor-pointer self-start sm:self-center"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>Restart</span>
        </button>
      </div>

      {/* Stepper */}
      <div className="grid grid-cols-7 gap-1.5 p-1 bg-neutral-100 rounded-xl text-xs font-medium">
        {steps.map((title, idx) => {
          const num = idx + 1;
          const isCurrent = currentStep === num;
          const isPassed = currentStep > num;
          return (
            <button
              key={num}
              onClick={() => setCurrentStep(num)}
              className={`py-1.5 rounded-lg text-center transition-all cursor-pointer ${
                isCurrent
                  ? 'bg-neutral-900 text-white font-semibold'
                  : isPassed
                  ? 'bg-white text-neutral-900 font-medium'
                  : 'text-neutral-600 hover:text-neutral-900'
              }`}
            >
              <div className="text-[10px] opacity-70">Step {num}</div>
              <div className="text-[11px] truncate">{title}</div>
            </button>
          );
        })}
      </div>

      {/* Body */}
      <div className="bg-white rounded-2xl border border-neutral-200 shadow-xs p-5 space-y-4 text-xs">
        {currentStep === 1 && (
          <div className="space-y-3">
            <span className="text-[10px] font-semibold text-neutral-500 uppercase">Input Received</span>
            <div className="p-4 bg-neutral-50 rounded-xl border border-neutral-200 text-neutral-900 italic font-medium leading-relaxed">
              "{demoSubmission.text}"
            </div>
          </div>
        )}

        {currentStep === 2 && (
          <div className="space-y-3">
            <span className="text-[10px] font-semibold text-neutral-500 uppercase">Extracted Claim</span>
            <div className="p-4 bg-neutral-50 rounded-xl border border-neutral-200 space-y-1">
              <div className="font-semibold text-neutral-900 text-sm">"{demoExtraction.claim_text}"</div>
              <div className="text-[11px] text-neutral-500 font-mono">Normalized: {demoExtraction.normalized}</div>
            </div>
          </div>
        )}

        {currentStep === 3 && (
          <div className="space-y-3">
            <span className="text-[10px] font-semibold text-neutral-500 uppercase">Retrieved Evidence</span>
            <div className="space-y-2">
              {demoEvidence.map((e, idx) => (
                <div key={idx} className="p-3 bg-neutral-50 rounded-xl border border-neutral-200 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-neutral-900">{e.source}</span>
                    <span className="text-[10px] font-medium text-red-800 bg-red-50 border border-red-200 px-2 py-0.2 rounded-full uppercase">
                      {e.direction}
                    </span>
                  </div>
                  <p className="text-neutral-700 italic">"{e.excerpt}"</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {currentStep === 4 && (
          <div className="space-y-3">
            <span className="text-[10px] font-semibold text-neutral-500 uppercase">Model & Governance Policy</span>
            <div className="p-4 bg-neutral-50 rounded-xl border border-neutral-200 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-neutral-900">Evidence-grounded assessment:</span>
                <LabelBadge label="CONTRADICTED" size="sm" />
              </div>
              <p className="text-neutral-600">
                Primary evidence refutes claim. High impact election timetable policy routes case to human reviewer for approval.
              </p>
            </div>
          </div>
        )}

        {currentStep === 5 && (
          <div className="space-y-3">
            <span className="text-[10px] font-semibold text-neutral-500 uppercase">Reviewer Audit</span>
            <div className="p-4 bg-neutral-900 text-white rounded-xl space-y-1.5">
              <div className="font-semibold text-emerald-400">Decision: Approved</div>
              <p className="text-neutral-300">
                Verified against official INEC Press Release. Fabricated claims refuted with primary evidence.
              </p>
            </div>
          </div>
        )}

        {currentStep === 6 && (
          <div className="space-y-3">
            <span className="text-[10px] font-semibold text-neutral-500 uppercase">Published Report</span>
            <div className="p-4 bg-neutral-50 rounded-xl border border-neutral-200 space-y-2">
              <LabelBadge label={demoReport.label} size="md" />
              <p className="font-semibold text-neutral-900 text-sm">"{demoReport.summary}"</p>
              <div className="font-mono text-[11px] text-neutral-500 break-all">
                SHA-256: {demoReport.canonical_hash}
              </div>
            </div>
          </div>
        )}

        {currentStep === 7 && (
          <div className="space-y-4">
            <div
              className={`p-3.5 rounded-xl border flex items-center gap-3 ${
                !isTamperingActive
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : 'bg-red-50 border-red-200 text-red-900'
              }`}
            >
              {!isTamperingActive ? (
                <ShieldCheck className="w-5 h-5 text-emerald-600 flex-shrink-0" />
              ) : (
                <ShieldAlert className="w-5 h-5 text-red-600 flex-shrink-0" />
              )}
              <div>
                <div className="font-semibold">
                  {!isTamperingActive ? 'Cryptographic Hash Valid' : 'Hash Mismatch Detected'}
                </div>
                <div className="opacity-80 text-[11px]">
                  {!isTamperingActive
                    ? 'Report exactly matches registered ledger fingerprint.'
                    : 'Modifying a character altered the SHA-256 digest.'}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <label className="text-[11px] font-semibold text-neutral-700">
                Replace "Official" with another word:
              </label>
              <input
                type="text"
                placeholder="Type here to alter text..."
                value={tamperedWord}
                onChange={handleTamperWord}
                className="w-full p-2 border rounded-lg"
              />
            </div>

            <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
              <div className="p-2.5 bg-neutral-100 rounded-lg">
                <div className="text-[10px] text-neutral-500 uppercase">Anchored:</div>
                <div className="truncate text-neutral-800">{demoReport.canonical_hash}</div>
              </div>
              <div className={`p-2.5 rounded-lg ${!isTamperingActive ? 'bg-neutral-100' : 'bg-red-50 text-red-900'}`}>
                <div className="text-[10px] text-neutral-500 uppercase">Recalculated:</div>
                <div className="truncate font-semibold">{!isTamperingActive ? demoReport.canonical_hash : tamperedHash}</div>
              </div>
            </div>
          </div>
        )}

        {/* Stepper Footer */}
        <div className="flex items-center justify-between pt-3 border-t border-neutral-100">
          <button
            onClick={() => setCurrentStep(p => Math.max(1, p - 1))}
            disabled={currentStep === 1}
            className="px-3 py-1 border rounded-lg disabled:opacity-30 cursor-pointer"
          >
            Back
          </button>
          <span className="text-neutral-500 text-[11px]">
            {currentStep} / {steps.length}
          </span>
          <button
            onClick={() => setCurrentStep(p => Math.min(steps.length, p + 1))}
            disabled={currentStep === steps.length}
            className="px-3 py-1 bg-neutral-900 text-white rounded-lg disabled:opacity-30 cursor-pointer"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
};
