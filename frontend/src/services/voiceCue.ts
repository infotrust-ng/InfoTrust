/**
 * Short non-speech tones so blind users know when listening starts and stops.
 * Uses the shared, gesture-unlocked AudioContext (see audioContext.ts).
 */
import { outputBus, primeAudioContext } from './audioContext';

export type VoiceCue = 'listen' | 'done' | 'error';

export function makeCuePlayer() {
  const tone = (ctx: AudioContext, freq: number, at: number, dur = 0.09) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, ctx.currentTime + at);
    gain.gain.exponentialRampToValueAtTime(0.15, ctx.currentTime + at + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + at + dur);
    osc.connect(gain).connect(outputBus(ctx));
    osc.start(ctx.currentTime + at);
    osc.stop(ctx.currentTime + at + dur + 0.02);
  };
  return (cue: VoiceCue) => {
    try {
      const ctx = primeAudioContext();
      if (!ctx) return;
      if (cue === 'listen') tone(ctx, 880, 0);
      else if (cue === 'done') {
        tone(ctx, 740, 0);
        tone(ctx, 494, 0.1);
      } else tone(ctx, 220, 0, 0.2);
    } catch {
      /* audio not available; the text state still communicates */
    }
  };
}
