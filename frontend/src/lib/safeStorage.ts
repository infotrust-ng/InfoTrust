/**
 * localStorage access that never throws. Browsers can deny storage entirely
 * (Brave/Safari strict privacy modes, blocked site data, quota exhaustion), and a
 * thrown SecurityError during React initialisation would otherwise blank the page.
 */
export const safeStorage = {
  get(key: string): string | null {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key: string, value: string): void {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      // Storage unavailable: the preference simply is not persisted.
    }
  },
  remove(key: string): void {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // Storage unavailable: nothing to remove.
    }
  },
  getJson<T>(key: string, isValid: (value: unknown) => value is T): T | null {
    const raw = safeStorage.get(key);
    if (raw === null) return null;
    try {
      const parsed: unknown = JSON.parse(raw);
      return isValid(parsed) ? parsed : null;
    } catch {
      return null;
    }
  },
};
