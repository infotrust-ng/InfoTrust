import React from 'react';
import { VerificationLabel } from '../../types/api';
import { useAccessibility } from '../../context/AccessibilityContext';
import { LABEL_MEANINGS } from '../../lib/plainLanguage';
import { CheckCircle2, XCircle, AlertCircle, Clock, HelpCircle, Eye } from 'lucide-react';

interface LabelBadgeProps {
  label: VerificationLabel | string;
  size?: 'sm' | 'md' | 'lg';
  showDescription?: boolean;
  /** Always show the official label name, for reviewers who have to choose one. */
  exact?: boolean;
}

export const LABEL_CONFIG: Record<
  string,
  {
    bg: string;
    text: string;
    border: string;
    dot: string;
    icon: React.ElementType;
    symbol: string;
    title: string;
    description: string;
  }
> = {
  SUPPORTED: {
    bg: 'bg-emerald-50 dark:bg-emerald-950/40',
    text: 'text-emerald-800 dark:text-emerald-300',
    border: 'border-emerald-300 dark:border-emerald-700',
    dot: 'bg-emerald-600',
    icon: CheckCircle2,
    symbol: '✓',
    title: 'Supported',
    description: 'Corroborated by verified public evidence.',
  },
  CONTRADICTED: {
    bg: 'bg-rose-50 dark:bg-rose-950/40',
    text: 'text-rose-800 dark:text-rose-300',
    border: 'border-rose-300 dark:border-rose-700',
    dot: 'bg-rose-600',
    icon: XCircle,
    symbol: '✗',
    title: 'Contradicted',
    description: 'Refuted by verified public evidence.',
  },
  PARTIALLY_SUPPORTED: {
    bg: 'bg-amber-50 dark:bg-amber-950/40',
    text: 'text-amber-900 dark:text-amber-300',
    border: 'border-amber-300 dark:border-amber-700',
    dot: 'bg-amber-600',
    icon: AlertCircle,
    symbol: '⚠',
    title: 'Partially Supported',
    description: 'Some parts verified; other elements unproven.',
  },
  MISLEADING_CONTEXT: {
    bg: 'bg-amber-50 dark:bg-amber-950/40',
    text: 'text-amber-900 dark:text-amber-300',
    border: 'border-amber-300 dark:border-amber-700',
    dot: 'bg-amber-600',
    icon: AlertCircle,
    symbol: '⚠',
    title: 'Misleading Context',
    description: 'Authentic material shown with inaccurate framing.',
  },
  OUTDATED: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-800',
    border: 'border-neutral-300',
    dot: 'bg-neutral-500',
    icon: Clock,
    symbol: '🕒',
    title: 'Outdated',
    description: 'Superseded by newer official policies.',
  },
  UNVERIFIED: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-700',
    border: 'border-neutral-300',
    dot: 'bg-neutral-400',
    icon: HelpCircle,
    symbol: '?',
    title: 'Unverified',
    description: 'Unable to establish veracity from current sources.',
  },
  INSUFFICIENT_EVIDENCE: {
    bg: 'bg-neutral-100',
    text: 'text-neutral-700',
    border: 'border-neutral-300',
    dot: 'bg-neutral-500',
    icon: HelpCircle,
    symbol: '?',
    title: 'Insufficient Evidence',
    description: 'Available evidence is too limited for a conclusion.',
  },
  REVIEW_REQUIRED: {
    bg: 'bg-neutral-900',
    text: 'text-white',
    border: 'border-neutral-900',
    dot: 'bg-white',
    icon: Eye,
    symbol: '👁',
    title: 'Review Required',
    description: 'Requires sign-off from human fact-checkers.',
  },
};

export const LabelBadge: React.FC<LabelBadgeProps> = ({ label, size = 'md', showDescription = false, exact = false }) => {
  const { plainLanguage } = useAccessibility();
  const base = LABEL_CONFIG[label] || {
    bg: 'bg-neutral-100',
    text: 'text-neutral-800',
    border: 'border-neutral-200',
    dot: 'bg-neutral-500',
    icon: HelpCircle,
    symbol: '?',
    title: label,
    description: 'Status label',
  };
  const simple = plainLanguage && !exact ? LABEL_MEANINGS[label] : undefined;
  const config = simple ? { ...base, title: simple.title, description: simple.meaning } : base;

  const sizeClasses = {
    sm: 'text-[11px] px-2.5 py-0.5 gap-1.5 font-medium',
    md: 'text-xs px-3 py-1 gap-1.5 font-semibold',
    lg: 'text-sm px-3.5 py-1.5 gap-2 font-bold',
  }[size];

  const iconSizeClasses = {
    sm: 'w-3 h-3',
    md: 'w-3.5 h-3.5',
    lg: 'w-4 h-4',
  }[size];

  const IconComponent = config.icon;

  return (
    <div
      className="inline-flex flex-col items-start gap-0.5"
      role="status"
      aria-label={`Verification verdict: ${config.title}. ${config.description}`}
    >
      <span
        className={`inline-flex items-center rounded-full border tracking-tight ${config.bg} ${config.text} ${config.border} ${sizeClasses}`}
        title={config.description}
      >
        <IconComponent className={`${iconSizeClasses} flex-shrink-0`} aria-hidden="true" />
        <span>{config.title}</span>
      </span>
      {showDescription && (
        <span className="text-[11px] text-neutral-500">{config.description}</span>
      )}
    </div>
  );
};
