import { useLayoutEffect, useRef, useState } from 'react';
import './BootScreen.css';

const duration = 3300;
const turn = 2 * Math.PI;
const ease = (t: number) => {
  const x = Math.min(1, Math.max(0, t));
  return x * x * (3 - 2 * x);
};

// Cache the fine radial filaments so the bloom only needs one draw per frame.
function createIris() {
  const layer = document.createElement('canvas');
  layer.width = layer.height = 1000;
  const ctx = layer.getContext('2d');
  if (!ctx) return null;
  ctx.translate(500, 500);
  ctx.globalCompositeOperation = 'lighter';
  const colors = ['#62f8ea', '#28b7fa', '#757eff', '#abedff'];
  for (let i = 0; i < 4800; i++) {
    const a = (turn * i) / 4800;
    const band = i % 4;
    const r = 170 + band * 49 + Math.random() * 32;
    const length = 15 + Math.random() ** 3 * (band === 3 ? 128 : 90);
    ctx.rotate(turn / 4800);
    ctx.globalAlpha = 0.12 + 0.45 * Math.random();
    ctx.strokeStyle = ctx.fillStyle = colors[band];
    ctx.lineWidth = 0.6 + Math.random() * 2;
    ctx.beginPath();
    ctx.moveTo(r, 0);
    ctx.lineTo(r + length, Math.sin(a * 19) * 7);
    ctx.stroke();
    ctx.fillRect(r + length + Math.random() * 20, 0, 3, 3);
  }
  return layer;
}

function animate(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d');
  const iris = createIris();
  if (!ctx || !iris) return;
  const strands = Array.from({ length: 500 }, (_, i) => ({
    angle: ((i % 4) * turn) / 4 + (Math.random() - 0.5) ** 3 * 4,
    offset: Math.random(),
    width: 0.4 + Math.random() * 1.3,
  }));
  const start = performance.now();
  let frame: number;
  const draw = (now: number) => {
    const ms = now - start;
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    const scale = Math.min(devicePixelRatio, 2, 2200 / Math.max(1, w, h));
    const width = Math.round(w * scale),
      height = Math.round(h * scale);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const c = ctx;
    c.setTransform(scale, 0, 0, scale, width / 2, height * 0.44);
    c.clearRect(-w, -h, w * 2, h * 2);
    c.globalCompositeOperation = 'lighter';
    const collapse = ease((ms - 600) / 780);
    const bloom = ease((ms - 1370) / 650);
    const radius = Math.min(w * 0.43, h * 0.31, 255);
    if (collapse < 1) {
      const reach = Math.hypot(w, h) * 0.67 * (1 - collapse);
      c.globalAlpha = 0.32 * ease(ms / 300) * (1 - collapse);
      strands.forEach(({ angle, offset, width }, i) => {
        c.lineWidth = width;
        c.strokeStyle = ['#71efff', '#649fff', '#d4fffa'][i % 3];
        c.beginPath();
        for (let j = 0; j <= 38; j++) {
          const t = (offset + j / 95 - ms / 1250 + 2) % 1;
          const a = angle + 3.9 * Math.sqrt(t) + ms * 0.002;
          const r = t * reach;
          if (!j || t < 1 / 95) c.moveTo(r * Math.cos(a), r * Math.sin(a));
          else c.lineTo(r * Math.cos(a), r * Math.sin(a));
        }
        c.stroke();
      });
    }
    if (bloom > 0) {
      const size = radius * bloom * (1 + 0.045 * Math.sin((ms - 1370) / 225));
      c.globalAlpha = 1;
      c.rotate(ms * 0.00023);
      c.drawImage(iris, -size, -size, size * 2, size * 2);
    }
    const glow = radius * (0.13 + 0.25 * collapse + 0.7 * bloom);
    const light = c.createRadialGradient(0, 0, 0, 0, 0, glow);
    light.addColorStop(0, '#f0ffff');
    light.addColorStop(0.17, '#8dfaff');
    light.addColorStop(0.38, '#00baff60');
    light.addColorStop(1, '#008cff00');
    c.fillStyle = light;
    c.globalAlpha = ease(ms / 400) * (1 - bloom);
    c.fillRect(-glow, -glow, glow * 2, glow * 2);
    if (ms < duration) frame = requestAnimationFrame(draw);
  };
  frame = requestAnimationFrame(draw);
  return () => cancelAnimationFrame(frame);
}

export default function BootScreen() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [visible, setVisible] = useState(
    () => !matchMedia('(prefers-reduced-motion: reduce)').matches,
  );
  useLayoutEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    const finish = () => setVisible(false);
    const timer = window.setTimeout(finish, duration);
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    motion.addEventListener('change', finish);
    const stop = animate(element.querySelector('canvas')!);
    return () => {
      stop?.();
      clearTimeout(timer);
      motion.removeEventListener('change', finish);
      element.close();
    };
  }, [visible]);
  if (!visible) return null;
  return (
    <dialog
      ref={dialog}
      className="aether-boot"
      aria-label="Aether startup"
      onCancel={() => setVisible(false)}
      onClick={() => setVisible(false)}
    >
      <canvas aria-hidden="true" />
      <svg aria-hidden="true" viewBox="0 0 32 32">
        <path d="M3 28 16 2 29 28M9 19H23" />
      </svg>
      <div>
        AETHER<small>Investment Intelligence</small>
      </div>
      <button type="button">Skip intro</button>
    </dialog>
  );
}
