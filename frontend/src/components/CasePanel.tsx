import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { explainAccount } from "../api/client";
import type { AccountExplanation, Transaction } from "../api/types";
import { CHAIN_NAME } from "../lib/case";
import {
  accountReportJson,
  accountReportMarkdown,
  downloadText,
  localAssistantDraft,
  printAccountReport,
} from "../lib/export";
import { channelName, count, dateTime, money } from "../lib/format";
import { lacksReasons, needsEthicsWarning } from "../lib/risk";
import {
  REVIEW_STATUS_LABEL,
  useRoom,
  type ReviewEntry,
  type ReviewStatus,
  type Subject,
} from "../state/CaseContext";
import { ChainDiagram } from "./ChainDiagram";
import { EthicsWarning, ReasonList, RiskBadge, RiskScale, Segmented } from "./ui";

const REVIEW_STATUSES: ReviewStatus[] = ["new", "in_review", "false_positive"];

export function CasePanel({ subject }: { subject: Subject }) {
  const { c, open, marks, toggleMark, getReview, setReview, showOnGraph, selectCommunity, replay } = useRoom();
  const box = useRef<HTMLElement>(null);
  const id = `${subject.kind}:${subject.id}`;
  useEffect(() => {
    box.current?.scrollTo({ top: 0 });
    box.current?.focus({ preventScroll: true });
  }, [id]);

  const tx = subject.kind === "tx" ? c.tx.get(subject.id) : undefined;
  const account = subject.kind === "account" ? c.account.get(subject.id) : undefined;
  const item = tx ?? account;
  const marked = marks.has(id);
  const review = getReview(id);
  const openAccount = (a: string) => open({ kind: "account", id: a });
  const openTx = (t: string) => open({ kind: "tx", id: t });
  const chain = c.chains.find((x) => (tx ? x.transaction_ids.includes(tx.transaction_id) : x.stops.includes(subject.id)));
  const owner = tx ? tx.sender_account : subject.id;
  const ownerCommunity = c.communityByAccount.get(owner) ?? null;
  const history = (c.history.get(owner) ?? []).filter((t) => t !== tx);

  return (
    <motion.aside
      ref={box} tabIndex={-1} aria-label={tx ? `Операция ${subject.id}` : `Счёт ${subject.id}`}
      initial={{ x: 60, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 60, opacity: 0 }} transition={{ duration: 0.22, ease: "easeOut" }}
      className="paper z-20 w-[450px] shrink-0 overflow-y-auto border-l border-room-line bg-paper px-6 pb-10 pt-5 scroll-dark text-ink outline-none max-xl:absolute max-xl:inset-y-0 max-xl:right-0 max-xl:shadow-[-12px_0_40px_rgb(2_5_18/.7)] max-sm:w-full"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-ink-soft">{tx ? `Операция ${tx.transaction_id}` : "Счёт"}</p>
          <h2 className="text-5xl">{tx ? money(tx.amount) : subject.id}</h2>
        </div>
        <button type="button" aria-label="Закрыть" onClick={() => open(null)} className="grid size-10 place-content-center rounded-md text-3xl leading-none hover:bg-paper-dim">×</button>
      </div>

      {!item ? (
        <p className="mt-6">По этой записи сервер не прислал данных.</p>
      ) : (
        <div key={id}>
          <RiskScale score={item.risk_score} level={item.level} />

          <h3 className="mb-2.5 mt-6 text-xl">Почему такая оценка</h3>
          {needsEthicsWarning(item) && (
            <div className="mb-3"><EthicsWarning>Высокий риск объяснён только городом, каналом или возрастом счёта. Не делайте вывод без признаков в самих операциях.</EthicsWarning></div>
          )}
          {lacksReasons(item) && <div className="mb-3"><EthicsWarning>Сервер поставил высокий риск без единой причины.</EthicsWarning></div>}
          <ReasonList reasons={item.reasons} />

          <div className="mt-5 grid grid-cols-[1.3fr_1fr] gap-3 max-sm:grid-cols-1">
            <button type="button" aria-pressed={marked} className={`btn ${marked ? "btn-done" : "btn-main"}`} onClick={() => toggleMark(id)}>
              {marked ? "Отмечено, снять" : "Отметить для проверки"}
            </button>
            <button type="button" className="btn" onClick={() => showOnGraph(owner)}>Связи на графе</button>
          </div>

          <section className="mt-6 rounded-xl border border-rule bg-room-deep/50 p-4">
            <h3 className="mb-2 text-lg">Статус разбора</h3>
            <Segmented
              fill
              label="Статус разбора"
              value={review.status}
              onChange={(status) => setReview(id, { status })}
              options={REVIEW_STATUSES.map((s) => ({ value: s, label: REVIEW_STATUS_LABEL[s] }))}
            />
            <label className="mt-3 grid gap-1 text-[15px] font-semibold">
              Заметка аналитика
              <textarea
                rows={2}
                className="field w-full resize-y py-2 font-sans font-normal"
                placeholder="Короткий комментарий по результатам проверки..."
                value={review.note}
                onChange={(e) => setReview(id, { note: e.target.value })}
              />
            </label>
          </section>

          {ownerCommunity && (
            <div className="mt-5 flex items-center justify-between gap-3 rounded-xl border border-rule bg-room-deep/50 px-3.5 py-2.5">
              <div>
                <p className="text-sm text-ink-soft">Сообщество на графе</p>
                <p className="font-semibold">{ownerCommunity.community_id}: {ownerCommunity.label} ({ownerCommunity.size})</p>
              </div>
              <button type="button" className="textlink text-sm" onClick={() => selectCommunity(ownerCommunity.community_id)}>
                Показать
              </button>
            </div>
          )}

          {chain && (
            <>
              <div className="mb-2.5 mt-7 flex items-baseline justify-between">
                <h3 className="text-xl">{CHAIN_NAME[chain.kind]}</h3>
                <button type="button" className="textlink" onClick={() => replay(chain.key)}>Показать цепочку</button>
              </div>
              <div className="rounded-xl bg-room-deep p-4">
                <ChainDiagram chain={chain} onTx={openTx} onAccount={openAccount} />
              </div>
            </>
          )}

          {tx && (
            <>
              <h3 className="mb-2.5 mt-7 text-xl">Операция</h3>
              <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 [&>dd]:text-right [&>dd]:font-semibold [&>dt]:text-ink-soft">
                <dt>Отправитель</dt><dd><button type="button" className="textlink" onClick={() => openAccount(tx.sender_account)}>{tx.sender_account}</button></dd>
                <dt>Получатель</dt><dd><button type="button" className="textlink" onClick={() => openAccount(tx.receiver_account)}>{tx.receiver_account}</button></dd>
                <dt>Дата и время</dt><dd>{dateTime(tx.timestamp)}</dd>
                {tx.channel && <><dt>Канал</dt><dd>{channelName(tx.channel)}</dd></>}
                {tx.city && <><dt>Город</dt><dd>{tx.city}</dd></>}
                {tx.sender_account_age_days !== null && <><dt>Возраст счёта отправителя</dt><dd>{count(tx.sender_account_age_days)} дн.</dd></>}
              </dl>
            </>
          )}

          {account && (
            <AssistantSection
              account={account.id}
              review={review}
              onOpenAccount={openAccount}
              onOpenTx={openTx}
            />
          )}

          <h3 className="mb-1 mt-7 text-xl">{tx ? `Другие операции ${owner}` : "История операций"}: {count(history.length)}</h3>
          <History rows={history} owner={owner} onTx={openTx} />
        </div>
      )}
    </motion.aside>
  );
}

