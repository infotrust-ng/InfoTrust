import { memo, useEffect, useRef, useState } from 'react';
import type { LevelSource } from '../../services/voiceAssistant';

/**
 * Live voice waveform, written for InfoTrust in the style of the ElevenLabs UI
 * live waveform (no dependency on it).
 *
 * Bars are mirrored around the vertical centre line and grow symmetrically
 * above and below the horizontal centre. Their heights come only from a real
 * Web Audio AnalyserNode: the microphone while recording, the generated answer
 * while it plays. Nothing is random or prerecorded; with no audio source the
 * bars stay flat. Transcribing and processing show a brightness sweep over flat
 * bars, never fake speech.
 *
 * All animation runs in requestAnimationFrame and writes to the canvas and DOM
 * attributes directly, so React does not re-render while audio plays.
 * Reduced motion draws one static frame per state and reads no audio.
 */
export type WavePhase = 'idle' | 'requesting' | 'recording' | 'transcribing' | 'processing' | 'speaking' | 'error';

const HEIGHT = 32;
const BAR = 3;
const GAP = 2;
const MIN_H = 3; // Silence: a row of rounded dots, nearly flat.
const LOW_HZ = 90;
const HIGH_HZ = 5000;
const GATE = 0.3; // Analyser bytes below this (about -67 dBFS with the -90..-15 dB range) count as room noise.
const SPEECH = 0.1; // Overall level that counts as "hearing you".
const ATTACK_MS = 35;
const RELEASE_MS = 160;

const COLOR: Record<WavePhase, string> = {
  idle: '#6ee7b7', // emerald-300
  requesting: '#34d399', // emerald-400
  recording: '#047857', // emerald-700
  transcribing: '#a7f3d0', // emerald-200 (sweep in emerald-700)
  processing: '#a7f3d0',
  speaking: '#059669', // emerald-600
  error: '#d97706', // amber-600
};
const SWEEP = '#047857';

const LABEL: Record<WavePhase, string> = {
  idle: 'Ready',
  requesting: 'Allow microphone',
  recording: 'Listening',
  transcribing: 'Transcribing',
  processing: 'Checking records',
  speaking: 'Speaking',
  error: 'Unavailable',
};

const LIVE = new Set<WavePhase>(['requesting', 'recording', 'transcribing', 'processing', 'speaking']);

function reducedMotion() {
  return matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.classList.contains('reduced-motion');
}

interface Props {
  phase: WavePhase;
  /** 'panel' (default): labelled pill for the voice assistant. 'inline': bars only, for the claim input bar. */
  variant?: 'panel' | 'inline';
  /** Canvas height in CSS pixels (default 32). */
  height?: number;
  testId?: string;
  /** Returns the analyser to draw from right now, or null. Called every frame, so it must be cheap. */
  getLevel: () => LevelSource | null;
  className?: string;
}

