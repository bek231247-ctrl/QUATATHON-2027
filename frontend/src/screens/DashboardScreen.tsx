import { motion, useReducedMotion } from "framer-motion";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChainDiagram } from "../components/ChainDiagram";
import { NetworkMap } from "../components/NetworkMap";
import type { RiskLevel, Transaction } from "../api/types";
import { CountUp, CustomMark, LevelShape, RiskBadge } from "../components/ui";
import { CHAIN_NAME, type CaseChain } from "../lib/case";
import { clockTime, count, counted, dayMonth, duration, money, moneyShort, parseTime, plural } from "../lib/format";
import { ALERT, lacksReasons, LEVEL, LEVELS, needsEthicsWarning } from "../lib/risk";
import { schemeTotals, type SchemeId } from "../lib/schemes";
import { useRoom } from "../state/CaseContext";

const AXIS = { fill: "#aab8e0", fontSize: 14 };
const TIP = { background: "#f3f6ff", border: 0, borderRadius: 10, color: "#0a1130", fontWeight: 600 };
const REST = "#5168b8";

export default function DashboardScreen() {
  const { c, open, replay, showOperations } = useRoom();
  const still = useReducedMotion() ?? false;
  const { summary, transactions, accounts } = c.data;
  const n = c.suspicious.length;

  const calm = useMemo(
    () => LEVELS.filter((level) => level !== "high").map((level) => ({ level, count: transactions.filter((t) => t.level === level).length })),
    [transactions],
  );
  const hours = useMemo(() => {
    const list = Array.from({ length: 24 }, (_, hour) => ({ hour, risky: 0, rest: 0 }));
    for (const t of transactions) {
      const h = list[new Date(parseTime(t.timestamp)).getUTCHours()];
      if (t.risk_score >= ALERT) h.risky++;
      else h.rest++;
    }
    return list;
  }, [transactions]);
  const top = useMemo(
    () => accounts.filter((a) => a.level !== "low").toSorted((a, b) => b.risk_score - a.risk_score).slice(0, 8),
    [accounts],
  );
  const weak = useMemo(() => [...transactions, ...accounts].filter((i) => needsEthicsWarning(i) || lacksReasons(i)).length, [transactions, accounts]);

  return (
    <div className="pb-10">
      <section className="relative isolate overflow-hidden border-b border-room-line bg-room-deep">
        <div className="absolute inset-y-0 left-[34%] right-0 -z-10 max-xl:left-[48%] max-lg:left-0 max-lg:opacity-40">
          <NetworkMap c={c} onAccount={(id) => open({ kind: "account", id })} />
        </div>
        <div className="pointer-events-none flex min-h-[470px] flex-col justify-between gap-8 px-8 pb-6 pt-8 [&_button]:pointer-events-auto">
          <div className="max-w-[430px]">
            {n ? (
              <h1>
                <span className="block text-[clamp(8rem,13vw,12rem)] font-black leading-[.78] tracking-[-.02em] text-high"><CountUp value={n} format={count} /></span>
                <span className="mt-5 block text-5xl leading-[.95]">{plural(n, "операция ждёт", "операции ждут", "операций ждут")} проверки</span>
              </h1>
            ) : <h1 className="text-6xl">Подозрительных операций нет</h1>}
            {n > 0 && <p className="mt-3 text-xl text-room-soft">на сумму <b className="text-money">{money(c.suspicious.reduce((sum, t) => sum + t.amount, 0))}</b></p>}
            <div className="mt-6 flex flex-wrap gap-3">
              <button type="button" className="btn btn-main !min-h-12 px-6 text-lg" onClick={() => showOperations({ level: n ? "high" : "all" })}>{n ? "Разобрать операции" : "Все операции"}</button>
              {c.chains[0] && <button type="button" className="btn !min-h-12 px-5 text-lg" onClick={() => replay(c.chains[0].key)}>Пойти за деньгами</button>}
            </div>
          </div>
          <dl className="flex flex-wrap items-end gap-x-12 gap-y-4">
            <Counter label="операций в файле" value={summary.transactions} format={count} />
            <Counter label="счетов" value={summary.accounts} format={count} />
            <Counter label="общая сумма" value={summary.total_amount} format={money} gold />
          </dl>
        </div>
      </section>
      <div className="mx-auto max-w-[1720px] px-6">

      {weak > 0 && (
        <p role="note" className="mt-6 rounded-xl border-2 border-[#ffa04a] bg-[#3a2540] px-5 py-3">
          <b>Проверьте оценки.</b> У {counted(weak, "записи", "записей", "записей")} высокий риск объяснён только городом, каналом или возрастом счёта либо не объяснён совсем. Этого мало для вывода.
        </p>
      )}

      {n > 0 && (
        <Findings
          suspicious={c.suspicious} calm={calm}
          onScheme={(scheme) => showOperations({ level: "high", scheme })} onLevel={(level) => showOperations({ level })}
        />
      )}

      <Routes chains={c.chains} onTx={(id) => open({ kind: "tx", id })} onAccount={(id) => open({ kind: "account", id })} onReplay={replay} />

      <div className="mt-5 grid gap-5 xl:grid-cols-[6fr_5fr]">
        <section className="panel min-w-0 p-6">
          <h2 className="text-3xl">Активность по часам</h2>
          <p className="flex flex-wrap gap-x-5 text-room-soft">
            <span><i className="mr-1.5 inline-block size-3 rounded-sm" style={{ background: LEVEL.high.color }} />Подозрительные</span>
            <span><i className="mr-1.5 inline-block size-3 rounded-sm" style={{ background: REST }} />Остальные</span>
          </p>
          <div className="mt-3 h-[310px]">
            <ResponsiveContainer>
              <BarChart data={hours} margin={{ left: -18, right: 4, top: 6, bottom: 0 }} barCategoryGap={2}>
                <CartesianGrid vertical={false} stroke="#223071" />
                <XAxis dataKey="hour" tick={AXIS} axisLine={{ stroke: "#4a5fae" }} tickLine={false} interval={2} tickFormatter={(h) => `${h}:00`} />
                <YAxis tick={AXIS} axisLine={false} tickLine={false} allowDecimals={false} />
                <Tooltip cursor={{ fill: "#1a2760" }} contentStyle={TIP} itemStyle={{ color: "#0a1130" }} labelFormatter={(h) => `С ${h}:00 до ${h}:59`} />
                <Bar dataKey="risky" name="Подозрительные" stackId="h" fill={LEVEL.high.color} stroke="#101a44" isAnimationActive={!still} className="cursor-pointer" onClick={(_, i) => showOperations({ level: "high", hourFrom: i, hourTo: i })} />
                <Bar dataKey="rest" name="Остальные" stackId="h" fill={REST} stroke="#101a44" radius={[3, 3, 0, 0]} isAnimationActive={!still} className="cursor-pointer" onClick={(_, i) => showOperations({ hourFrom: i, hourTo: i })} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="panel min-w-0 p-6">
          <h2 className="text-3xl">Топ счетов по риску</h2>
          {top.length ? (
            <ul className="mt-3">
              {top.map((a, i) => (
                <motion.li key={a.id} initial={{ opacity: 0, x: 18 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2 + i * 0.05 }} className="border-b border-room-line last:border-0">
                  <button type="button" onClick={() => open({ kind: "account", id: a.id })} className="grid w-full grid-cols-[62px_84px_minmax(0,1fr)] items-baseline gap-2 px-1 py-2 text-left hover:bg-room-lift">
                    <RiskBadge score={a.risk_score} level={a.level} label={false} />
                    <b>{a.id}</b>
                    <span className="truncate text-room-soft" title={a.reasons[0]?.text}>{a.reasons[0]?.text ?? "Причина не указана"}</span>
                  </button>
                </motion.li>
              ))}
            </ul>
          ) : <p className="mt-3 text-room-soft">Счетов со средним и высоким риском нет.</p>}
        </section>
      </div>
      </div>
    </div>
  );
}