function AssistantSection({
  account,
  review,
  onOpenAccount,
  onOpenTx,
}: {
  account: string;
  review: ReviewEntry;
  onOpenAccount: (id: string) => void;
  onOpenTx: (id: string) => void;
}) {
  const { c } = useRoom();
  const [result, setResult] = useState<AccountExplanation | null>(null);
  const [text, setText] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [copy, setCopy] = useState<"" | "done" | "failed">("");

  const handleExplain = async () => {
    setLoading(true);
    setCopy("");
    try {
      const remote = await explainAccount(account, c.data.job_id, review);
      const resolved = remote ?? localAssistantDraft(c, account, review);
      setResult(resolved);
      setText(resolved.summary);
    } finally {
      setLoading(false);
    }
  };

  const assistantText = result ? text : null;

  return (
    <>
      <h3 className="mb-2.5 mt-7 flex flex-wrap items-center gap-2 text-xl">
        ИИ-ассистент
        <span className="rounded border-2 border-dashed border-ink-soft px-2 py-0.5 font-sans text-xs font-semibold">
          Черновик · Подсказка
        </span>
      </h3>

      {!result ? (
        <button type="button" className="btn btn-main" disabled={loading} onClick={handleExplain}>
          {loading ? "Готовлю черновик..." : "Объясни этот счёт"}
        </button>
      ) : (
        <div className="grid justify-items-start gap-2.5">
          <p className="text-sm text-ink-soft">
            {result.source === "llm" ? "Источник: LLM-черновик (по обезличенным признакам)." : "Источник: локальный детерминированный черновик."}
            {" "}
            {result.disclaimer}
          </p>
          <textarea
            aria-label="Черновик объяснения счёта"
            rows={12}
            className="field w-full resize-y py-2.5"
            value={text}
            onChange={(e) => { setText(e.target.value); setCopy(""); }}
          />
          {result.neighbors.length > 0 && (
            <div className="w-full">
              <p className="mb-1 text-sm font-semibold text-ink-soft">Связанные счета:</p>
              <div className="flex flex-wrap gap-1.5">
                {result.neighbors.map((n) => (
                  <button key={n} type="button" className="rounded border border-rule bg-room-deep px-2 py-0.5 text-sm hover:border-sky" onClick={() => onOpenAccount(n)}>
                    {n}
                  </button>
                ))}
              </div>
            </div>
          )}
          {result.transaction_ids.length > 0 && (
            <div className="w-full">
              <p className="mb-1 text-sm font-semibold text-ink-soft">Ключевые операции:</p>
              <div className="flex flex-wrap gap-1.5">
                {result.transaction_ids.map((tid) => (
                  <button key={tid} type="button" className="rounded border border-rule bg-room-deep px-2 py-0.5 text-sm hover:border-sky" onClick={() => onOpenTx(tid)}>
                    {tid}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn" disabled={loading} onClick={handleExplain}>
              {loading ? "Обновляю..." : "Обновить черновик"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => navigator.clipboard.writeText(text).then(() => setCopy("done"), () => setCopy("failed"))}
            >
              {copy === "done" ? "Скопировано" : "Скопировать"}
            </button>
          </div>
          {copy === "failed" && <p role="alert">Браузер не разрешил копирование. Выделите текст и нажмите Ctrl+C.</p>}
        </div>
      )}

      <h3 className="mb-2 mt-7 text-xl">Отчёт по счёту</h3>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="btn"
          onClick={() => downloadText(`report-${account}.md`, accountReportMarkdown(c, account, review, assistantText), "text/markdown;charset=utf-8")}
        >
          Markdown (.md)
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => downloadText(`report-${account}.json`, accountReportJson(c, account, review, assistantText), "application/json;charset=utf-8")}
        >
          JSON (.json)
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => printAccountReport(c, account, review, assistantText)}
        >
          Печать / PDF
        </button>
      </div>
    </>
  );
}

const STEP = 20;

function History({ rows, owner, onTx }: { rows: Transaction[]; owner: string; onTx: (id: string) => void }) {
  const [shown, setShown] = useState(STEP);
  if (!rows.length) return <p className="text-ink-soft">Других операций в файле нет.</p>;
  return (
    <>
      <ul>
        {rows.slice(0, shown).map((t) => {
          const out = t.sender_account === owner;
          return (
            <li key={t.transaction_id} className="border-b border-rule last:border-0">
              <button type="button" onClick={() => onTx(t.transaction_id)} className="grid w-full grid-cols-[58px_1fr_auto] items-baseline gap-2 px-1 py-2 text-left hover:bg-paper-dim">
                <RiskBadge score={t.risk_score} level={t.level} label={false} />
                <span>{out ? `на ${t.receiver_account}` : `от ${t.sender_account}`}<small className="block text-[15px] text-ink-soft">{dateTime(t.timestamp)}</small></span>
                <b className="whitespace-nowrap">{out ? "−" : "+"}{money(t.amount)}</b>
              </button>
            </li>
          );
        })}
      </ul>
      {rows.length > shown && <button type="button" className="textlink mt-2" onClick={() => setShown(shown + STEP)}>Показать ещё {Math.min(STEP, rows.length - shown)}</button>}
    </>
  );
}
