import React, { useSyncExternalStore } from 'react';
import type { HandsFree, HandsFreeState } from '../../services/wake/handsFree';

const STATUS: Record<HandsFreeState, string> = {
  off: 'Turn on to open voice by saying “InfoTrust”, without tapping.',
  'waiting-for-tap': 'Tap anywhere on the page to start listening for “InfoTrust”.',
  loading: 'Getting ready…',
  listening: 'Listening for “InfoTrust” on this device.',
  paused: 'On. Listening for “InfoTrust” resumes when you close voice.',
  denied: 'The microphone is blocked. Allow it in your browser’s site settings, then turn this on again.',
  unsupported: 'Hands-free does not work in this browser. Use the Talk button.',
  failed: 'Hands-free stopped. Turn it off and on to try again.',
};

/**
 * Off by default. While on, the microphone stays open whenever InfoTrust is on screen
 * and voice is closed; the sound is checked on this device and sent nowhere.
 */
export const HandsFreeSwitch: React.FC<{ handsFree: HandsFree }> = ({ handsFree }) => {
  const state = useSyncExternalStore(handsFree.subscribe, handsFree.getState);
  const on = handsFree.isEnabled();
  return (
    <div className="voice-hands-free" data-state={state}>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-describedby="hands-free-status hands-free-privacy"
        className="voice-hands-free__switch"
        onClick={() => handsFree.setEnabled(!on)}
      >
        <span className="voice-hands-free__track" aria-hidden="true">
          <span className="voice-hands-free__thumb" />
        </span>
        <span>Hands-free</span>
      </button>
      <p id="hands-free-status" className="voice-hands-free__status" aria-live="polite">
        {STATUS[state]}
      </p>
      <p id="hands-free-privacy" className="voice-hands-free__privacy">
        While on, the microphone stays open when InfoTrust is on screen. The sound is checked on this device
        only, and nothing is sent until you hear the tone. It misses about 1 in 4 wakes, so the Talk button
        still works.
      </p>
    </div>
  );
};
