'use client';

import React, { useEffect, useRef } from 'react';

interface OrbitBackgroundProps {
  isDashboard?: boolean;
}

/**
 * Animated warm-terracotta pixel grid canvas rendered over `#12100e`.
 * Uses smooth drifting noise waves and subtle twinkling pixels while
 * respecting `prefers-reduced-motion` and dimming slightly on the dashboard.
 */
export default function OrbitBackground({ isDashboard = false }: OrbitBackgroundProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const prefersReduced =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    let rafId = 0;
    let width = 0;
    let height = 0;
    let cols = 0;
    let rows = 0;
    let seeds: Float32Array = new Float32Array(0);

    const STEP = 26;
    const PIXEL = 3;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      cols = Math.ceil(width / STEP) + 1;
      rows = Math.ceil(height / STEP) + 1;
      seeds = new Float32Array(cols * rows);
      for (let i = 0; i < seeds.length; i++) {
        // Deterministic pseudo-random seed per pixel cell
        const x = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
        seeds[i] = x - Math.floor(x);
      }
    };

    const drawFrame = (timeMs: number) => {
      const t = timeMs * 0.00055;
      ctx.clearRect(0, 0, width, height);

      const cx = width * 0.5;
      const cy = height * 0.45;
      const maxDist = Math.hypot(cx, cy) || 1;
      const modeScale = isDashboard ? 0.55 : 1;

      for (let r = 0; r < rows; r++) {
        const y = r * STEP + 10;
        for (let c = 0; c < cols; c++) {
          const x = c * STEP + 10;
          const idx = r * cols + c;
          const seed = seeds[idx];

          // Combine two smooth drifting sine waves for organic pixel shimmer
          const waveA = Math.sin(c * 0.22 + t * 1.4 + r * 0.14);
          const waveB = Math.cos(r * 0.28 - t * 1.1 + c * 0.09);
          const twinkle = Math.sin(t * (2.2 + seed * 2.5) + seed * Math.PI * 2);

          // Softly dim center behind the headline/search bar for crisp readability
          const dist = Math.hypot(x - cx, y - cy) / maxDist;
          const centerFade = 0.28 + 0.72 * Math.min(1, Math.max(0, (dist - 0.12) / 0.65));

          const energy = (waveA * 0.35 + waveB * 0.35 + twinkle * 0.3 + 1) * 0.5;
          const alpha = Math.pow(energy, 2.2) * 0.52 * centerFade * modeScale;

          if (alpha < 0.025) continue;

          // Hot pixels glint warm terracotta/parchment; low pixels stay muted umber
          if (energy > 0.78 && seed > 0.62) {
            ctx.fillStyle = `rgba(224, 123, 83, ${Math.min(0.85, alpha * 1.65).toFixed(3)})`;
          } else if (energy > 0.86 && seed > 0.35) {
            ctx.fillStyle = `rgba(245, 224, 206, ${(alpha * 1.1).toFixed(3)})`;
          } else {
            ctx.fillStyle = `rgba(176, 108, 76, ${alpha.toFixed(3)})`;
          }

          // Subtle scale pop on peak pixels
          const sz = energy > 0.82 && seed > 0.7 ? PIXEL + 1 : PIXEL;
          const offset = (PIXEL - sz) * 0.5;
          ctx.fillRect(Math.round(x + offset), Math.round(y + offset), sz, sz);
        }
      }

      if (!prefersReduced && !document.hidden) {
        rafId = requestAnimationFrame(drawFrame);
      }
    };

    const handleResize = () => {
      resize();
      if (prefersReduced || document.hidden) {
        drawFrame(0);
      }
    };

    const handleVisibilityChange = () => {
      if (document.hidden) {
        if (rafId) {
          cancelAnimationFrame(rafId);
          rafId = 0;
        }
      } else if (!prefersReduced && !rafId) {
        rafId = requestAnimationFrame(drawFrame);
      }
    };

    resize();
    drawFrame(0);
    window.addEventListener('resize', handleResize);
    document.addEventListener('visibilitychange', handleVisibilityChange);

    return () => {
      window.removeEventListener('resize', handleResize);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, [isDashboard]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="fixed inset-0 pointer-events-none z-0 select-none"
    />
  );
}
