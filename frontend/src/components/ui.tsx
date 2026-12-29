import { animate, motion, useReducedMotion } from "framer-motion";
import { useEffect, useRef, type ReactNode } from "react";
import type { Reason, RiskLevel } from "../api/types";
import { LEVEL } from "../lib/risk";

/** One shape per level, used in badges, charts and on the graph. */
export function LevelShape({ level, size = 12, color }: { level: RiskLevel; size?: number; color?: string }) {
  return (
    <svg viewBox="0 0 12 12" width={size} height={size} fill={color ?? "currentColor"} aria-hidden="true" className="shrink-0">
      {level === "high" && <path d="M6 .8 11.7 11H.3Z" />}
      {level === "medium" && <path d="M6 .4 11.6 6 6 11.6.4 6Z" />}
      {level === "low" && <circle cx="6" cy="6" r="4.4" />}
    </svg>
  );
}

export function RiskBadge({ score, level, label = true }: {
  score: number; level: RiskLevel; label?: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap font-bold" style={{ color: LEVEL[level].color }}>
      <LevelShape level={level} />
      <span className="min-w-[1.6em] text-lg leading-none">{score}</span>
      {label
        ? <span className="text-sm font-semibold">{LEVEL[level].name}</span>
        : <span className="sr-only">{LEVEL[level].name} риск</span>}
    </span>
  );
}

/** Large score for lists: number first, then shape and word, so colour is never the only cue. */
export function ScoreTile({ score, level }: { score: number; level: RiskLevel }) {
  const { color, name } = LEVEL[level];
  return (
    <span className="inline-grid w-[76px] justify-items-center rounded-xl py-1.5" style={{ color, background: `${color}22` }}>
      <span className="font-display text-3xl font-extrabold leading-none">{score}</span>
      <span className="mt-0.5 inline-flex items-center gap-1 text-[13px] font-bold"><LevelShape level={level} size={9} />{name}</span>
    </span>
  );
}

export function CustomMark() {
  return (
    <span className="inline-flex items-center gap-1 rounded bg-sky px-1.5 py-0.5 text-[13px] font-bold leading-tight text-room-deep">
      <svg viewBox="0 0 12 12" width="11" height="11" fill="currentColor" aria-hidden="true">
        <path d="m6 0 1.6 4.1 4.4.3-3.4 2.8 1.1 4.3L6 9.1l-3.7 2.4 1.1-4.3L0 4.4l4.4-.3Z" />
      </svg>
      Признак команды
    </span>
  );
}

export function ReasonList({ reasons }: { reasons: Reason[] }) {
  if (!reasons.length) return <p className="text-ink-soft">Сервер не прислал причин для этой оценки.</p>;
  return (
    <ul className="grid gap-2">
      {reasons.map((r, i) => (
        <motion.li
          key={r.text} initial={{ opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.15 + i * 0.09 }}
          className={`rounded-xl px-4 py-3 [overflow-wrap:anywhere] ${r.is_custom ? "bg-[#12386a] ring-2 ring-sky" : "bg-paper-dim"}`}
        >
          {r.is_custom && <span className="mb-1 block"><CustomMark /></span>}
          {r.text}
        </motion.li>
      ))}
    </ul>
  );
}

export function EthicsWarning({ children }: { children: ReactNode }) {
  return (
    <div role="note" className="rounded-md border-2 border-[#ffa04a] bg-[#3a2540] px-4 py-3">
      <b>Оценке не хватает оснований.</b> {children}
    </div>
  );
}

export function CountUp({ value, format }: { value: number; format: (n: number) => string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const still = useReducedMotion();
  useEffect(() => {
    if (still) {
      ref.current!.textContent = format(value);
      return;
    }
    const run = animate(0, value, {
      duration: 1.1, ease: [0.2, 0.7, 0.2, 1],
      onUpdate: (n) => { if (ref.current) ref.current.textContent = format(Math.round(n)); },
    });
    return () => run.stop();
  }, [value, format, still]);
  return (
    <>
      <span ref={ref} aria-hidden="true">{format(value)}</span>
      <span className="sr-only">{format(value)}</span>
    </>
  );
}

const integer = (n: number) => String(n);

/** The score on its 0–100 scale, with the limits of the levels marked. Short, so the reasons stay in view. */
export function RiskScale({ score, level }: { score: number; level: RiskLevel }) {
  const { color, name } = LEVEL[level];
  return (
    <figure className="mt-4" aria-label={`Риск ${score} из 100, ${name.toLowerCase()}`}>
      <div className="flex items-end gap-3" style={{ color }}>
        <span className="font-display text-6xl font-extrabold leading-[.85]"><CountUp value={score} format={integer} /></span>
        <span className="inline-flex items-center gap-1.5 text-lg font-semibold leading-none"><LevelShape level={level} /> {name} риск</span>
      </div>
      <div className="relative mt-3 h-2.5 overflow-hidden rounded-full bg-[#26356f]" aria-hidden="true">
        <motion.div
          className="h-full rounded-full" style={{ background: color }}
          initial={{ width: 0 }} animate={{ width: `${score}%` }} transition={{ duration: 0.9, ease: [0.2, 0.7, 0.2, 1] }}
        />
        {[40, 70].map((t) => <i key={t} className="absolute inset-y-0 w-[3px] -translate-x-1/2 bg-paper" style={{ left: `${t}%` }} />)}
      </div>
      <div className="relative mt-1 h-5 text-sm text-ink-soft" aria-hidden="true">
        {[40, 70].map((t) => <span key={t} className="absolute -translate-x-1/2" style={{ left: `${t}%` }}>{t}</span>)}
      </div>
    </figure>
  );
}

export function Segmented<T extends string | number>({ label, value, options, onChange, fill }: {
  /** Stretch over the full width with equal shares. */
  fill?: boolean;
  label: string; value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className={`${fill ? "flex" : "inline-flex"} rounded-xl border border-room-line bg-room-deep p-1`}>
      {options.map((o) => (
        <button
          key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}
          className={`inline-flex min-h-[34px] items-center gap-1.5 whitespace-nowrap rounded-lg font-bold ${fill ? "flex-auto justify-center px-1.5 max-sm:text-[15px]" : "px-3 max-sm:px-1.5 max-sm:text-[15px]"} ${
            o.value === value ? "bg-[#2b3d92] text-white" : "text-room-soft hover:text-white"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
