import { WakeGate, WAKE_SETTINGS, type WakeSettings } from './wakeGate.ts';
import type { WakeFailure, WakeListenerEvents } from './wakeMicrophone.ts';

/**
 * The hands-free switch: while it is on, the page listens on this device for
 * "InfoTrust" and opens voice when it hears it.
 *
 * It listens only while the switch is on, the page is visible and voice is closed.
 * Voice needs the microphone for itself, and a hidden tab should not hold it.
 */
export type HandsFreeState =
  | 'off'
  | 'waiting-for-tap' // switched on in an earlier visit: browsers need a tap before audio starts
  | 'loading'
  | 'listening'
  | 'paused' // voice is open or the page is hidden
  | 'denied'
  | 'unsupported'
  | 'failed';

export type PauseReason = 'voice' | 'hidden';

export interface HandsFreeDeps {
  listen: (signal: AbortSignal, events: WakeListenerEvents) => void;
  now: () => number;
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null;
  /** True once the person has tapped or typed on the page. */
  userActivated: () => boolean;
  settings?: WakeSettings;
}

export const HANDS_FREE_KEY = 'infotrust-hands-free';

const STOPPED: Partial<Record<WakeFailure, HandsFreeState>> = { denied: 'denied', unsupported: 'unsupported' };

export class HandsFree {
  private enabled: boolean;
  private activated: boolean;
  private pauses = new Set<PauseReason>();
  private run: AbortController | null = null;
  private state: HandsFreeState = 'off';
  private listeners = new Set<() => void>();
  private wakeListeners = new Set<() => void>();
  private readonly deps: HandsFreeDeps;

  constructor(deps: HandsFreeDeps) {
    this.deps = deps;
    this.enabled = this.read() === 'on';
    this.activated = deps.userActivated();
    this.sync();
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  getState = () => this.state;

  isEnabled() {
    return this.enabled;
  }

  onWake(listener: () => void) {
    this.wakeListeners.add(listener);
    return () => this.wakeListeners.delete(listener);
  }

  /** Called from the switch itself, which counts as a tap. */
  setEnabled(on: boolean) {
    this.enabled = on;
    this.activated = true;
    this.write(on ? 'on' : null);
    if (!on) this.set('off');
    else if (this.state !== 'listening' && this.state !== 'loading') this.set('off'); // clears an old failure
    this.sync();
  }

  /** The first tap or key press on the page: audio may start now. */
  activate() {
    if (this.activated) return;
    this.activated = true;
    this.sync();
  }

  pause(reason: PauseReason) {
    this.pauses.add(reason);
    this.sync();
  }

  resume(reason: PauseReason) {
    this.pauses.delete(reason);
    this.sync();
  }

  dispose() {
    this.stop();
    this.listeners.clear();
    this.wakeListeners.clear();
  }

  private sync() {
    if (!this.enabled) {
      this.stop();
      return;
    }
    if (this.state === 'denied' || this.state === 'unsupported' || this.state === 'failed') return;
    if (this.pauses.size) {
      this.stop();
      this.set('paused');
      return;
    }
    if (!this.activated) {
      this.set('waiting-for-tap');
      return;
    }
    if (!this.run) this.start();
  }

  private start() {
    const run = new AbortController();
    this.run = run;
    this.set('loading');
    const gate = new WakeGate(this.deps.settings ?? WAKE_SETTINGS);
    const live = () => this.run === run && !run.signal.aborted;
    this.deps.listen(run.signal, {
      onReady: () => {
        if (live()) this.set('listening');
      },
      onScore: (score) => {
        if (!live() || !gate.accept(score, this.deps.now())) return;
        // Let go of the microphone first: voice is about to open it. Listening for
        // "InfoTrust" starts again when voice closes, with resume('voice').
        this.pauses.add('voice');
        this.stop();
        this.set('paused');
        for (const listener of [...this.wakeListeners]) listener();
      },
      onFailure: (reason) => {
        if (!live()) return;
        this.stop();
        const state = STOPPED[reason] ?? 'failed';
        // A refusal or an unsupported browser will not change by itself: switch off.
        if (state !== 'failed') {
          this.enabled = false;
          this.write(null);
        }
        this.set(state);
      },
    });
  }

  private stop() {
    const run = this.run;
    this.run = null;
    run?.abort();
  }

  private set(state: HandsFreeState) {
    if (this.state === state) return;
    this.state = state;
    for (const listener of [...this.listeners]) listener();
  }

  private read() {
    try {
      return this.deps.storage?.getItem(HANDS_FREE_KEY) ?? null;
    } catch {
      return null;
    }
  }

  private write(value: 'on' | null) {
    try {
      if (value) this.deps.storage?.setItem(HANDS_FREE_KEY, value);
      else this.deps.storage?.removeItem(HANDS_FREE_KEY);
    } catch {
      /* private browsing: the switch still works for this visit */
    }
  }
}
