import { useReducedMotion } from "framer-motion";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import type { Case } from "../lib/case";
import { paintNode } from "../lib/paint";
import { whole, type GLink, type GNode } from "../lib/network";
import { ALERT } from "../lib/risk";

const size = (n: GNode) => (n.level === "high" ? 7 : n.level === "medium" ? 6 : 3);

/** Every account in the file at once. Ordinary traffic stays faint, suspicious transfers light up. */
export function NetworkMap({ c, onAccount }: { c: Case; onAccount: (id: string) => void }) {
  const still = useReducedMotion() ?? false;
  const data = useMemo(() => whole(c), [c]);
  const stage = useRef<HTMLDivElement>(null);
  const graph = useRef<ForceGraphMethods<GNode, GLink> | undefined>(undefined);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setBox({ w: e.contentRect.width, h: e.contentRect.height }));
    watch.observe(stage.current!);
    return () => watch.disconnect();
  }, []);
  const ready = box.w > 0;
  const fit = useCallback((ms: number) => graph.current?.zoomToFit(still ? 0 : ms, 26), [still]);

  useEffect(() => {
    if (!ready) return;
    const g = graph.current!;
    g.d3Force("charge")?.strength((n: GNode) => (n.level === "low" ? -60 : -130));
    g.d3Force("link")?.distance((l: GLink) => (l.risk >= ALERT ? 26 : 60));
    // Separate groups would drift out of view without a gentle pull. Weaker sideways, so the map is wide.
    g.d3Force("pull", ((alpha: number) => {
      for (const n of data.nodes as (GNode & { vx: number; vy: number })[]) {
        n.vx -= (n.x ?? 0) * 0.07 * alpha;
        n.vy -= (n.y ?? 0) * 0.12 * alpha;
      }
    }) as never);
    g.d3ReheatSimulation();
    const timers = [250, 700, 1200].map((ms) => setTimeout(() => fit(400), ms));
    return () => timers.forEach(clearTimeout);
  }, [ready, data, fit]);
  useEffect(() => { if (ready) fit(300); }, [box, ready, fit]);

  return (
    <div ref={stage} className="absolute inset-0">
      {ready && (
        <ForceGraph2D<GNode, GLink>
          ref={graph as never} graphData={data} width={box.w} height={box.h} backgroundColor="rgba(0,0,0,0)"
          warmupTicks={still ? 150 : 20} cooldownTicks={still ? 1 : 130} minZoom={0.1}
          enableZoomInteraction={false} enablePanInteraction={false} enableNodeDrag={false}
          onEngineStop={() => fit(500)}
          nodeLabel={(n) => `${n.id}, риск ${n.score}`}
          nodeCanvasObject={(n, ctx) => paintNode(ctx, n, size(n) * (n.id === hover ? 1.5 : 1))}
          nodePointerAreaPaint={(n, color, ctx) => {
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.arc(n.x!, n.y!, size(n) + 5, 0, 7);
            ctx.fill();
          }}
          linkCurvature="curve"
          linkColor={(l) => (l.risk >= ALERT ? "rgba(255,93,115,.9)" : "rgba(95,123,208,.17)")}
          linkWidth={(l) => (l.risk >= ALERT ? 2 : 0.7)}
          linkDirectionalParticles={(l) => (!still && l.risk >= ALERT ? 2 : 0)}
          linkDirectionalParticleSpeed={0.009} linkDirectionalParticleWidth={3.6} linkDirectionalParticleColor={() => "#ffc83d"}
          onNodeHover={(n) => setHover(n?.id ?? null)} onNodeClick={(n) => onAccount(n.id)}
        />
      )}
    </div>
  );
}
