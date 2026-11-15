import React from 'react';

interface EndpointPillProps {
  method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  endpoint: string;
  className?: string;
}

export const EndpointPill: React.FC<EndpointPillProps> = ({ method, endpoint, className = '' }) => {
  return (
    <div className={`inline-flex items-center gap-1.5 font-mono text-[11px] text-neutral-600 bg-neutral-100 px-2 py-0.5 rounded-md border border-neutral-200 select-all ${className}`}>
      <span className="font-semibold text-neutral-900">{method}</span>
      <span className="text-neutral-500 truncate">{endpoint}</span>
    </div>
  );
};
