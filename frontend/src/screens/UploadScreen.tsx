import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { analyze, ApiError, IS_MOCK, type Stage } from "../api/client";
import type { AnalyzeResponse } from "../api/types";
import { Brand, DemoLabel } from "../components/Brand";
import { MoneyField } from "../components/MoneyField";
import { CountUp } from "../components/ui";
import { checkFile, COLUMNS, type CheckedFile, type CheckResult } from "../lib/csv";
import { channelName, count, dateTime, money } from "../lib/format";

type Problem = Extract<CheckResult, { ok: false }>;
type State =
  | { step: "empty" }
  | { step: "checking" }
  | { step: "invalid"; problem: Problem; name: string }
  | { step: "ready"; checked: CheckedFile }
  | { step: "running"; checked: CheckedFile; stage: Stage; progress: number }
  | { step: "failed"; checked: CheckedFile; error: ApiError };

const DEMO_NAME = "Демо-набор.csv";
const DEMO_FILES = import.meta.glob<string>(
  ["../../../transactions.csv", "../../../contracts/sample_transactions.csv"],
  { query: "?raw", import: "default" },
);
const STAGES: { id: Stage; label: string }[] = [
  { id: "upload", label: "Отправляем файл" },
  { id: "score", label: "Сервер ищет признаки и считает риск" },
  { id: "read", label: "Получаем оценки и причины" },
  { id: "build", label: "Собираем связи между счетами" },
];
const ORDER: Stage[] = ["upload", "score", "read", "build", "done"];

export function UploadScreen({ onReady }: { onReady: (name: string, data: AnalyzeResponse) => void }) {
  const [state, setState] = useState<State>({ step: "empty" });
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function take(file: File) {
    setState({ step: "checking" });
    const result = await checkFile(file);
    setState(result.ok ? { step: "ready", checked: result.checked } : { step: "invalid", problem: result, name: file.name });
  }
  async function takeDemo() {
    setState({ step: "checking" });
    const load = DEMO_FILES["../../../transactions.csv"] ?? DEMO_FILES["../../../contracts/sample_transactions.csv"];
    if (!load) {
      setState({
        step: "invalid",
        name: DEMO_NAME,
        problem: { ok: false, title: "Демо-файл не найден", errors: ["Не удалось загрузить transactions.csv или contracts/sample_transactions.csv."], more: 0 },
      });
      return;
    }
    const csv = await load();
    await take(new File([csv], DEMO_NAME, { type: "text/csv" }));
  }
  async function run(checked: CheckedFile) {
    const control = new AbortController();
    request.current = control;
    setState({ step: "running", checked, stage: "upload", progress: 0 });
    try {
      const data = await analyze(
        checked.file,
        (stage, progress = 0) => setState({ step: "running", checked, stage, progress }),
        control.signal,
      );
      // Leave the finished checklist on screen long enough to be seen.
      await new Promise((resolve) => setTimeout(resolve, 700));
      if (!control.signal.aborted) onReady(checked.file.name.replace(/\.csv$/i, ""), data);
    } catch (e) {
      if (control.signal.aborted) return;
      setState({ step: "failed", checked, error: e instanceof ApiError ? e : new ApiError("Не удалось выполнить анализ") });
    }
  }
  const reset = () => {
    request.current?.abort();
    setState({ step: "empty" });
  };

  const busy = state.step === "running" || state.step === "checking";
  const pick = () => input.current?.click();
  const hasFile = "checked" in state;

  return (
    <main
      className="relative isolate flex min-h-screen flex-col overflow-hidden px-[clamp(20px,5vw,72px)] py-6"
      onDragOver={(e) => { e.preventDefault(); if (!busy) setOver(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const file = e.dataTransfer.files[0];
        if (file && !busy) void take(file);
      }}
    >
      <div className="absolute inset-0 -z-10 bg-room-deep">
        <MoneyField busy={state.step === "running"} />
        <div className={`absolute inset-0 transition-colors duration-500 ${hasFile ? "bg-room-deep/80" : "bg-[linear-gradient(90deg,#060b22_8%,#060b22cc_42%,#060b2200_75%)]"}`} />
      </div>
      <input
        ref={input} type="file" accept=".csv,text/csv" hidden aria-label="Файл CSV"
        onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) void take(file); }}
      />
      <header className="flex items-center justify-between"><Brand />{IS_MOCK && <DemoLabel />}</header>

      <AnimatePresence mode="wait">
        {!hasFile ? (
          <motion.div
            key="intro" exit={{ opacity: 0, y: -16 }}
            className="grid flex-1 items-center gap-x-[6vw] gap-y-10 py-10 lg:grid-cols-[7fr_5fr]"
          >
            <div>
              <h1 className="text-[clamp(3.2rem,6.7vw,7.6rem)] font-black leading-[.94]">
                {["Идите за деньгами.", "Раскройте сеть.", "Защитите людей."].map((line) => <span key={line} className="block lg:whitespace-nowrap">{line} </span>)}
              </h1>
              <p className="mt-6 max-w-[56ch] text-xl text-room-soft">
                TRACE Lite находит переводы, которые стоит проверить, объясняет причины и показывает связи между счетами. Решение принимаете вы.
              </p>
            </div>
            <section
              aria-label="Загрузка файла"
              className={`rounded-3xl border-2 border-dashed p-9 shadow-[0_30px_80px_rgb(2_5_18/.8)] transition ${over ? "scale-[1.02] border-money bg-room-lift" : "border-[#5f7bd0] bg-paper"}`}
            >
              <h2 className="text-4xl">{over ? "Отпустите файл" : "Перетащите CSV с операциями"}</h2>
              <div className="mt-5 flex flex-wrap gap-3">
                <button type="button" className="btn btn-main !min-h-12 px-6 text-lg" disabled={busy} onClick={pick}>Выбрать файл</button>
                <button type="button" className="btn !min-h-12 px-6 text-lg" disabled={busy} onClick={() => void takeDemo()}>Взять демо-набор</button>
              </div>
              <div aria-live="polite">
                {state.step === "checking" && <p className="mt-5 text-lg">Проверяем колонки и строки…</p>}
                {state.step === "invalid" && (
                  <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="paper mt-6 max-h-72 overflow-auto rounded-xl border-2 border-high bg-room-deep px-5 py-4">
                    <b className="text-lg">{state.problem.title}</b>
                    <p className="text-ink-soft">{state.name}</p>
                    <ul className="mt-2 grid gap-1 [overflow-wrap:anywhere]">
                      {state.problem.errors.map((e) => <li key={e}>{e}</li>)}
                    </ul>
                    {state.problem.more > 0 && <p className="mt-2 font-semibold">И ещё строк с ошибками: {count(state.problem.more)}</p>}
                  </motion.div>
                )}
              </div>
              <p className="mt-6 text-room-soft">Нужны колонки:</p>
              <p className="[overflow-wrap:anywhere]">{COLUMNS.join(", ")}</p>
            </section>
          </motion.div>
        ) : (
          <motion.div key="file" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="flex-1 py-8">
            <Ready state={state} onRun={run} onReset={reset} onDemo={() => void takeDemo()} />
          </motion.div>
        )}
      </AnimatePresence>
    </main>
  );
}

