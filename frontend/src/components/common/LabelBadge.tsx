import React from 'react';
import { VerificationLabel } from '../../types/api';
import { CheckCircle2, XCircle, AlertCircle, Clock, HelpCircle, Eye } from 'lucide-react';

interface LabelBadgeProps {
  label: VerificationLabel | string;
  size?: 'sm' | 'md' | 'lg';
  showDescription?: boolean;
}

export const LABEL_CONFIG: Record<
  string,
  {
    bg: string;
    text: string;
    border: string;
    dot: string;
    icon: React.ElementType;
    title: string;
    description: string;
  }
> = {
  SUPPORTED: {
    bg: 'bg-emerald-50',
    text: 'text-emerald-800',
    border: 'border-emerald-200',
    dot: 'bg-emerald-600',
    icon: CheckCircle2,
    title: 'Supported',
    description: 'Corroborated by verified public evidence.',
  },
  CONTRADICTED: {
    bg: 'bg-red-50',
    text: 'text-red-800',
    border: 'border-red-200',
    dot: 'bg-red-600',
    icon: XCircle,
    title: 'Contradicted',
    description: 'Refuted by verified public evidence.',
  },
  PARTIALLY_SUPPORTED: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-800',
    border: 'border-neutral-200',
    dot: 'bg-neutral-600',
    icon: AlertCircle,
    title: 'Partially Supported',
    description: 'Some parts verified; other elements unproven.',
  },
  MISLEADING_CONTEXT: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-800',
    border: 'border-neutral-200',
    dot: 'bg-neutral-600',
    icon: AlertCircle,
    title: 'Misleading Context',
    description: 'Authentic material shown with inaccurate framing.',
  },
  OUTDATED: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-800',
    border: 'border-neutral-200',
    dot: 'bg-neutral-500',
    icon: Clock,
    title: 'Outdated',
    description: 'Superseded by newer official policies.',
  },
  UNVERIFIED: {
    bg: 'bg-neutral-50',
    text: 'text-neutral-600',
    border: 'border-neutral-200',
    dot: 'bg-neutral-400',
    icon: HelpCircle,
    title: 'Unverified',
    description: 'Unable to establish veracity from current sources.',
  },
  INSUFFICIENT_EVIDENCE: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-700',
    border: 'border-neutral-200',
    dot: 'bg-neutral-500',
    icon: HelpCircle,
    title: 'Insufficient Evidence',
    description: 'Available evidence is too limited for a conclusion.',
  },
  REVIEW_REQUIRED: {
    bg: 'bg-neutral-900',
    text: 'text-white',
    border: 'border-neutral-900',
    dot: 'bg-white',
    icon: Eye,
    title: 'Review Required',
    description: 'Requires sign-off from human fact-checkers.',
  },
};

export const LabelBadge: React.FC<LabelBadgeProps> = ({ label, size = 'md', showDescription = false }) => {
  const config = LABEL_CONFIG[label] || {
    bg: 'bg-neutral-100',
    text: 'text-neutral-800',
    border: 'border-neutral-200',
    dot: 'bg-neutral-500',
    icon: HelpCircle,
    title: label,
    description: 'Status label',
  };

  const sizeClasses = {
    sm: 'text-[11px] px-2 py-0.5 gap-1.5 font-medium',
    md: 'text-xs px-2.5 py-1 gap-1.5 font-semibold',
    lg: 'text-sm px-3.5 py-1.5 gap-2 font-bold',
  }[size];

  return (
    <div className="inline-flex flex-col items-start gap-0.5">
      <span
        className={`inline-flex items-center rounded-full border tracking-tight ${config.bg} ${config.text} ${config.border} ${sizeClasses}`}
        title={config.description}
      >
        <span className={`w-1.5 h-1.5 rounded-full ${config.dot}`} />
        <span>{config.title}</span>
      </span>
      {showDescription && (
        <span className="text-[11px] text-neutral-500">{config.description}</span>
      )}
    </div>
  );
};
