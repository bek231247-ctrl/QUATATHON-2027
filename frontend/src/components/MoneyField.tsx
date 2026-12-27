import { useReducedMotion } from "framer-motion";
import { useEffect, useRef } from "react";

interface Dot { x: number; y: number; links: number[] }
interface Walk { path: number[]; at: number; done: number }

/** Small seeded generator: the picture is the same on every visit. */
const seeded = (seed: number) => () => {
  seed = (seed * 16807) % 2147483647;
  return seed / 2147483647;
};

function scatter(w: number, h: number): Dot[] {
  const random = seeded(42);
  const step = Math.max(92, Math.sqrt((w * h) / 130));
  const dots: Dot[] = [];
  for (let y = step * 0.3; y < h; y += step) {
    for (let x = step * 0.3; x < w; x += step) {
      dots.push({ x: x + (random() - 0.5) * step * 0.85, y: y + (random() - 0.5) * step * 0.85, links: [] });
    }
  }
  dots.forEach((d, i) => {
    const near = dots.map((o, j) => ({ j, gap: Math.hypot(o.x - d.x, o.y - d.y) })).filter((o) => o.j !== i).sort((a, b) => a.gap - b.gap);
    for (const { j } of near.slice(0, 3)) {
      if (!d.links.includes(j)) d.links.push(j);
      if (!dots[j].links.includes(i)) dots[j].links.push(i);
    }
  });
  return dots;
}

function route(dots: Dot[], random: () => number): number[] {
  // Start on the right, where no text covers the picture.
  const right = dots.map((_, i) => i).filter((i) => dots[i].x > Math.max(...dots.map((d) => d.x)) * 0.35);
  const path = [right[Math.floor(random() * right.length)]];
  while (path.length < 6) {
    const next = dots[path[path.length - 1]].links.filter((i) => !path.includes(i));
    if (!next.length) break;
    path.push(next[Math.floor(random() * next.length)]);
  }
  return path;
}

/** Decorative backdrop: money runs through a network and leaves a visible trail. Not real data. */
export function MoneyField({ busy }: { busy: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const still = useReducedMotion() ?? false;
  const speed = useRef(1);
  speed.current = busy ? 2.4 : 1;

  useEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext("2d")!;
    const random = seeded(7);
    let dots: Dot[] = [];
    let walks: Walk[] = [];
    let frame = 0;
    let before = performance.now();

    const draw = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      ctx.clearRect(0, 0, w, h);
      ctx.lineWidth = 1;
      ctx.strokeStyle = "rgba(92,124,220,.26)";
      ctx.beginPath();
      dots.forEach((d, i) => d.links.forEach((j) => { if (j > i) { ctx.moveTo(d.x, d.y); ctx.lineTo(dots[j].x, dots[j].y); } }));
      ctx.stroke();
      ctx.fillStyle = "#5f7bd0";
      for (const d of dots) {
        ctx.beginPath();
        ctx.arc(d.x, d.y, 3, 0, 7);
        ctx.fill();
      }
      for (const walk of walks) {
        const fade = Math.max(0, 1 - walk.done / 1.6);
        const whole = Math.min(Math.floor(walk.at), walk.path.length - 1);
        const head = { ...dots[walk.path[whole]] };
        if (whole < walk.path.length - 1) {
          const to = dots[walk.path[whole + 1]];
          head.x += (to.x - head.x) * (walk.at - whole);
          head.y += (to.y - head.y) * (walk.at - whole);
        }
        ctx.globalAlpha = fade;
        ctx.lineJoin = ctx.lineCap = "round";
        for (const [width, color] of [[14, "rgba(255,200,61,.14)"], [3.5, "#ffc83d"]] as const) {
          ctx.lineWidth = width;
          ctx.strokeStyle = color;
          ctx.beginPath();
          walk.path.slice(0, whole + 1).forEach((i, n) => (n ? ctx.lineTo(dots[i].x, dots[i].y) : ctx.moveTo(dots[i].x, dots[i].y)));
          ctx.lineTo(head.x, head.y);
          ctx.stroke();
        }
        for (const i of walk.path.slice(0, whole + 1)) {
          const { x, y } = dots[i];
          ctx.fillStyle = "#ff5d73";
          ctx.beginPath();
          ctx.moveTo(x, y - 11);
          ctx.lineTo(x + 10, y + 7);
          ctx.lineTo(x - 10, y + 7);
          ctx.fill();
        }
        ctx.fillStyle = "#fff3cf";
        ctx.beginPath();
        ctx.arc(head.x, head.y, 5.5, 0, 7);
        ctx.fill();
        ctx.globalAlpha = 1;
      }
    };

    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - before) / 1000) * speed.current;
      before = now;
      walks = walks.map((walk) => {
        if (walk.at < walk.path.length - 1) return { ...walk, at: Math.min(walk.path.length - 1, walk.at + dt * 0.85) };
        return walk.done < 1.6 ? { ...walk, done: walk.done + dt } : { path: route(dots, random), at: 0, done: 0 };
      });
      draw();
      frame = requestAnimationFrame(tick);
    };

    const resize = () => {
      // The canvas reports zero size while the screen is being closed.
      if (!el.clientWidth || !el.clientHeight) return;
      const ratio = Math.min(devicePixelRatio, 2);
      el.width = el.clientWidth * ratio;
      el.height = el.clientHeight * ratio;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      dots = scatter(el.clientWidth, el.clientHeight);
      walks = [0, 1, 2].map((n) => {
        const path = route(dots, random);
        return { path, at: still ? path.length - 1 : n * 1.6, done: 0 };
      });
      draw();
    };
    const watch = new ResizeObserver(resize);
    watch.observe(el);
    resize();
    if (!still) frame = requestAnimationFrame(tick);
    return () => { watch.disconnect(); cancelAnimationFrame(frame); };
  }, [still]);

  return <canvas ref={canvas} aria-hidden="true" className="absolute inset-0 size-full" />;
}
