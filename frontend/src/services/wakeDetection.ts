export function wakeSettings(env: Record<string, string | undefined> = {}) {
  function number(key: string, fallback: number, valid: (n: number) => boolean) {
    const raw = env[key]?.trim();
    const value = Number(raw);
    return raw && Number.isFinite(value) && valid(value) ? value : fallback;
  }
  return {
    threshold: number('VITE_WAKE_THRESHOLD', 0.8, n => n >= 0 && n <= 1),
    patience: number('VITE_WAKE_PATIENCE', 3, n => Number.isSafeInteger(n) && n >= 1),
    cooldownMs: number('VITE_WAKE_COOLDOWN_MS', 2000, n => n >= 0),
  };
}

export type WakeSettings = ReturnType<typeof wakeSettings>;

export class WakeGate {
  private consecutive = 0;
  private nextWake = -Infinity;
  private settings: WakeSettings;

  constructor(settings: WakeSettings) { this.settings = settings; }

  resetFrames() { this.consecutive = 0; }

  acceptScore(score: number, now: number) {
    this.consecutive = now >= this.nextWake && score > this.settings.threshold && score <= 1
      ? this.consecutive + 1 : 0;
    return this.consecutive >= this.settings.patience && this.acceptWake(now);
  }

  acceptWake(now: number) {
    if (now < this.nextWake) return false;
    this.nextWake = now + this.settings.cooldownMs;
    this.resetFrames();
    return true;
  }
}
