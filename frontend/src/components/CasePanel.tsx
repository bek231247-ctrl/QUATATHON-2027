import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import type { Transaction } from "../api/types";
import { CHAIN_NAME } from "../lib/case";
import { accountNote } from "../lib/export";
import { channelName, count, dateTime, money } from "../lib/format";
import { lacksReasons, needsEthicsWarning } from "../lib/risk";
import { useRoom, type Subject } from "../state/CaseContext";
import { ChainDiagram } from "./ChainDiagram";
import { EthicsWarning, Gauge, ReasonList, RiskBadge } from "./ui";

export function CasePanel({ subject }: { subject: Subject }) {
  const { c, open, marks, toggleMark, showOnGraph, replay } = useRoom();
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
  const openAccount = (a: string) => open({ kind: "account", id: a });
  const openTx = (t: string) => open({ kind: "tx", id: t });
  const chain = c.chains.find((x) => (tx ? x.transaction_ids.includes(tx.transaction_id) : x.stops.includes(subject.id)));
  const owner = tx ? tx.sender_account : subject.id;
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
          <div className="mt-4 flex justify-center"><Gauge score={item.risk_score} level={item.level} /></div>
          <div className="mt-5 grid grid-cols-2 gap-3">
            <button type="button" aria-pressed={marked} className={`btn ${marked ? "btn-done" : "btn-main"}`} onClick={() => toggleMark(id)}>
              {marked ? "Отмечено, снять" : "Отметить для проверки"}
            </button>
            <button type="button" className="btn" onClick={() => showOnGraph(owner)}>Связи на графе</button>
          </div>

          <h3 className="mb-2.5 mt-7 text-xl">Почему такая оценка</h3>
          {needsEthicsWarning(item) && (
            <div className="mb-3"><EthicsWarning>Высокий риск объяснён только городом, каналом или возрастом счёта. Не делайте вывод без признаков в самих операциях.</EthicsWarning></div>
          )}
          {lacksReasons(item) && <div className="mb-3"><EthicsWarning>Сервер поставил высокий риск без единой причины.</EthicsWarning></div>}
          <ReasonList reasons={item.reasons} />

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
          {account && <Note account={account.id} />}

          <h3 className="mb-1 mt-7 text-xl">{tx ? `Другие операции ${owner}` : "История операций"}: {count(history.length)}</h3>
          <History rows={history} owner={owner} onTx={openTx} />
        </div>
      )}
    </motion.aside>
  );
}

function Note({ account }: { account: string }) {
  const { c } = useRoom();
  const [text, setText] = useState<string | null>(null);
  const [copy, setCopy] = useState<"" | "done" | "failed">("");
  return (
    <>
      <h3 className="mb-2.5 mt-7 flex items-center gap-2.5 text-xl">
        Справка <span className="rounded border-2 border-dashed border-ink-soft px-2 py-0.5 font-sans text-sm font-semibold">Черновик</span>
      </h3>
      {text === null ? (
        <button type="button" className="btn" onClick={() => setText(accountNote(c, account))}>Собрать черновик</button>
      ) : (
        <div className="grid justify-items-start gap-2.5">
          <textarea aria-label="Черновик справки" rows={13} className="field w-full resize-y py-2.5" value={text} onChange={(e) => { setText(e.target.value); setCopy(""); }} />
          <button type="button" className="btn" onClick={() => navigator.clipboard.writeText(text).then(() => setCopy("done"), () => setCopy("failed"))}>
            {copy === "done" ? "Скопировано" : "Скопировать"}
          </button>
          {copy === "failed" && <p role="alert">Браузер не разрешил копирование. Выделите текст и нажмите Ctrl+C.</p>}
        </div>
      )}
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
