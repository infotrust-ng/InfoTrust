import React from 'react';
import { AlertTriangle } from 'lucide-react';
import type { EvidenceRankingItem } from '../../types/api';

interface Props {
  item: EvidenceRankingItem;
  rank: number;
  total: number;
}

const Bar: React.FC<{ label: string; points: number; max: number }> = ({ label, points, max }) => (
  <div className="space-y-1">
    <div className="flex justify-between text-[11px]">
      <span className="font-semibold text-neutral-700">{label}</span>
      <span className="text-neutral-600 tabular-nums">
        {points}/{max}
      </span>
    </div>
    <div
      className="h-1.5 rounded-full bg-neutral-100 overflow-hidden"
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={points}
    >
      <div className="h-full bg-neutral-900 rounded-full" style={{ width: `${max ? (100 * points) / max : 0}%` }} />
    </div>
  </div>
);

/** Why a pending page ranks where it does. Advice only: approval still means reading it. */
export const RankingBreakdown: React.FC<Props> = ({ item, rank, total }) => {
  const fresh = item.covers.filter(c => c.new).length;
  return (
    <section aria-labelledby="ranking-heading" className="p-3 bg-neutral-50 rounded-xl border border-neutral-100 space-y-3">
      <div className="flex items-baseline justify-between gap-2">
        <h4 id="ranking-heading" className="text-[10px] font-semibold text-neutral-500 uppercase">
          Ranking
        </h4>
        <p className="text-xs text-neutral-700">
          <span className="text-base font-semibold text-neutral-950 tabular-nums">{item.score}</span>
          <span className="text-neutral-500">/100</span>
          <span className="mx-1.5 text-neutral-300" aria-hidden="true">
            ·
          </span>
          Rank {rank} of {total}
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Bar label="Answers voter questions" points={item.coverage_points} max={60} />
        <Bar label="Source quality" points={item.quality_points} max={40} />
      </div>

      {item.flags.length > 0 && (
        <ul className="space-y-1" aria-label="Warnings">
          {item.flags.map(flag => (
            <li key={flag} className="flex gap-1.5 text-[11px] text-amber-900">
              <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0 mt-px text-amber-600" aria-hidden="true" />
              <span>{flag}</span>
            </li>
          ))}
        </ul>
      )}

      <details className="text-[11px] text-neutral-700">
        <summary className="cursor-pointer font-semibold text-neutral-800">
          {item.covers.length > 0
            ? `Answers ${item.covers.length} common question${item.covers.length === 1 ? '' : 's'}` +
              (fresh > 0 ? `, ${fresh} not answered by any page in use` : '')
            : 'How this score was worked out'}
        </summary>
        {item.covers.length > 0 && (
          <ul className="mt-1.5 space-y-1">
            {item.covers.map(c => (
              <li key={c.question} className="flex items-center gap-1.5">
                {c.new ? (
                  <span className="px-1.5 rounded bg-emerald-100 text-emerald-900 text-[10px] font-semibold">New</span>
                ) : (
                  <span className="px-1.5 rounded bg-neutral-200 text-neutral-700 text-[10px]">In use</span>
                )}
                <span>{c.question}</span>
              </li>
            ))}
          </ul>
        )}
        <ul className="mt-2 space-y-0.5 text-neutral-600">
          {item.checks.map(c => (
            <li key={c.label}>
              {c.label}: {c.points}/{c.max}
            </li>
          ))}
        </ul>
      </details>

      <p className="text-[10px] text-neutral-500">
        Advice on what to read first. Approving still means checking the text below.
      </p>
    </section>
  );
};
