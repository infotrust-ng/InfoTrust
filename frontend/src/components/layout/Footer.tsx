import React from 'react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-white border-t border-neutral-200 py-5 text-xs text-neutral-400 mt-auto">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-neutral-800">
            Electoral Information Platform
          </span>
          <span className="text-neutral-300">&bull;</span>
          <span>Nigeria 2026 Elections</span>
        </div>
        <div className="flex items-center gap-4 text-[11px] text-neutral-400 font-mono">
          <span>SHA-256 Audit Anchors</span>
          <span>&bull;</span>
          <span>FastAPI + PostgreSQL</span>
          <span>&bull;</span>
          <span>Nonpartisan</span>
        </div>
      </div>
    </footer>
  );
};
