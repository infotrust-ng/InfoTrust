import React from 'react';
import { SubmissionStatus } from '../../types/api';
import { Loader2, CheckCircle2, XCircle, Clock, AlertCircle } from 'lucide-react';

interface StatusBadgeProps {
  status: SubmissionStatus | string;
  size?: 'sm' | 'md';
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, size = 'md' }) => {
  const getStyles = () => {
    switch (status) {
      case 'completed':
        return {
          bg: 'bg-emerald-50 text-emerald-800 border-emerald-300 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-700',
          icon: CheckCircle2,
          label: 'Completed',
          description: 'Submission fully verified and completed',
        };
      case 'rejected':
        return {
          bg: 'bg-rose-50 text-rose-800 border-rose-300 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-700',
          icon: XCircle,
          label: 'Rejected',
          description: 'Submission rejected after review',
        };
      case 'failed':
        return {
          bg: 'bg-rose-50 text-rose-800 border-rose-300 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-700',
          icon: AlertCircle,
          label: 'Failed',
          description: 'Processing failed',
        };
      case 'validating':
      case 'processing':
        return {
          bg: 'bg-neutral-100 text-neutral-800 border-neutral-300',
          icon: Loader2,
          spin: true,
          label: status === 'validating' ? 'Validating' : 'Processing',
          description: 'Processing in verification pipeline',
        };
      case 'awaiting_review':
        return {
          bg: 'bg-neutral-900 text-white border-neutral-900',
          icon: Clock,
          label: 'In Review',
          description: 'Awaiting human reviewer assessment',
        };
      case 'received':
      case 'queued':
      default:
        return {
          bg: 'bg-neutral-100 text-neutral-700 border-neutral-300',
          icon: Clock,
          label: status.replace('_', ' '),
          description: 'Queued for processing',
        };
    }
  };

  const style = getStyles();
  const sizeClasses = size === 'sm' ? 'text-[11px] px-2.5 py-0.5' : 'text-xs px-3 py-1 font-medium';
  const IconComponent = style.icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border capitalize tracking-tight ${style.bg} ${sizeClasses}`}
      role="status"
      aria-label={`Status: ${style.label}. ${style.description}`}
      title={style.description}
    >
      <IconComponent
        className={`w-3 h-3 flex-shrink-0 ${style.spin ? 'animate-spin' : ''}`}
        aria-hidden="true"
      />
      <span>{style.label}</span>
    </span>
  );
};
