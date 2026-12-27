import type { AccountExplanation, Transaction } from "../api/types";
import { CHAIN_NAME, type Case } from "./case";
import { channelName, count, counted, dateTime, money } from "./format";
import { ALERT, LEVEL } from "./risk";

export type ExportReview = { status: "new" | "in_review" | "false_positive"; note: string };

const STATUS_NAME: Record<ExportReview["status"], string> = {
  new: "Новое",
  in_review: "На проверке",
  false_positive: "Ложная тревога",
};

const ETHICS_DISCLAIMER =
  "Черновик подсказки для аналитика. Оценка риска не доказывает нарушение — решение всегда принимает человек.";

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

export function downloadText(name: string, text: string, mime = "text/plain;charset=utf-8"): void {
  const url = URL.createObjectURL(new Blob([text], { type: mime }));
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

function accountContext(c: Case, id: string) {
  const account = c.account.get(id)!;
  const history = [...(c.history.get(id) ?? [])].sort((a, b) => b.risk_score - a.risk_score);
  const received = history.filter((t) => t.receiver_account === id);
  const sent = history.filter((t) => t.sender_account === id);
  const neighborStats = new Map<string, { risk: number; vol: number }>();
  for (const t of history) {
    const other = t.sender_account === id ? t.receiver_account : t.sender_account;
    if (other === id) continue;
    const prev = neighborStats.get(other) ?? { risk: 0, vol: 0 };
    neighborStats.set(other, { risk: Math.max(prev.risk, t.risk_score), vol: prev.vol + t.amount });
  }
  const neighbors = [...neighborStats.entries()]
    .sort((a, b) => b[1].risk - a[1].risk || b[1].vol - a[1].vol || a[0].localeCompare(b[0]))
    .map(([acc]) => acc);
  const community = c.communityByAccount.get(id) ?? null;
  const chains = c.chains.filter((x) => x.stops.includes(id));
  return { account, history, received, sent, neighbors, community, chains };
}

/** Local deterministic explanation matching backend/assistant.py shape (always a draft). */
export function localAssistantDraft(c: Case, id: string, review?: ExportReview): AccountExplanation {
  const { account, history, received, sent, neighbors, community, chains } = accountContext(c, id);
  const topNeighbors = neighbors.slice(0, 8);
  const topTxIds = history.slice(0, 8).map((t) => t.transaction_id);
  const sum = (list: Transaction[]) => money(list.reduce((s, t) => s + t.amount, 0));

  const lines = [
    `Черновик справки по счёту ${id} (подсказка аналитику)`,
    "",
    `Оценка риска: ${account.risk_score}/100 (уровень: ${LEVEL[account.level].name.toLowerCase()}).`,
    `Поток операций: входящих ${received.length} (${sum(received)}), исходящих ${sent.length} (${sum(sent)}).`,
    ...(account.reasons.length ? ["", "Ключевые причины оценки:", ...account.reasons.slice(0, 3).map((r) => `- ${r.text}`)] : []),
    ...(community ? ["", `Сообщество на графе: ${community.community_id} «${community.label}» (счетов: ${community.size}, макс. риск: ${community.max_risk_score}).`] : []),
    ...(chains.length
      ? ["", "Связанные маршруты:", ...chains.slice(0, 3).map((x) => `- ${CHAIN_NAME[x.kind]}: ${x.stops.join(" → ")}`)]
      : []),
    ...(topNeighbors.length ? ["", `Ближайшие контрагенты: ${topNeighbors.join(", ")}.`] : []),
    ...(topTxIds.length ? [`Приоритетные ID операций: ${topTxIds.join(", ")}.`] : []),
    ...(review ? ["", `Статус разбора: ${STATUS_NAME[review.status]}.`, ...(review.note.trim() ? [`Заметка аналитика: ${review.note.trim()}`] : [])] : []),
    "",
    "Рекомендуемые шаги проверки:",
    "- Сверить назначение ключевых переводов и связь с контрагентами.",
    "- Проверить соседей на графе в радиусе 1–2 шагов.",
    "- При необходимости отметить операции для дополнительной проверки.",
    "",
    ETHICS_DISCLAIMER,
  ];

  return {
    account_id: id,
    is_draft: true,
    source: "deterministic_fallback",
    disclaimer: ETHICS_DISCLAIMER,
    summary: lines.join("\n"),
    risk_score: account.risk_score,
    risk_level: account.level,
    reasons: account.reasons.slice(0, 3),
    neighbors: topNeighbors,
    transaction_ids: topTxIds,
    community_id: community?.community_id ?? null,
  };
}

export function accountReportMarkdown(
  c: Case,
  id: string,
  review?: ExportReview,
  assistantText?: string | null,
): string {
  const { account, history, received, sent, neighbors, community, chains } = accountContext(c, id);
  const sum = (list: Transaction[]) => money(list.reduce((s, t) => s + t.amount, 0));
  const lines = [
    `# Отчёт по счёту ${id} (черновик)`,
    "",
    `> ${ETHICS_DISCLAIMER}`,
    "",
    `- **Риск-скор:** ${account.risk_score} / 100 (${LEVEL[account.level].name})`,
    `- **Статус разбора:** ${review ? STATUS_NAME[review.status] : "Новое"}`,
    ...(review?.note.trim() ? [`- **Заметка аналитика:** ${review.note.trim()}`] : []),
    `- **Входящие:** ${received.length} (${sum(received)})`,
    `- **Исходящие:** ${sent.length} (${sum(sent)})`,
    ...(community ? [`- **Сообщество:** ${community.community_id} «${community.label}» (${community.size} счетов, макс. риск ${community.max_risk_score})`] : []),
    "",
    "## Причины оценки",
    ...(account.reasons.length ? account.reasons.map((r) => `- ${r.text}`) : ["- Явных признаков риска не выявлено"]),
    ...(chains.length
      ? ["", "## Связанные цепочки", ...chains.map((x) => `- **${CHAIN_NAME[x.kind]}:** ${x.stops.join(" → ")} (${money(x.total_amount)})`)]
      : []),
    ...(neighbors.length ? ["", "## Ближайшие контрагенты", neighbors.slice(0, 12).join(", ")] : []),
    ...(assistantText ? ["", "## Черновик ассистента", assistantText] : []),
    "",
    "## Операции по счёту",
    "| ID | Дата и время | Направление | Контрагент | Сумма | Риск | Причины |",
    "| :--- | :--- | :--- | :--- | ---: | ---: | :--- |",
    ...history.slice(0, 50).map((t) => {
      const out = t.sender_account === id;
      const other = out ? t.receiver_account : t.sender_account;
      const why = t.reasons.map((r) => r.text).join("; ").replaceAll("|", "/");
      return `| ${t.transaction_id} | ${dateTime(t.timestamp)} | ${out ? "Исходящая" : "Входящая"} | ${other} | ${money(t.amount)} | ${t.risk_score} | ${why} |`;
    }),
    "",
  ];
  return lines.join("\n");
}

export function accountReportJson(
  c: Case,
  id: string,
  review?: ExportReview,
  assistantText?: string | null,
): string {
  const { account, history, received, sent, neighbors, community, chains } = accountContext(c, id);
  const payload = {
    is_draft: true,
    disclaimer: ETHICS_DISCLAIMER,
    generated_at: new Date().toISOString(),
    account: {
      id: account.id,
      risk_score: account.risk_score,
      level: account.level,
      reasons: account.reasons,
      community_id: community?.community_id ?? null,
    },
    review: review ?? { status: "new", note: "" },
    totals: {
      in_count: received.length,
      in_amount: received.reduce((s, t) => s + t.amount, 0),
      out_count: sent.length,
      out_amount: sent.reduce((s, t) => s + t.amount, 0),
    },
    neighbors: neighbors.slice(0, 20),
    community,
    chains: chains.map((x) => ({
      kind: x.kind,
      stops: x.stops,
      transaction_ids: x.transaction_ids,
      total_amount: x.total_amount,
    })),
    assistant_draft: assistantText ?? null,
    transactions: history.map((t) => ({
      transaction_id: t.transaction_id,
      timestamp: t.timestamp,
      sender_account: t.sender_account,
      receiver_account: t.receiver_account,
      amount: t.amount,
      channel: t.channel,
      city: t.city,
      risk_score: t.risk_score,
      level: t.level,
      reasons: t.reasons,
    })),
  };
  return JSON.stringify(payload, null, 2);
}

const escapeHtml = (s: string) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");

/** Open a clean printable HTML view of the account report for saving as PDF via browser print. */
export function printAccountReport(
  c: Case,
  id: string,
  review?: ExportReview,
  assistantText?: string | null,
): void {
  const { account, history, received, sent, neighbors, community, chains } = accountContext(c, id);
  const sum = (list: Transaction[]) => money(list.reduce((s, t) => s + t.amount, 0));
  const html = `<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>TRACE Lite — Отчёт ${escapeHtml(id)}</title>
<style>
  body { font-family: "Segoe UI", Arial, sans-serif; color: #111; max-width: 900px; margin: 24px auto; padding: 0 20px; line-height: 1.45; }
  h1, h2 { margin: 18px 0 8px; }
  .banner { border: 1px dashed #666; padding: 10px 14px; background: #f6f8fc; font-size: 13px; margin-bottom: 16px; }
  .meta { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 18px; margin: 12px 0; }
  .draft { white-space: pre-wrap; border: 1px solid #d0d7e2; padding: 12px; background: #fafbfd; font-size: 13px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
  th, td { border: 1px solid #cfd6e3; padding: 6px 8px; text-align: left; vertical-align: top; }
  th { background: #eef2f8; }
  @media print { body { margin: 0; } .no-print { display: none; } }
</style></head><body>
<div class="no-print" style="margin-bottom:12px;"><button onclick="window.print()">Печать / Сохранить как PDF</button></div>
<h1>TRACE Lite — Отчёт по счёту ${escapeHtml(id)}</h1>
<div class="banner"><strong>ЧЕРНОВИК.</strong> ${escapeHtml(ETHICS_DISCLAIMER)}</div>
<div class="meta">
  <div><strong>Риск-скор:</strong> ${account.risk_score} / 100 (${escapeHtml(LEVEL[account.level].name)})</div>
  <div><strong>Статус разбора:</strong> ${escapeHtml(review ? STATUS_NAME[review.status] : "Новое")}</div>
  <div><strong>Входящие:</strong> ${received.length} (${escapeHtml(sum(received))})</div>
  <div><strong>Исходящие:</strong> ${sent.length} (${escapeHtml(sum(sent))})</div>
  ${community ? `<div><strong>Сообщество:</strong> ${escapeHtml(`${community.community_id} «${community.label}» (${community.size} счетов)`)}</div>` : ""}
  ${review?.note.trim() ? `<div><strong>Заметка аналитика:</strong> ${escapeHtml(review.note.trim())}</div>` : ""}
</div>
<h2>Причины оценки</h2>
<ul>${account.reasons.map((r) => `<li>${escapeHtml(r.text)}</li>`).join("")}</ul>
${chains.length ? `<h2>Связанные цепочки</h2><ul>${chains.map((x) => `<li><strong>${escapeHtml(CHAIN_NAME[x.kind])}:</strong> ${escapeHtml(x.stops.join(" → "))} (${escapeHtml(money(x.total_amount))})</li>`).join("")}</ul>` : ""}
${neighbors.length ? `<h2>Ближайшие контрагенты</h2><p>${escapeHtml(neighbors.slice(0, 12).join(", "))}</p>` : ""}
${assistantText ? `<h2>Черновик ИИ-ассистента</h2><div class="draft">${escapeHtml(assistantText)}</div>` : ""}
<h2>Операции по счёту (${history.length})</h2>
<table><thead><tr><th>ID</th><th>Время</th><th>Направление</th><th>Контрагент</th><th>Сумма</th><th>Риск</th><th>Причины</th></tr></thead><tbody>
${history.slice(0, 60).map((t) => {
    const out = t.sender_account === id;
    return `<tr><td>${escapeHtml(t.transaction_id)}</td><td>${escapeHtml(dateTime(t.timestamp))}</td><td>${out ? "Исх." : "Вх."}</td><td>${escapeHtml(out ? t.receiver_account : t.sender_account)}</td><td>${escapeHtml(money(t.amount))}</td><td>${t.risk_score}</td><td>${escapeHtml(t.reasons.map((r) => r.text).join("; "))}</td></tr>`;
  }).join("")}
</tbody></table></body></html>`;

  const win = window.open("", "_blank", "noopener,noreferrer");
  if (!win) return;
  win.document.open();
  win.document.write(html);
  win.document.close();
  setTimeout(() => win.print(), 250);
}