export const VoiceWave = memo(function VoiceWave({ phase, getLevel, className = '', variant = 'panel', height = HEIGHT, testId = 'voice-wave' }: Props) {
  const inline = variant === 'inline';
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  const [reduced, setReduced] = useState(reducedMotion);
  const phaseRef = useRef(phase);
  const levelRef = useRef(getLevel);
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    levelRef.current = getLevel;
  }, [getLevel]);

  useEffect(() => {
    phaseRef.current = phase;
    kick.current();
  }, [phase]);

  useEffect(() => {
    const update = () => setReduced(reducedMotion());
    const media = matchMedia('(prefers-reduced-motion: reduce)');
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    media.addEventListener('change', update);
    return () => {
      observer.disconnect();
      media.removeEventListener('change', update);
    };
  }, []);

  useEffect(() => {
    const node = canvas.current;
    const wrap = box.current;
    const pen = node?.getContext('2d');
    if (!node || !wrap || !pen) return;

    let width = 0;
    let count = 0; // bars, always odd so one sits on the centre line
    let half = 0; // bars from the centre outwards, centre included
    let bars = new Float32Array(0); // smoothed 0..1, one per half position
    let frame = 0;
    let last = 0;
    let lastAttr = 0;
    let heardUntil = 0;
    let glow = -1;
    let shown: WavePhase | null = null;
    let bytes = new Uint8Array(new ArrayBuffer(0));
    let source: LevelSource | null = null;
    let bands: Array<[number, number]> = [];

    const layout = () => {
      const ratio = devicePixelRatio || 1;
      width = Math.max(40, node.clientWidth);
      node.width = Math.round(width * ratio);
      node.height = Math.round(height * ratio);
      pen.setTransform(ratio, 0, 0, ratio, 0, 0);
      count = Math.floor((width + GAP) / (BAR + GAP));
      if (count % 2 === 0) count -= 1;
      half = (count + 1) / 2;
      const next = new Float32Array(half);
      next.set(bars.subarray(0, Math.min(half, bars.length)));
      bars = next;
      source = null; // rebuild bands for the new bar count
    };

    /** Log-spaced frequency bands, lowest (most speech energy) at the centre. */
    const mapBands = (src: LevelSource) => {
      const rate = src.context?.sampleRate || 48000;
      const hz = rate / 2 / src.frequencyBinCount;
      const lo = Math.max(1, Math.floor(LOW_HZ / hz));
      const hi = Math.min(src.frequencyBinCount - 1, Math.ceil(HIGH_HZ / hz));
      bands = [];
      for (let i = 0; i < half; i++) {
        const a = Math.floor(lo * Math.pow(hi / lo, i / half));
        const b = Math.max(a + 1, Math.floor(lo * Math.pow(hi / lo, (i + 1) / half)));
        bands.push([a, b]);
      }
      bytes = new Uint8Array(new ArrayBuffer(src.frequencyBinCount));
    };

    const draw = (now: number, current: WavePhase) => {
      pen.clearRect(0, 0, width, height);
      const offset = (width - (count * (BAR + GAP) - GAP)) / 2;
      const sweep = current === 'transcribing' || current === 'processing';
      const t = now / 1000;
      for (let i = 0; i < count; i++) {
        const d = Math.abs(i - (half - 1)); // distance from centre
        const h = MIN_H + bars[d] * (height - MIN_H);
        let alpha = 1;
        if (sweep && !reduced) {
          // Transcribing: a highlight travels left to right. Processing: a pulse spreads from the centre.
          const pos = current === 'transcribing' ? (t * 0.9) % 1.4 - 0.2 : (t * 0.6) % 1;
          const at = current === 'transcribing' ? i / (count - 1) : d / (half - 1);
          alpha = Math.max(0, 1 - Math.abs(at - pos) * 6);
        }
        pen.globalAlpha = 1;
        pen.fillStyle = COLOR[current];
        const x = offset + i * (BAR + GAP);
        const y = (height - h) / 2;
        pen.beginPath();
        pen.roundRect(x, y, BAR, h, BAR / 2);
        pen.fill();
        if (sweep && alpha > 0.02) {
          pen.globalAlpha = alpha;
          pen.fillStyle = SWEEP;
          pen.fill();
        }
      }
      pen.globalAlpha = 1;
    };

    const setGlow = (g: number) => {
      if (inline) return; // the claim bar has its own frame; no glow inside it
      const q = Math.round(g * 20) / 20;
      if (q === glow) return;
      glow = q;
      wrap.style.boxShadow = q > 0 ? `0 0 ${4 + 14 * q}px ${1 + 2 * q}px rgba(16, 185, 129, ${0.18 + 0.4 * q})` : '';
    };

    const tick = (now: number) => {
      frame = 0;
      const current = phaseRef.current;
      const dt = last ? Math.min(100, now - last) : 16;
      last = now;
      const audio = current === 'recording' || current === 'speaking';
      const src = audio ? levelRef.current() : null;
      if (src !== source) {
        source = src;
        if (src) mapBands(src);
      }
      let peak = 0;
      if (src) src.getByteFrequencyData(bytes);
      const up = 1 - Math.exp(-dt / ATTACK_MS);
      const down = 1 - Math.exp(-dt / RELEASE_MS);
      let settled = true;
      for (let i = 0; i < half; i++) {
        let target = 0;
        if (src) {
          const [a, b] = bands[i];
          let m = 0;
          for (let k = a; k < b; k++) if (bytes[k] > m) m = bytes[k];
          const v = Math.max(0, (m / 255 - GATE) / (1 - GATE));
          // Compressive curve: soft speech is visible, louder speech is still taller.
          // A gentle centre emphasis gives the mirrored shape its rounded profile.
          target = Math.min(1, Math.pow(v, 0.85) * (1 - 0.3 * (i / half) ** 2));
        }
        const k = target > bars[i] ? up : down;
        bars[i] += (target - bars[i]) * k;
        if (bars[i] < 0.002) bars[i] = 0;
        if (bars[i] > 0) settled = false;
        if (bars[i] > peak) peak = bars[i];
      }

      let overall = 0;
      for (let i = 0; i < half; i++) overall += bars[i];
      overall /= half || 1;
      if (current === 'recording' && overall > SPEECH) heardUntil = now + 350;
      const hearing = current === 'recording' && now < heardUntil;

      draw(now, current);
      setGlow(audio ? Math.min(1, 0.25 + peak * 0.9) : current === 'requesting' ? 0.15 : 0);
      const stopping = !LIVE.has(current) && settled;
      if (now - lastAttr > 100 || current !== shown || stopping) {
        shown = current;
        lastAttr = now;
        wrap.dataset.level = overall.toFixed(3);
        wrap.dataset.peak = peak.toFixed(3);
        wrap.dataset.voice = hearing ? 'heard' : 'quiet';
        wrap.dataset.metered = src ? 'true' : 'false';
        if (label.current) label.current.textContent = hearing ? 'Recording' : LABEL[current];
      }

      if (LIVE.has(current) || !settled) frame = requestAnimationFrame(tick);
      else {
        last = 0;
        source = null;
      }
    };

    const staticFrame = () => {
      const current = phaseRef.current;
      bars.fill(0);
      draw(0, current);
      setGlow(current === 'recording' || current === 'speaking' ? 0.3 : 0);
      wrap.dataset.level = '0.000';
      wrap.dataset.peak = '0.000';
      wrap.dataset.voice = 'quiet';
      wrap.dataset.metered = 'false';
      if (label.current) label.current.textContent = LABEL[current];
      shown = current;
    };

    const start = () => {
      if (reduced) return staticFrame();
      if (!frame) frame = requestAnimationFrame(tick);
    };

    layout();
    const resize = new ResizeObserver(() => {
      if (Math.max(40, node.clientWidth) === width) return;
      layout();
      if (reduced || !frame) staticFrame();
      start();
    });
    resize.observe(node);
    kick.current = start;
    staticFrame();
    start();

    return () => {
      kick.current = () => {};
      resize.disconnect();
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      source = null;
    };
  }, [reduced, height, inline]);

  if (inline) {
    return (
      <div
        ref={box}
        aria-hidden="true"
        data-testid={testId}
        data-phase={phase}
        data-variant="inline"
        className={`flex items-center ${className}`}
      >
        <canvas ref={canvas} className="block min-w-0 flex-1" style={{ height }} />
      </div>
    );
  }

  return (
    <div
      ref={box}
      aria-hidden="true"
      data-testid={testId}
      data-phase={phase}
      className={`flex items-center gap-3 rounded-xl px-3 py-1.5 border transition-[background-color,border-color] duration-300 ${
        phase === 'error'
          ? 'bg-amber-50 border-amber-200'
          : phase === 'idle'
            ? 'bg-neutral-50 border-neutral-200'
            : 'bg-emerald-50 border-emerald-200'
      } ${className}`}
    >
      <span
        ref={label}
        className={`w-24 shrink-0 text-[11px] font-semibold ${phase === 'error' ? 'text-amber-900' : 'text-emerald-900'}`}
      />
      <canvas ref={canvas} className="block min-w-0 flex-1" style={{ height }} />
    </div>
  );
});
