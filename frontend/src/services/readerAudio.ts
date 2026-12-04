import type { Cue } from './voiceAssistant';

type Note = [number, number, number, number, OscillatorType?];
// Start, duration, initial and final frequency. Each cue has its own rhythm or contour.
const notes: Record<Cue, Note[]> = {
  listen: [[0, .13, 410, 760]],
  done: [[0, .15, 700, 350]],
  input: [[0, .055, 550, 550], [.105, .055, 550, 550]],
  error: [[0, .17, 145, 110, 'triangle']],
  saved: [[0, .12, 420, 420], [.16, .045, 420, 420], [.24, .045, 420, 420]],
};

export function makeCuePlayer() {
  let context: AudioContext | null = null;
  return (cue: Cue) => {
    try {
      context ??= new AudioContext();
      if (context.state === 'suspended') void context.resume().catch(() => {});
      for (const [delay, duration, from, to, type] of notes[cue]) {
        const osc = context.createOscillator();
        const gain = context.createGain();
        const start = context.currentTime + delay;
        osc.type = type ?? 'sine';
        osc.frequency.setValueAtTime(from, start);
        osc.frequency.exponentialRampToValueAtTime(to, start + duration);
        gain.gain.setValueAtTime(.0001, start);
        gain.gain.exponentialRampToValueAtTime(.12, start + .008);
        gain.gain.exponentialRampToValueAtTime(.0001, start + duration);
        osc.connect(gain).connect(context.destination);
        osc.onended = () => { osc.disconnect(); gain.disconnect(); };
        osc.start(start);
        osc.stop(start + duration);
      }
    } catch { /* Visual state is always available. */ }
  };
}

export function makeSpeaker() {
  let current: SpeechSynthesisUtterance | null = null;
  return {
    speak(text: string, lang: string, end: () => void, fail: () => void, rate: number, start: () => void) {
      try { speakLocally(text, lang, end, fail, rate, start); } catch { fail(); }
    },
    cancel() {
      if (!current) return;
      current = null;
      window.speechSynthesis?.cancel();
    },
  };
  function speakLocally(text: string, lang: string, end: () => void, fail: () => void, rate: number, start: () => void) {
    const synth = window.speechSynthesis;
    const local = synth?.getVoices().filter(v => v.localService) ?? [];
    const voice = local.find(v => v.lang === lang) ?? local.find(v => v.lang.split('-')[0] === lang.split('-')[0]);
    if (!voice) { fail(); return; }
    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice;
    u.lang = voice.lang;
    u.rate = rate;
    let started = false;
    u.onstart = () => { if (current === u) { started = true; start(); } };
    u.onend = () => { if (current === u) (started ? end : fail)(); };
    u.onerror = () => { if (current === u) fail(); };
    current = u;
    synth.speak(u);
  }
}