function Ready({ state, onRun, onReset, onDemo }: {
  state: Extract<State, { checked: CheckedFile }>;
  onRun: (c: CheckedFile) => void;
  onReset: () => void;
  onDemo: () => void;
}) {
  const { checked } = state;
  // Mock mode has scores for the built-in file only. Showing them for another file would be a lie.
  const foreign = IS_MOCK && checked.file.name !== DEMO_NAME;
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
      <section className="min-w-0">
        <h1 className="text-5xl [overflow-wrap:anywhere]">{checked.file.name}</h1>
        <dl className="mt-5 flex flex-wrap gap-x-12 gap-y-4">
          <Fact label="операций" value={checked.rows.length} format={count} />
          <Fact label="счетов" value={checked.accounts} format={count} />
          <Fact label="общая сумма" value={checked.total} format={money} money />
        </dl>
        {checked.notes.map((n) => <p key={n} className="mt-4">{n}</p>)}
        <div className="paper panel mt-6 overflow-x-auto">
          <table className="w-full whitespace-nowrap text-left text-sm">
            <caption className="px-5 pb-1 pt-4 text-left text-base font-bold">Первые строки файла</caption>
            <thead>
              <tr className="border-b-2 border-rule">
                {["Операция", "Дата и время", "Отправитель", "Получатель", "Сумма", "Канал", "Город", "Возраст, дн."].map((h) => (
                  <th key={h} className="px-2 first:pl-5 last:pr-5 py-2.5 font-semibold text-room-soft">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {checked.rows.slice(0, 8).map((r, i) => (
                <tr key={r.transaction_id} className="row-in border-b border-[#1f2c68] last:border-0" style={{ animationDelay: `${i * 45}ms` }}>
                  <td className="px-2 first:pl-5 last:pr-5 py-2">{r.transaction_id}</td>
                  <td className="px-2 first:pl-5 last:pr-5">{dateTime(r.timestamp)}</td>
                  <td className="px-2 first:pl-5 last:pr-5">{r.sender_account}</td>
                  <td className="px-2 first:pl-5 last:pr-5">{r.receiver_account}</td>
                  <td className="px-2 first:pl-5 last:pr-5 text-right font-bold text-money">{money(r.amount)}</td>
                  <td className="px-2 first:pl-5 last:pr-5">{channelName(r.channel)}</td>
                  <td className="px-2 first:pl-5 last:pr-5">{r.city}</td>
                  <td className="px-2 first:pl-5 last:pr-5 text-right">{r.sender_account_age_days}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <aside className="panel self-start p-7" aria-live="polite">
        {state.step === "running" ? (
          <>
            <h2 className="text-3xl">{state.stage === "done" ? "Анализ готов" : "Идёт анализ"}</h2>
            <ol className="mt-6 grid gap-5">
              {STAGES.map((s) => {
                const now = ORDER.indexOf(state.stage);
                const mine = ORDER.indexOf(s.id);
                return <StageLine key={s.id} label={s.label} state={now > mine ? "done" : now === mine ? "now" : "wait"} progress={s.id === "upload" ? state.progress : undefined} />;
              })}
            </ol>
            <button type="button" className="btn mt-8" disabled={state.stage === "done"} onClick={onReset}>Отменить</button>
          </>
        ) : foreign ? (
          <>
            <h2 className="text-3xl">Файл в порядке, но сервер отключён</h2>
            <p className="mt-3 text-room-soft">В демо-режиме есть оценки только для встроенного набора. Чтобы проверить свой файл, запустите интерфейс с сервером анализа.</p>
            <div className="mt-6 flex flex-wrap gap-3">
              <button type="button" className="btn btn-main" onClick={onDemo}>Взять демо-набор</button>
              <button type="button" className="btn" onClick={onReset}>Другой файл</button>
            </div>
          </>
        ) : (
          <>
            {state.step === "failed" ? (
              <div role="alert" className="mb-6 rounded-xl border-2 border-high bg-room-deep px-5 py-4 [overflow-wrap:anywhere]">
                <b className="text-lg">{state.error.message}</b>
                {state.error.details.map((d) => <p key={d} className="mt-1">{d}</p>)}
              </div>
            ) : (
              <>
                <h2 className="text-3xl">Файл проверен</h2>
                <p className="mt-3 text-room-soft">Все колонки на месте, ошибок в строках нет.</p>
              </>
            )}
            <div className="mt-6 flex flex-wrap gap-3">
              <button type="button" className="btn btn-main !min-h-12 px-6 text-lg" onClick={() => onRun(checked)}>
                {state.step === "failed" ? "Повторить анализ" : "Начать анализ"}
              </button>
              <button type="button" className="btn !min-h-12" onClick={onReset}>Другой файл</button>
            </div>
          </>
        )}
      </aside>
    </div>
  );
}

function Fact({ label, value, format, money: gold }: { label: string; value: number; format: (n: number) => string; money?: boolean }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-room-soft">{label}</dt>
      <dd className={`font-display text-5xl font-extrabold leading-none ${gold ? "text-money" : ""}`}><CountUp value={value} format={format} /></dd>
    </div>
  );
}

function StageLine({ label, state, progress }: { label: string; state: "done" | "now" | "wait"; progress?: number }) {
  return (
    <li className={`grid grid-cols-[28px_1fr] items-start gap-3 text-lg ${state === "wait" ? "text-room-soft" : ""}`} aria-current={state === "now" ? "step" : undefined}>
      <svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true">
        <circle cx="14" cy="14" r="11" fill={state === "done" ? "#ffc83d" : "none"} stroke={state === "wait" ? "#4a5fae" : "#ffc83d"} strokeWidth="2.5" />
        {state === "done" && (
          <motion.path d="m9 14.5 3.5 3.5L19.5 11" fill="none" stroke="#060b22" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} />
        )}
        {state === "now" && (
          <motion.circle cx="14" cy="14" r="5" fill="#ffc83d" animate={{ scale: [1, 0.55, 1] }} transition={{ repeat: Infinity, duration: 0.9 }} />
        )}
      </svg>
      <span>
        {label}
        {state === "done" && <span className="sr-only">, готово</span>}
        {state === "now" && progress !== undefined && (
          <span className="mt-2 block h-1.5 overflow-hidden rounded bg-room-line">
            <motion.span className="block h-full bg-money" animate={{ width: `${progress * 100}%` }} />
          </span>
        )}
      </span>
    </li>
  );
}
