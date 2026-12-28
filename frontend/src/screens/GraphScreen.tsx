import { useReducedMotion } from "framer-motion";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import { LevelShape, RiskBadge, Segmented } from "../components/ui";
import { CHAIN_NAME } from "../lib/case";
import { clockTime, counted, dateTime, dayMonth, money, moneyShort } from "../lib/format";
import { paintNode } from "../lib/paint";
import { around, chainGraph, communityGraph, type GLink, type GNode } from "../lib/network";
import { ALERT, LEVEL, LEVELS } from "../lib/risk";
import { useRoom } from "../state/CaseContext";

const GOLD = "#ffc83d";
// None of these is a risk colour, the gold of money or the blue of the selection.
const COMMUNITY_COLORS = ["#34d399", "#f27ee0", "#b5e853", "#a78bfa", "#e8ecff"];
const STEP_MS = 1700;
const radius = (n: GNode, focus: string) => (n.id === focus ? 11 : n.level === "high" ? 7.5 : n.level === "medium" ? 7 : 5);

export default function GraphScreen() {
  const { c, focus, showOnGraph, chain: chainKey, replay, community: communityId, selectCommunity, open, subject } = useRoom();
  const still = useReducedMotion() ?? false;
  const [hops, setHops] = useState<1 | 2>(1);
  const [riskyOnly, setRiskyOnly] = useState(false);
  const [colorCommunities, setColorCommunities] = useState(true);
  const [hover, setHover] = useState<string | null>(null);
  const [draft, setDraft] = useState(focus);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const stage = useRef<HTMLDivElement>(null);
  const graph = useRef<ForceGraphMethods<GNode, GLink> | undefined>(undefined);
  const mustFit = useRef(true);

  const communityColor = useMemo(() => {
    const map = new Map<string, string>();
    c.communities.forEach((comm, i) => map.set(comm.community_id, COMMUNITY_COLORS[i % COMMUNITY_COLORS.length]));
    return map;
  }, [c.communities]);

  const chain = useMemo(() => c.chains.find((x) => x.key === chainKey) ?? null, [c, chainKey]);
  const activeCommunity = useMemo(
    () => (chain ? null : c.communities.find((x) => x.community_id === communityId) ?? null),
    [c.communities, chain, communityId],
  );
  const data = useMemo(
    () => (chain ? chainGraph(c, chain) : activeCommunity ? communityGraph(c, activeCommunity) : around(c, focus, hops, riskyOnly)),
    [c, chain, activeCommunity, focus, hops, riskyOnly],
  );
  // Progress belongs to one chain: a different chain always starts from the beginning.
  const [run, setRun] = useState({ key: "", step: 0, playing: true });
  const { step, playing } = run.key === chain?.key ? run : { step: 0, playing: true };
  const play = useCallback((next: number, on: boolean) => setRun({ key: chain?.key ?? "", step: next, playing: on }), [chain]);

  useEffect(() => setDraft(focus), [focus]);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    watch.observe(stage.current!);
    return () => watch.disconnect();
  }, []);

  const ready = size.w > 0;
  // zoomToFit has no upper limit, so three accounts would fill the whole stage.
  const fit = useCallback(() => {
    const box = graph.current?.getGraphBbox();
    if (!box) return;
    const [w, h] = [box.x[1] - box.x[0], box.y[1] - box.y[0]];
    const ms = still ? 0 : 600;
    graph.current?.centerAt((box.x[0] + box.x[1]) / 2, (box.y[0] + box.y[1]) / 2, ms);
    graph.current?.zoom(Math.min(2.2, (size.w - 130) / Math.max(w, 1), (size.h - 150) / Math.max(h, 1)), ms);
  }, [size, still]);
  useEffect(() => {
    if (!ready) return;
    mustFit.current = true;
    graph.current?.d3Force("charge")?.strength(-230);
    graph.current?.d3Force("link")?.distance(data.nodes.length > 40 ? 90 : 75);
    graph.current?.d3ReheatSimulation();
  }, [data, ready]);
  // Opening the side panel narrows the stage.
  useEffect(() => {
    if (!ready) return;
    const timer = setTimeout(fit, 350);
    return () => clearTimeout(timer);
  }, [ready, fit]);

  // Replay: one transfer at a time, in the order the money moved.
  useEffect(() => {
    if (!chain || !playing) return;
    const timer = setTimeout(() => play(step + 1, step + 1 < chain.legs.length), step === 0 ? 1100 : STEP_MS);
    return () => clearTimeout(timer);
  }, [chain, playing, step, play]);
  useEffect(() => {
    if (!chain || step === 0) return;
    const link = data.links[step - 1];
    if (!link || still) return;
    const timers = [0, 160, 320].map((ms) => setTimeout(() => graph.current?.emitParticle(link), ms));
    return () => timers.forEach(clearTimeout);
  }, [chain, step, data, still]);

  const reached = useMemo(() => {
    if (!chain) return null;
    const ids = new Set([chain.legs[0].sender_account]);
    for (const leg of chain.legs.slice(0, step)) ids.add(leg.sender_account).add(leg.receiver_account);
    return ids;
  }, [chain, step]);

  const lit = hover ?? (subject?.kind === "account" ? subject.id : null);
  const near = useMemo(() => {
    if (chain || !lit || !data.nodes.some((n) => n.id === lit)) return null;
    const ids = new Set([lit]);
    for (const l of data.links) {
      if (l.from === lit) ids.add(l.to);
      if (l.to === lit) ids.add(l.from);
    }
    return ids;
  }, [chain, lit, data]);

  const dimNode = (id: string) => (reached ? !reached.has(id) : near ? !near.has(id) : false);
  const dimLink = (l: GLink) => (chain ? l.step >= step : near ? l.from !== lit && l.to !== lit : false);
  const linkColor = (l: GLink) => {
    if (dimLink(l)) return "rgba(95,123,208,.16)";
    if (chain) return l.step === step - 1 ? "#ffe7a6" : GOLD;
    return l.risk >= ALERT ? "rgba(255,93,115,.9)" : data.links.length > 200 ? "rgba(110,138,225,.16)" : "rgba(110,138,225,.5)";
  };
  const biggest = data.links.reduce((m, l) => Math.max(m, l.amount), 1);

  const select = (n: GNode) => {
    open({ kind: "account", id: n.id });
    mustFit.current = false;
    // Wait for the panel to finish resizing the stage, then fly to the account.
    setTimeout(() => {
      graph.current?.centerAt(n.x, n.y, still ? 0 : 700);
      graph.current?.zoom(2.6, still ? 0 : 700);
    }, 420);
  };
  const known = c.account.has(draft.trim().toUpperCase());
  const leg = chain && step > 0 ? chain.legs[step - 1] : null;
  const listed = useMemo(() => [...data.nodes].sort((a, b) => b.score - a.score), [data]);

  return (
    <div className="grid h-full grid-cols-[310px_minmax(0,1fr)] max-md:grid-cols-1 max-md:grid-rows-[32vh_minmax(0,1fr)]">
      <div className="scroll-dark overflow-y-auto border-r border-room-line bg-room px-5 py-6 max-md:border-b max-md:border-r-0 max-md:py-4">
        <h1 className="text-5xl max-md:text-3xl">Граф</h1>
        <form className="mt-4 max-md:mt-2" onSubmit={(e) => { e.preventDefault(); if (known) showOnGraph(draft.trim().toUpperCase()); }}>
          <label htmlFor="focus" className="font-semibold">Счёт в центре</label>
          <div className="mt-1 flex gap-2">
            <input id="focus" list="accounts" className="field w-full" value={draft} onChange={(e) => setDraft(e.target.value)} />
            <button type="submit" className="btn" disabled={!known}>Найти</button>
          </div>
          <datalist id="accounts">{c.data.accounts.map((a) => <option key={a.id} value={a.id} />)}</datalist>
          {draft && !known && <p className="mt-1 text-room-soft">Такого счёта в файле нет.</p>}
        </form>
        {!chain && (
          <div className="mt-4 grid justify-items-start gap-3">
            {!activeCommunity && (
              <>
                <Segmented label="Глубина связей" value={hops} onChange={setHops} options={[{ value: 1, label: "1 шаг" }, { value: 2, label: "2 шага" }]} />
                <label className="flex cursor-pointer items-center gap-2">
                  <input type="checkbox" className="size-[18px] accent-[#45d0ea]" checked={riskyOnly} onChange={(e) => setRiskyOnly(e.target.checked)} />
                  Только подозрительные переводы
                </label>
              </>
            )}
            {c.communities.length > 0 && (
              <label className="flex cursor-pointer items-center gap-2">
                <input type="checkbox" className="size-[18px] accent-[#45d0ea]" checked={colorCommunities} onChange={(e) => setColorCommunities(e.target.checked)} />
                Обвести сообщества цветом
              </label>
            )}
          </div>
        )}

        <h2 className="mt-7 text-2xl">Цепочки: {c.chains.length}</h2>
        {c.chains.length === 0 && <p className="text-room-soft">Цепочек посредников не найдено.</p>}
        <ul className="mt-2">
          {c.chains.map((x) => (
            <li key={x.key}>
              <button
                type="button" aria-pressed={x === chain} onClick={() => replay(x === chain ? null : x.key)}
                className={`mb-1.5 w-full rounded-xl px-3.5 py-2.5 text-left ${x === chain ? "bg-[#24347c] ring-2 ring-money" : "bg-paper hover:bg-room-lift"}`}
              >
                <b>{CHAIN_NAME[x.kind]}</b>
                <span className="block text-[15px] text-room-soft">{counted(x.stops.length, "счёт", "счёта", "счетов")}, {moneyShort(x.arrived)}, {dayMonth(x.legs[0].timestamp)}</span>
              </button>
            </li>
          ))}
        </ul>

        <div className="mt-7 flex items-baseline justify-between gap-2">
          <h2 className="text-2xl">Сообщества: {c.communities.length}</h2>
          {activeCommunity && (
            <button type="button" className="textlink text-sm" onClick={() => selectCommunity(null)}>Сбросить</button>
          )}
        </div>
        {c.communities.length === 0 && <p className="text-room-soft">Связанных групп повышенного риска нет.</p>}
        <ul className="mt-2">
          {c.communities.slice(0, 12).map((comm) => {
            const active = activeCommunity?.community_id === comm.community_id;
            const swatch = communityColor.get(comm.community_id) ?? "#45d0ea";
            return (
              <li key={comm.community_id}>
                <button
                  type="button"
                  aria-pressed={active}
                  onClick={() => selectCommunity(active ? null : comm.community_id)}
                  className={`mb-1.5 w-full rounded-xl px-3.5 py-2.5 text-left ${active ? "bg-[#24347c] ring-2 ring-sky" : "bg-paper hover:bg-room-lift"}`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2 font-semibold">
                      <i className="inline-block size-2.5 shrink-0 rounded-full" style={{ background: swatch }} aria-hidden="true" />
                      <span>{comm.community_id}: {comm.label}</span>
                    </span>
                    <span className="text-sm font-bold text-room-soft">{comm.max_risk_score}</span>
                  </span>
                  <span className="mt-0.5 block text-[14px] text-room-soft">
                    {counted(comm.size, "счёт", "счёта", "счетов")}, {moneyShort(comm.total_volume)}
                    {comm.has_cycle && " · Кольцо"}
                    {comm.has_relay && " · Цепочка"}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        <details className="mt-6">
          <summary className="font-semibold">Счета на экране списком: {listed.length}</summary>
          <ul className="mt-2">
            {listed.map((n) => (
              <li key={n.id}>
                <button type="button" onClick={() => select(n)} className="flex w-full items-baseline gap-3 px-1 py-1 text-left hover:bg-room-lift">
                  <RiskBadge score={n.score} level={n.level} label={false} />{n.id}
                </button>
              </li>
            ))}
          </ul>
        </details>
      </div>

      <div className="flex min-h-0 min-w-0 flex-col">
      <div ref={stage} className="relative min-h-0 flex-1 overflow-hidden bg-room-deep [background-image:radial-gradient(#1b2860_1.2px,transparent_1.2px)] [background-size:26px_26px]">
        {ready && (
          <ForceGraph2D<GNode, GLink>
            ref={graph as never} graphData={data} width={size.w} height={size.h} backgroundColor="rgba(0,0,0,0)"
            warmupTicks={40} cooldownTicks={90} minZoom={0.3} maxZoom={6}
            onEngineStop={() => { if (mustFit.current) { mustFit.current = false; fit(); } }}
            nodeLabel={(n) => `${n.id}, риск ${n.score}`}
            nodeCanvasObject={(n, ctx, scale) => {
              const r = radius(n, chain || activeCommunity ? "" : focus);
              ctx.globalAlpha = dimNode(n.id) ? 0.22 : 1;
              if (colorCommunities && n.community && communityColor.has(n.community)) {
                ctx.beginPath();
                ctx.arc(n.x!, n.y!, r + 3.2, 0, 2 * Math.PI);
                ctx.strokeStyle = communityColor.get(n.community)!;
                ctx.lineWidth = 2;
                ctx.stroke();
              }
              if ((!chain && !activeCommunity && n.id === focus) || n.id === lit) {
                ctx.beginPath();
                ctx.arc(n.x!, n.y!, r + 5.5, 0, 2 * Math.PI);
                ctx.strokeStyle = "#45d0ea";
                ctx.lineWidth = 1.6;
                ctx.stroke();
              }
              paintNode(ctx, n, r);
              if (chain || data.nodes.length <= 45 || n.level !== "low" || near?.has(n.id) || scale > 1.7) {
                const px = Math.min(15 / scale, 10);
                ctx.font = `600 ${px}px "Sofia Sans Condensed Variable", sans-serif`;
                ctx.textAlign = "center";
                ctx.textBaseline = "top";
                ctx.lineWidth = px / 3.5;
                ctx.strokeStyle = "#060b22";
                ctx.strokeText(n.id, n.x!, n.y! + r + 3.5);
                ctx.fillStyle = "#f3f6ff";
                ctx.fillText(n.id, n.x!, n.y! + r + 3.5);
              }
              ctx.globalAlpha = 1;
            }}
            nodePointerAreaPaint={(n, color, ctx) => {
              ctx.fillStyle = color;
              ctx.beginPath();
              ctx.arc(n.x!, n.y!, radius(n, focus) + 4, 0, 2 * Math.PI);
              ctx.fill();
            }}
            linkLabel={(l) => `${l.from} → ${l.to}<br>${money(l.amount)}, переводов: ${l.transfers}<br>риск ${l.risk}`}
            linkCurvature="curve" linkColor={linkColor}
            linkWidth={(l) => (chain ? 2.5 : 0.8) + 3 * Math.sqrt(l.amount / biggest)}
            linkDirectionalArrowLength={chain ? 9 : 6} linkDirectionalArrowRelPos={0.72} linkDirectionalArrowColor={linkColor}
            linkDirectionalParticles={(l) => (still || chain || l.risk < ALERT || dimLink(l) ? 0 : 2)}
            linkDirectionalParticleSpeed={chain ? 0.014 : 0.006} linkDirectionalParticleWidth={chain ? 7 : 4} linkDirectionalParticleColor={() => GOLD}
            onNodeHover={(n) => setHover(n?.id ?? null)} onNodeClick={select}
          />
        )}

        <div className="pointer-events-none absolute inset-x-5 top-4 flex flex-wrap justify-between gap-x-6 gap-y-1 font-semibold">
          <span>
            {chain
              ? CHAIN_NAME[chain.kind]
              : activeCommunity
                ? `${activeCommunity.community_id} — ${activeCommunity.label}`
                : `${focus} и соседи`}
            : {counted(data.nodes.length, "счёт", "счёта", "счетов")}, {counted(data.links.length, "связь", "связи", "связей")}
          </span>
          <span className="flex gap-4">
            {LEVELS.map((l) => <span key={l} className="inline-flex items-center gap-1.5"><LevelShape level={l} color={LEVEL[l].color} />{LEVEL[l].name}</span>)}
          </span>
        </div>

        {!chain && data.links.length === 0 && (
          <div className="absolute inset-x-5 top-[62%] text-center">
            <p className="text-lg">У счёта {focus} нет {riskyOnly ? "подозрительных переводов" : "переводов другим счетам"}.</p>
            {riskyOnly && <button type="button" className="btn mt-3" onClick={() => setRiskyOnly(false)}>Показать все переводы</button>}
          </div>
        )}

        <div className="absolute bottom-5 right-5 flex gap-2">
          <button type="button" className="btn bg-room-deep" aria-label="Приблизить" onClick={() => graph.current?.zoom(graph.current.zoom() * 1.4, 250)}>+</button>
          <button type="button" className="btn bg-room-deep" aria-label="Отдалить" onClick={() => graph.current?.zoom(graph.current.zoom() / 1.4, 250)}>−</button>
          <button type="button" className="btn bg-room-deep" onClick={fit}>Весь граф</button>
        </div>

      </div>

      {chain && (
        <div className="flex flex-wrap items-center gap-x-8 gap-y-3 border-t border-room-line bg-paper px-6 py-4 max-sm:gap-x-4 max-sm:px-4 max-sm:py-3">
          <div aria-live="polite" className="min-h-[54px] w-[270px] max-sm:w-[165px]">
            {leg ? (
              <>
                <p className="text-room-soft">Перевод {step} из {chain.legs.length}, {step === 1 ? dateTime(leg.timestamp) : clockTime(leg.timestamp)}</p>
                <p className="text-lg font-semibold">{leg.sender_account} → {leg.receiver_account}</p>
              </>
            ) : <p className="text-lg">Начинаем со счёта {chain.legs[0].sender_account}</p>}
          </div>
          <div className="min-w-[160px] flex-1 max-sm:min-w-[130px]">
            <p className="font-display text-4xl font-extrabold leading-none text-money max-sm:text-3xl">{leg ? money(leg.amount) : "\u00a0"}</p>
            <div className="mt-2.5 flex h-1.5 gap-1" aria-hidden="true">
              {chain.legs.map((l, i) => <span key={l.transaction_id} className={`flex-1 rounded ${i < step ? "bg-money" : "bg-room-line"}`} />)}
            </div>
          </div>
          <div className="flex flex-wrap gap-2 max-sm:[&>.btn]:px-2.5">
            <button type="button" className="btn" disabled={step === 0} onClick={() => play(step - 1, false)}>Назад</button>
            <button type="button" className="btn btn-main" onClick={() => (step >= chain.legs.length ? play(0, true) : play(step, !playing))}>
              {step >= chain.legs.length ? "Повторить" : playing ? "Пауза" : "Продолжить"}
            </button>
            <button type="button" className="btn" disabled={step >= chain.legs.length} onClick={() => play(step + 1, false)}>Дальше</button>
            <button type="button" className="btn" onClick={() => replay(null)}>Закрыть</button>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
