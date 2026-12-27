import { motion } from "framer-motion";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import type { CaseChain } from "../lib/case";
import { clockTime, dayMonth, duration, money, parseTime } from "../lib/format";

const LANE = 44;
const TOP = 34;
const LEFT = 92;
const RIGHT = 104;
const press = (action?: () => void) => action && {
  role: "button", tabIndex: 0, onClick: action,
  onKeyDown: (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); action(); } },
};

/**
 * Time runs left to right and every account is a lane. The gold line is the money: it runs
 * along a lane while an account holds it and jumps when it is transferred.
 */
export function ChainDiagram({ chain, onTx, onAccount }: {
  chain: CaseChain; onTx?: (id: string) => void; onAccount?: (id: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [measured, setMeasured] = useState(900);
  const clip = useId();
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setMeasured(entry.contentRect.width));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  const { stops, legs, kind } = chain;
  const width = Math.max(measured, 340);
  const height = TOP + LANE * (stops.length - 1) + 30;
  const start = parseTime(legs[0].timestamp);
  const x = (t: string) => LEFT + 34 + ((parseTime(t) - start) / Math.max(chain.duration, 1)) * (width - LEFT - RIGHT - 34);
  const y = (id: string) => TOP + stops.indexOf(id) * LANE;
  const biggest = Math.max(...legs.map((l) => l.amount), 1);
  const thick = (n: number) => 3 + 7 * Math.min(1, n / biggest);

  // In a tight ring the closing arrow would cover the amount before it, so that amount moves left.
  const closing = kind === "ring" && legs.length > 1 && x(legs[legs.length - 1].timestamp) - x(legs[legs.length - 2].timestamp) < 90;

  let pot = 0;
  const holds = legs.slice(0, -1).map((leg, i) => {
    const next = legs[i + 1];
    pot += leg.amount;
    return {
      id: leg.transaction_id, x1: x(leg.timestamp), x2: x(next.timestamp), y: y(leg.receiver_account),
      w: thick(kind === "collect" ? pot : leg.amount),
      text: kind === "collect" || (i === legs.length - 3 && closing) ? "" : duration(parseTime(next.timestamp) - parseTime(leg.timestamp)),
    };
  });
  let lastTick = -Infinity;
  const ticks = legs.filter((leg) => {
    if (x(leg.timestamp) - lastTick < 46) return false;
    lastTick = x(leg.timestamp);
    return true;
  });

  return (
    <div ref={box} className="route scroll-dark overflow-x-auto overflow-y-hidden">
      <svg key={chain.key} width={width} height={height} className="block" role="group" aria-label={`Маршрут денег: ${stops.join(", ")}`}>
        <clipPath id={clip}>
          <motion.rect x="0" y="0" height={height} initial={{ width: 0 }} animate={{ width }} transition={{ duration: 1.2, ease: [0.4, 0, 0.3, 1] }} />
        </clipPath>
        <text className="tick" x="0" y="12">{dayMonth(legs[0].timestamp)}</text>
        {ticks.map((leg) => (
          <text key={leg.transaction_id} className="tick" x={x(leg.timestamp)} y="12" textAnchor="middle">{clockTime(leg.timestamp)}</text>
        ))}
        {stops.map((id) => (
          <g key={id} className="lane" {...press(onAccount && (() => onAccount(id)))} aria-label={`Счёт ${id}`}>
            <rect x="0" y={y(id) - 15} width={LEFT - 6} height="30" fill="transparent" />
            <text x="0" y={y(id) + 5}>{id}</text>
            <line x1={LEFT} x2={width} y1={y(id)} y2={y(id)} />
          </g>
        ))}
        <g clipPath={`url(#${clip})`}>
          {holds.map((h) => <line key={h.id} className="flow" x1={h.x1} x2={h.x2} y1={h.y} y2={h.y} strokeWidth={h.w} />)}
          {legs.map((leg, i) => {
            const cx = x(leg.timestamp);
            const from = y(leg.sender_account);
            const to = y(leg.receiver_account);
            const dir = Math.sign(to - from) || 1;
            const last = i === legs.length - 1;
            const crowded = closing && i === legs.length - 2;
            return (
              <g
                key={leg.transaction_id} className="leg" {...press(onTx && (() => onTx(leg.transaction_id)))}
                aria-label={`${leg.sender_account}, перевод ${money(leg.amount)} на ${leg.receiver_account} в ${clockTime(leg.timestamp)}`}
              >
                <title>{`${leg.sender_account} → ${leg.receiver_account}\n${money(leg.amount)}, ${clockTime(leg.timestamp)}`}</title>
                <line className="hit" x1={cx} x2={cx} y1={from} y2={to} />
                <line className="flow" x1={cx} x2={cx} y1={from} y2={to - dir * (last ? 12 : 0)} strokeWidth={thick(leg.amount)} />
                <circle className="stop" cx={cx} cy={from} r={thick(leg.amount) / 2 + 2.5} />
                {last
                  ? <path className="head" d={`M${cx - 9} ${to - dir * 14}H${cx + 9}L${cx} ${to}Z`} />
                  : <circle className="joint" cx={cx} cy={to} r={thick(leg.amount) / 2} />}
                {(kind !== "collect" || last) && (
                  <text className="amount" x={crowded ? cx - 11 : cx + 11} textAnchor={crowded ? "end" : "start"} y={(last ? (from + to) / 2 : from + (dir * LANE) / 2) + 5}>
                    {money(leg.amount)}
                  </text>
                )}
              </g>
            );
          })}
          {holds.map((h) => h.text && h.x2 - h.x1 > 66
            ? <text key={h.id} className="hold" x={(h.x1 + h.x2) / 2} y={h.y + 21} textAnchor="middle">{h.text}</text>
            : null)}
        </g>
      </svg>
    </div>
  );
}
