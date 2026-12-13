import React from 'react';
import type { VoicePhase } from '../../services/voiceSession';

const ORB_LABEL: Record<VoicePhase, string> = {
  checking: 'Voice, checking the service',
  idle: 'Voice, ready',
  requesting: 'Voice, waiting for microphone permission',
  listening: 'Voice, listening',
  thinking: 'Voice, checking approved sources',
  speaking: 'Voice, speaking the answer',
  error: 'Voice, needs attention',
  unavailable: 'Voice unavailable',
};

interface VoiceOrbProps {
  phase: VoicePhase;
  /** 0..1 live amplitude from the microphone or the answer audio. */
  level: number;
  onClick?: () => void;
  disabled?: boolean;
  size?: 'hero' | 'compact';
}

/**
 * The orb is the interface: its `data-phase` mirrors the real controller state
 * and its scale follows `--voice-level`, so it moves only when there is voice.
 */
export const VoiceOrb: React.FC<VoiceOrbProps> = ({ phase, level, onClick, disabled = false, size = 'hero' }) => {
  const clamped = Math.max(0, Math.min(1, Number.isFinite(level) ? level : 0));
  const levelStyle = { '--voice-level': clamped.toFixed(3) } as React.CSSProperties;
  return (
    <div className="voice-orb-wrap" data-phase={phase} style={levelStyle}>
      <span className="voice-ring" aria-hidden="true" />
      <span className="voice-ring" aria-hidden="true" />
      <span className="voice-ring" aria-hidden="true" />
      <button
        type="button"
        className="voice-orb"
        data-phase={phase}
        data-size={size}
        data-testid="voice-orb"
        data-level={clamped.toFixed(3)}
        style={levelStyle}
        aria-label={ORB_LABEL[phase]}
        aria-pressed={phase === 'listening' || phase === 'speaking'}
        onClick={onClick}
        disabled={disabled}
      />
    </div>
  );
};
