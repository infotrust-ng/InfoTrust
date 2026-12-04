import { useEffect, useRef } from 'react';

/** Optional local level display. Recognition continues if this device cannot share the mic. */
export function ReaderLevel() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const node = canvas.current;
    const pen = node?.getContext('2d');
    if (!node || !pen) return;
    let generation = 0;
    let stream: MediaStream | undefined;
    let context: AudioContext | undefined;
    let frame = 0;
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    function release() {
      generation++;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach(track => track.stop());
      stream = undefined;
      if (context) void context.close().catch(() => {});
      context = undefined;
      pen?.clearRect(0, 0, 120, 12);
    }
    async function update() {
      release();
      if (document.hidden || motion.matches || document.documentElement.classList.contains('reduced-motion')) return;
      const token = generation;
      try {
        const input = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true }, video: false });
        if (generation !== token) { input.getTracks().forEach(track => track.stop()); return; }
        stream = input;
        context = new AudioContext();
        const analyser = context.createAnalyser();
        analyser.fftSize = 256;
        context.createMediaStreamSource(stream).connect(analyser);
        const samples = new Uint8Array(analyser.fftSize);
        let previous = -1;
        function draw() {
          analyser.getByteTimeDomainData(samples);
          const peak = samples.reduce((n, value) => Math.max(n, Math.abs(value - 128)), 0);
          const bars = Math.min(15, Math.ceil(peak / 5));
          if (bars !== previous && pen) {
            pen.clearRect(0, 0, 120, 12);
            for (let i = 0; i < 15; i++) {
              pen.fillStyle = i < bars ? '#14503e' : '#c8d0c8';
              pen.fillRect(i * 8, 2, 5, 8);
            }
            previous = bars;
          }
          frame = requestAnimationFrame(draw);
        }
        draw();
      } catch { if (generation === token) release(); }
    }
    void update();
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    document.addEventListener('visibilitychange', update);
    motion.addEventListener('change', update);
    return () => {
      observer.disconnect();
      document.removeEventListener('visibilitychange', update);
      motion.removeEventListener('change', update);
      release();
    };
  }, []);
  return <canvas ref={canvas} width={120} height={12} aria-hidden="true" />;
}
