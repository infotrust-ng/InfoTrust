import React from 'react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-white border-t border-neutral-200 py-5 text-xs text-neutral-400 mt-auto">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-neutral-800">
            infoTrust
          </span>
          <span className="text-neutral-300">&bull;</span>
          <span>Nigeria 2026</span>
        </div>
        <div className="flex items-center gap-4 text-[11px] text-neutral-400 font-mono">
          <span>Arbitrum Sepolia: 421614</span>
          <span>&bull;</span>
          <span>RFC 8785 Canonical Anchors</span>
        </div>
      </div>
    </footer>
  );
};