function Counter({ label, value, format, gold }: { label: string; value: number; format: (n: number) => string; gold?: boolean }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-room-soft">{label}</dt>
      <dd className={`font-display text-4xl font-extrabold leading-none ${gold ? "text-money" : ""}`}><CountUp value={value} format={format} /></dd>
    </div>
  );
}

function Findings({ suspicious, calm, onScheme, onLevel }: {
  suspicious: Transaction[]; calm: { level: RiskLevel; count: number }[]; onScheme: (id: SchemeId) => void; onLevel: (level: RiskLevel) => void;
}) {
  const found = useMemo(() => schemeTotals(suspicious), [suspicious]);
  return (
    <section className="panel mt-5 p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1">
        <h2 className="text-3xl">Что нашли</h2>
        <p className="flex flex-wrap gap-x-5 text-room-soft">
          {calm.map((l) => (
            <button key={l.level} type="button" className="inline-flex items-center gap-1.5 hover:text-white hover:underline" onClick={() => onLevel(l.level)}>
              <LevelShape level={l.level} color={LEVEL[l.level].color} />{LEVEL[l.level].name} риск: {count(l.count)}
            </button>
          ))}
        </p>
      </div>
      <ul className="mt-4 grid grid-cols-[repeat(auto-fit,minmax(178px,1fr))] gap-3 max-sm:grid-cols-1">
        {found.map((s) => (
          <li key={s.id}>
            <button
              type="button" onClick={() => onScheme(s.id)}
              className="flex h-full w-full flex-col items-start rounded-xl bg-paper-dim px-4 py-3.5 text-left hover:bg-[#24347c] max-sm:grid max-sm:grid-cols-[52px_1fr] max-sm:gap-x-3"
            >
              <span className="font-display text-5xl font-extrabold leading-none text-high max-sm:row-span-3 max-sm:text-4xl">{count(s.count)}</span>
              <b className="mt-2 text-lg leading-tight max-sm:mt-0">{s.name}</b>
              <span className="mt-1 text-[15px] leading-snug text-room-soft">{s.about}</span>
              {s.custom && <span className="mt-2"><CustomMark /></span>}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Routes({ chains, onTx, onAccount, onReplay }: {
  chains: CaseChain[]; onTx: (id: string) => void; onAccount: (id: string) => void; onReplay: (key: string) => void;
}) {
  const [picked, setPicked] = useState(0);
  const chain = chains[picked];
  if (!chain) {
    return <p className="mt-10 border-y border-room-line py-6 text-lg text-room-soft">Цепочек посредников в этом файле не найдено.</p>;
  }
  return (
    <section className="panel mt-5 grid gap-x-6 gap-y-5 p-6 max-sm:p-3 lg:grid-cols-[300px_minmax(0,1fr)]">
      <div>
        <h2 className="mb-3 text-2xl">Маршруты денег: {chains.length}</h2>
        <div className="scroll-dark max-h-[330px] overflow-y-auto max-lg:max-h-[190px]" role="group" aria-label="Найденные маршруты">
          {chains.map((r, i) => (
            <button
              key={r.key} type="button" aria-pressed={i === picked} onClick={() => setPicked(i)}
              className={`mb-1.5 grid w-full grid-cols-[1fr_auto] gap-x-3 rounded-xl px-3.5 py-2.5 text-left ${i === picked ? "bg-[#2b3d92]" : "hover:bg-paper-dim"}`}
            >
              <b>{CHAIN_NAME[r.kind]}</b>
              <span className="font-bold text-money">{moneyShort(r.arrived)}</span>
              <small className="text-[15px] text-room-soft">{dayMonth(r.legs[0].timestamp)}, {clockTime(r.legs[0].timestamp)}</small>
              <small className="text-right text-[15px] text-room-soft">риск {r.score}</small>
            </button>
          ))}
        </div>
      </div>
      <div className="min-w-0 rounded-2xl bg-room-deep p-6 max-sm:p-3">
        <ChainDiagram chain={chain} onTx={onTx} onAccount={onAccount} />
        <div className="mt-5 flex flex-wrap items-center gap-x-8 gap-y-3">
          <p className="min-w-[min(280px,100%)] max-w-[72ch] flex-1 text-lg">
            {story(chain)}{" "}
            {chain.legs.some((l) => l.reasons.some((r) => r.is_custom)) && <CustomMark />}
          </p>
          <button type="button" className="btn ml-auto max-sm:w-full" onClick={() => onReplay(chain.key)}>Показать цепочку на графе</button>
        </div>
      </div>
    </section>
  );
}

function story(r: CaseChain): string {
  const first = r.legs[0];
  const last = r.legs[r.legs.length - 1];
  const time = duration(r.duration);
  if (r.kind === "ring") return `За ${time} деньги прошли ${counted(r.stops.length, "счёт", "счёта", "счетов")} и вернулись на ${first.sender_account}. Вернулось ${money(last.amount)} из ${money(first.amount)}.`;
  if (r.kind === "split") {
    const hub = first.receiver_account;
    const parts = r.legs.filter((l) => l.sender_account === hub).length;
    return `${hub} получил ${money(first.amount)} и разделил на ${counted(parts, "счёт", "счёта", "счетов")}. За ${time} на ${last.receiver_account} снова собралось ${money(r.arrived)}.`;
  }
  if (r.kind === "relay") return `Деньги дошли от ${first.sender_account} до ${last.receiver_account} за ${time} через ${counted(r.stops.length - 2, "посредника", "посредников", "посредников")}.`;
  return `${last.sender_account} получил ${counted(r.legs.length - 1, "перевод", "перевода", "переводов")} и за ${time} отправил ${money(last.amount)} на ${last.receiver_account} одной операцией.`;
}
