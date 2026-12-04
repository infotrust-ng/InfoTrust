import { useEffect, useRef, useState } from 'react';

/**
 * Scrolling dictation bars, written for InfoTrust in the style of the chatcn Waveform and
 * ElevenLabs UI Live Waveform (no dependency on either).
 * - listen: thin rounded bars scroll right to left, driven by the real microphone level.
 * - speak: a calmer continuous wave while InfoTrust talks (speech output has no level to read).
 * Reduced motion draws static bars and never opens the microphone for metering.
 */
const BAR = 3;
const GAP = 3;
const HEIGHT = 32;
const STEP_MS = { listen: 45, speak: 70 } as const;
const COLOR = { listen: '#047857', speak: '#10b981' } as const;

function reducedMotion() {
  return matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.classList.contains('reduced-motion');
}

export function VoiceWave({ mode, className = '' }: { mode: 'listen' | 'speak'; className?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [reduced, setReduced] = useState(reducedMotion);

  useEffect(() => {
    const update = () => setReduced(reducedMotion());
    const media = matchMedia('(prefers-reduced-motion: reduce)');
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    media.addEventListener('change', update);
    return () => { observer.disconnect(); media.removeEventListener('change', update); };
  }, []);

  useEffect(() => {
    const node = canvas.current;
    const pen = node?.getContext('2d');
    if (!node || !pen) return;
    const ratio = devicePixelRatio || 1;
    const width = Math.max(40, node.clientWidth);
    node.width = Math.round(width * ratio);
    node.height = Math.round(HEIGHT * ratio);
    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.floor((width + GAP) / (BAR + GAP));
    const levels = new Array<number>(count).fill(0.06);

    const draw = () => {
      pen.clearRect(0, 0, width, HEIGHT);
      pen.fillStyle = COLOR[mode];
      const offset = width - count * (BAR + GAP) + GAP;
      levels.forEach((level, i) => {
        const h = Math.max(3, Math.min(1, level) * HEIGHT);
        pen.beginPath();
        pen.roundRect(offset + i * (BAR + GAP), (HEIGHT - h) / 2, BAR, h, BAR / 2);
        pen.fill();
      });
    };

    if (reduced) {
      // Static bars: a fixed, readable shape with no motion.
      for (let i = 0; i < count; i++) levels[i] = mode === 'listen' ? 0.25 + 0.35 * Math.abs(Math.sin(i * 0.55)) : 0.2 + 0.2 * Math.abs(Math.sin(i * 0.25));
      draw();
      return;
    }

    let alive = true;
    let frame = 0;
    let last = 0;
    let stream: MediaStream | undefined;
    let context: AudioContext | undefined;
    let analyser: AnalyserNode | undefined;
    let samples: Uint8Array<ArrayBuffer> | undefined;
    let smooth = 0.06;
    const started = performance.now();

    const level = (now: number) => {
      if (mode === 'speak') {
        const t = (now - started) / 1000;
        return 0.32 + 0.18 * Math.sin(t * 2.1) + 0.1 * Math.sin(t * 4.7 + 1.3);
      }
      if (!analyser || !samples) return 0.06;
      analyser.getByteTimeDomainData(samples);
      let sum = 0;
      for (const v of samples) sum += (v - 128) * (v - 128);
      const rms = Math.sqrt(sum / samples.length) / 128;
      // Fast attack, slower release, scaled so normal speech fills most of the height.
      const target = Math.min(1, 0.06 + rms * 4.5);
      smooth = target > smooth ? target : smooth * 0.82 + target * 0.18;
      return smooth;
    };

    const tick = (now: number) => {
      if (!alive) return;
      if (now - last >= STEP_MS[mode]) {
        last = now;
        levels.shift();
        levels.push(level(now));
        draw();
      }
      frame = requestAnimationFrame(tick);
    };

    if (mode === 'listen' && navigator.mediaDevices?.getUserMedia) {
      navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true }, video: false }).then(input => {
        if (!alive) { input.getTracks().forEach(t => t.stop()); return; }
        stream = input;
        context = new AudioContext();
        analyser = context.createAnalyser();
        analyser.fftSize = 512;
        samples = new Uint8Array(new ArrayBuffer(analyser.fftSize));
        context.createMediaStreamSource(stream).connect(analyser);
      }).catch(() => { /* Recognition continues; the bars stay low. */ });
    }
    // The speaking wave is continuous from its first frame.
    if (mode === 'speak') for (let i = 0; i < count; i++) levels[i] = level(started - (count - 1 - i) * STEP_MS.speak);
    draw();
    frame = requestAnimationFrame(tick);
    return () => {
      alive = false;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach(t => t.stop());
      if (context) void context.close().catch(() => {});
    };
  }, [mode, reduced]);

  return <canvas ref={canvas} aria-hidden="true" className={`block w-full ${className}`} style={{ height: HEIGHT }} />;
}
