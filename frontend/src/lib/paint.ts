import type { RiskLevel } from "../api/types";
import type { GNode } from "./network";
import { LEVEL } from "./risk";

/** Soft light behind a risky account. Drawn once per level, then stamped: canvas shadows are slow. */
const glows = new Map<RiskLevel, HTMLCanvasElement>();
function glow(level: RiskLevel): HTMLCanvasElement {
  const ready = glows.get(level);
  if (ready) return ready;
  const el = document.createElement("canvas");
  el.width = el.height = 96;
  const ctx = el.getContext("2d")!;
  const light = ctx.createRadialGradient(48, 48, 4, 48, 48, 48);
  light.addColorStop(0, `${LEVEL[level].color}88`);
  light.addColorStop(1, `${LEVEL[level].color}00`);
  ctx.fillStyle = light;
  ctx.fillRect(0, 0, 96, 96);
  glows.set(level, el);
  return el;
}

/** Same shapes as the badges: triangle, diamond, circle. */
export function paintNode(ctx: CanvasRenderingContext2D, n: GNode, r: number) {
  const { x = 0, y = 0 } = n;
  if (n.level !== "low") ctx.drawImage(glow(n.level), x - r * 3, y - r * 3, r * 6, r * 6);
  ctx.beginPath();
  if (n.level === "high") {
    ctx.moveTo(x, y - r * 1.15);
    ctx.lineTo(x + r * 1.1, y + r * 0.8);
    ctx.lineTo(x - r * 1.1, y + r * 0.8);
  } else if (n.level === "medium") {
    ctx.moveTo(x, y - r * 1.1);
    ctx.lineTo(x + r * 1.1, y);
    ctx.lineTo(x, y + r * 1.1);
    ctx.lineTo(x - r * 1.1, y);
  } else ctx.arc(x, y, r, 0, 2 * Math.PI);
  ctx.closePath();
  ctx.fillStyle = LEVEL[n.level].color;
  ctx.fill();
}
