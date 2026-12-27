import type { Transaction } from "../api/types";
import { CHAIN_NAME, type Case } from "./case";
import { channelName, count, counted, dateTime, money } from "./format";
import { ALERT, LEVEL } from "./risk";

const quote = (s: string) => (/[",;\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s);

/** Report cells come from an uploaded file, so formulas are defused before Excel sees them. */
export const cell = (v: string | number) => quote(typeof v === "string" && /^[=+\-@\t\r]/.test(v) ? `'${v}` : String(v));

/** Exactly two columns, every row, in file order, with the scores the server sent. */
export const resultsCsv = (rows: Transaction[]) =>
  `transaction_id,risk_score\n${rows.map((t) => `${quote(t.transaction_id)},${t.risk_score}\n`).join("")}`;

export const reportRows = (c: Case, marks: Set<string>) =>
  c.data.transactions
    .filter((t) => t.risk_score >= ALERT || marks.has(`tx:${t.transaction_id}`))
    .sort((a, b) => b.risk_score - a.risk_score);

export function reportCsv(rows: Transaction[], marks: Set<string>): string {
  const head = ["Операция", "Дата и время", "Отправитель", "Получатель", "Сумма, ₸", "Канал", "Город", "Риск", "Уровень", "Причины", "Отмечена для проверки"];
  const lines = rows.map((t) => [
    t.transaction_id, dateTime(t.timestamp), t.sender_account, t.receiver_account, t.amount, channelName(t.channel), t.city,
    t.risk_score, LEVEL[t.level].name, t.reasons.map((r) => r.text).join(" | "), marks.has(`tx:${t.transaction_id}`) ? "да" : "нет",
  ]);
  return [head, ...lines].map((l) => l.map(cell).join(";")).join("\r\n");
}

export function download(name: string, text: string, forExcel = false): void {
  // Excel needs a byte order mark to read Cyrillic. results.csv must not have one.
  const url = URL.createObjectURL(new Blob([forExcel ? `\ufeff${text}` : text], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Draft note made only of facts already on screen. */
export function accountNote(c: Case, id: string): string {
  const account = c.account.get(id)!;
  const history = c.history.get(id) ?? [];
  const received = history.filter((t) => t.receiver_account === id);
  const sent = history.filter((t) => t.sender_account === id);
  const sum = (list: Transaction[]) => money(list.reduce((s, t) => s + t.amount, 0));
  const chains = c.chains.filter((x) => x.stops.includes(id));
  return [
    `Черновик справки по счёту ${id}`,
    "",
    `Риск ${account.risk_score} из 100, уровень: ${LEVEL[account.level].name.toLowerCase()}.`,
    `Получено ${sum(received)} (операций: ${received.length}), отправлено ${sum(sent)} (операций: ${sent.length}).`,
    `Подозрительных операций: ${count(history.filter((t) => t.risk_score >= ALERT).length)}.`,
    ...(account.reasons.length ? ["", "Причины оценки:", ...account.reasons.map((r) => `- ${r.text}`)] : []),
    ...(chains.length
      ? ["", "Маршруты денег:", ...chains.map((x) => `- ${CHAIN_NAME[x.kind]}, ${counted(x.stops.length, "счёт", "счёта", "счетов")}, ${money(x.legs[0].amount)} в первом переводе, начало ${dateTime(x.legs[0].timestamp)}`)]
      : []),
    "",
    "Справка собрана автоматически из рассчитанных признаков. Риск не доказывает нарушение, решение принимает аналитик.",
  ].join("\n");
}
