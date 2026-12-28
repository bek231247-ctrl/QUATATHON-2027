import { useMemo, type ReactNode } from "react";
import { RiskBadge } from "../components/ui";
import { download, reportCsv, reportRows, resultsCsv } from "../lib/export";
import { counted, money, plural } from "../lib/format";
import { useRoom } from "../state/CaseContext";

export function ExportScreen() {
  const { c, marks, open } = useRoom();
  const all = c.data.transactions;
  const report = useMemo(() => reportRows(c, marks), [c, marks]);
  const marked = report.filter((t) => marks.has(`tx:${t.transaction_id}`)).length;
  const accounts = [...marks].filter((m) => m.startsWith("account:"));

  return (
    <div className="mx-auto max-w-[1300px] px-6 pb-14 pt-8">
      <h1 className="text-[clamp(3rem,5vw,4.6rem)]">Заберите результаты</h1>
      <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-7 lg:grid-cols-[2fr_3fr]">
        <Sheet
          title="results.csv" text={`Оценки всех операций файла: ${counted(all.length, "строка", "строки", "строк")}. Они совпадают с оценками на экране.`}
          button={`Скачать results.csv`} onClick={() => download("results.csv", resultsCsv(all))}
        >
          <pre className="rounded-xl bg-room-deep p-5 font-sans leading-7">transaction_id,risk_score{"\n"}{all.slice(0, 9).map((t) => `${t.transaction_id},${t.risk_score}`).join("\n")}</pre>
          {all.length > 9 && <p className="mt-3 text-ink-soft">И ещё {counted(all.length - 9, "строка", "строки", "строк")}</p>}
        </Sheet>
        <Sheet
          title="Отчёт для проверки"
          text={`${counted(report.length, "операция", "операции", "операций")}: все подозрительные и отмеченные вами, с причинами. Отмечено: ${marked}. Открывается в Excel.`}
          button="Скачать отчёт" disabled={!report.length} onClick={() => download("trace-report.csv", reportCsv(report, marks), true)}
        >
          {report.length ? (
            <ul>
              {report.slice(0, 7).map((t) => (
                <li key={t.transaction_id} className="border-b border-rule last:border-0">
                  <button type="button" onClick={() => open({ kind: "tx", id: t.transaction_id })} className="grid w-full grid-cols-[120px_1fr_auto] items-baseline gap-3 py-2 max-sm:grid-cols-[1fr_auto] max-sm:gap-y-0.5 text-left hover:bg-paper-dim">
                    <RiskBadge score={t.risk_score} level={t.level} />
                    <span className="max-sm:order-last max-sm:col-span-2">{t.sender_account} → {t.receiver_account}{marks.has(`tx:${t.transaction_id}`) && <b className="ml-2 rounded bg-money px-1.5 text-[13px] text-room-deep">Отмечена</b>}</span>
                    <b className="whitespace-nowrap">{money(t.amount)}</b>
                  </button>
                </li>
              ))}
            </ul>
          ) : <p>Подозрительных и отмеченных операций пока нет. Отметьте нужные в разделе «Операции».</p>}
          {report.length > 7 && <p className="mt-2 text-ink-soft">И ещё {counted(report.length - 7, "операция", "операции", "операций")}</p>}
          {accounts.length > 0 && (
            <p className="mt-3">{plural(accounts.length, "Отмечен счёт", "Отмечены счета", "Отмечены счета")}: {accounts.map((a) => a.slice(8)).join(", ")}. В отчёт попадают операции, а не счета.</p>
          )}
        </Sheet>
      </div>
      <p className="mt-7 max-w-[80ch] text-room-soft">Высокий риск означает «проверить в первую очередь», а не «нарушитель». Решение принимает аналитик.</p>
    </div>
  );
}

function Sheet({ title, text, button, disabled, onClick, children }: {
  title: string; text: string; button: string; disabled?: boolean; onClick: () => void; children: ReactNode;
}) {
  return (
    <section className="paper panel min-w-0 p-8 max-sm:p-5">
      <h2 className="text-4xl">{title}</h2>
      <p className="mt-2 text-ink-soft">{text}</p>
      <button type="button" className="btn btn-main my-5" disabled={disabled} onClick={onClick}>{button}</button>
      {children}
    </section>
  );
}
