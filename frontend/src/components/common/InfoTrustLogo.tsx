import React from 'react';

interface InfoTrustLogoProps {
  size?: 'sm' | 'md' | 'lg' | 'xl';
  showWordmark?: boolean;
  className?: string;
  inverted?: boolean;
}

export const VeriFyLogo: React.FC<InfoTrustLogoProps> = ({
  size = 'md',
  showWordmark = false,
  className = '',
  inverted = false,
}) => {
  const iconSizes = {
    sm: 'w-6 h-6',
    md: 'w-8 h-8',
    lg: 'w-11 h-11',
    xl: 'w-14 h-14',
  }[size];

  const wordmarkSizes = {
    sm: 'text-sm font-bold tracking-tight',
    md: 'text-base font-bold tracking-tight',
    lg: 'text-2xl font-bold tracking-tight',
    xl: 'text-4xl sm:text-5xl font-extrabold tracking-tight',
  }[size];

  return (
    <div className={`inline-flex items-center gap-2 select-none ${className}`}>
      {/* Precision Geometric Trust Seal Icon */}
      <div
        className={`${iconSizes} rounded-xl sm:rounded-2xl flex items-center justify-center flex-shrink-0 transition-transform ${
          inverted
            ? 'bg-white text-emerald-800 shadow-xs'
            : 'bg-emerald-700 text-white shadow-xs'
        }`}
        aria-hidden="true"
      >
        <svg
          viewBox="0 0 32 32"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="w-3/5 h-3/5"
        >
          {/* Outer precision geometric hexagon/vault path */}
          <path
            d="M16 3L27 9V17C27 23.5 22.3 28.5 16 30C9.7 28.5 5 23.5 5 17V9L16 3Z"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          {/* Centered precision verification check & information pillar */}
          <path
            d="M11 16.5L14.5 20L21.5 12.5"
            stroke="currentColor"
            strokeWidth="2.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>

      {showWordmark && (
        <span className={`${wordmarkSizes} ${inverted ? 'text-white' : 'text-neutral-950'}`}>
          info<span className={inverted ? 'text-emerald-300 font-black' : 'text-emerald-700 font-black'}>Trust</span>
        </span>
      )}
    </div>
  );
};

export const InfoTrustLogo = VeriFyLogo;
