/**
 * Turns the model's scores (one every 80 ms) into wakes. A wake needs several scores
 * in a row above the threshold, then nothing more for a short cool-down.
 * The defaults are the settings measured in wakeword/README.md (v2 model, 6 December 2026).
 */
export interface WakeSettings {
  threshold: number;
  patience: number;
  cooldownMs: number;
}

export const WAKE_SETTINGS: WakeSettings = { threshold: 0.8, patience: 3, cooldownMs: 2000 };

export class WakeGate {
  private consecutive = 0;
  private nextWake = -Infinity;
  private readonly settings: WakeSettings;

  constructor(settings: WakeSettings = WAKE_SETTINGS) {
    this.settings = settings;
  }

  /** True when this score completes a wake. */
  accept(score: number, now: number): boolean {
    const counts = now >= this.nextWake && score > this.settings.threshold && score <= 1;
    this.consecutive = counts ? this.consecutive + 1 : 0;
    if (this.consecutive < this.settings.patience) return false;
    this.consecutive = 0;
    this.nextWake = now + this.settings.cooldownMs;
    return true;
  }
}
