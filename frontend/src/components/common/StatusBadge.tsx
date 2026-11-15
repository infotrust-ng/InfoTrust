import React from 'react';
import { SubmissionStatus } from '../../types/api';
import { Loader2 } from 'lucide-react';

interface StatusBadgeProps {
  status: SubmissionStatus | string;
  size?: 'sm' | 'md';
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, size = 'md' }) => {
  const getStyles = () => {
    switch (status) {
      case 'completed':
        return {
          bg: 'bg-emerald-50 text-emerald-800 border-emerald-200',
          dot: 'bg-emerald-600',
          label: 'Completed',
        };
      case 'rejected':
      case 'failed':
        return {
          bg: 'bg-red-50 text-red-800 border-red-200',
          dot: 'bg-red-600',
          label: status === 'rejected' ? 'Rejected' : 'Failed',
        };
      case 'validating':
      case 'processing':
        return {
          bg: 'bg-neutral-100 text-neutral-800 border-neutral-200',
          label: status === 'validating' ? 'Validating' : 'Processing',
          spin: true,
        };
      case 'awaiting_review':
        return {
          bg: 'bg-neutral-900 text-white border-neutral-900',
          dot: 'bg-white',
          label: 'In Review',
        };
      case 'received':
      case 'queued':
      default:
        return {
          bg: 'bg-neutral-100 text-neutral-700 border-neutral-200',
          dot: 'bg-neutral-400',
          label: status.replace('_', ' '),
        };
    }
  };

  const style = getStyles();
  const sizeClasses = size === 'sm' ? 'text-[11px] px-2 py-0.5' : 'text-xs px-2.5 py-0.5 font-medium';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border capitalize tracking-tight ${style.bg} ${sizeClasses}`}
    >
      {style.spin ? (
        <Loader2 className="w-3 h-3 animate-spin text-neutral-500" />
      ) : (
        <span className={`w-1.5 h-1.5 rounded-full ${style.dot}`} />
      )}
      <span>{style.label}</span>
    </span>
  );
};
