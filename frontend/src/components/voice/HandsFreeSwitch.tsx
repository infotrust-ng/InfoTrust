import React, { useSyncExternalStore } from 'react';
import type { HandsFree, HandsFreeState } from '../../services/wake/handsFree';

/** Shown only when the person needs to know or do something; the switch shows on and off. */
const STATUS: Partial<Record<HandsFreeState, string>> = {
  'waiting-for-tap': 'Tap anywhere to start.',
  loading: 'Getting ready…',
  denied: 'Microphone blocked. Allow it in site settings, then turn this on again.',
  unsupported: 'Not available in this browser.',
  failed: 'Stopped. Turn it off and on to try again.',
};

/**
 * Off by default. While on, the microphone stays open whenever InfoTrust is on screen
 * and voice is closed; the sound is checked on this device and sent nowhere. The privacy
 * note is under "Privacy" in the voice screen.
 */
export const HandsFreeSwitch: React.FC<{ handsFree: HandsFree }> = ({ handsFree }) => {
  const state = useSyncExternalStore(handsFree.subscribe, handsFree.getState);
  const on = handsFree.isEnabled();
  const status = STATUS[state];
  return (
    <div className="voice-hands-free" data-state={state}>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-describedby={status ? 'hands-free-status' : undefined}
        className="voice-hands-free__switch"
        title="Open voice by saying “InfoTrust”"
        onClick={() => handsFree.setEnabled(!on)}
      >
        <span className="voice-hands-free__track" aria-hidden="true">
          <span className="voice-hands-free__thumb" />
        </span>
        <span>Hands-free</span>
      </button>
      {status && (
        <p id="hands-free-status" className="voice-hands-free__status" role="status">
          {status}
        </p>
      )}
    </div>
  );
};
