import Papa from "papaparse";
import type { CsvRow } from "../api/types";
import { CHANNEL, parseTime } from "./format";

export const COLUMNS = [
  "transaction_id", "timestamp", "sender_account", "receiver_account",
  "amount", "channel", "city", "sender_account_age_days",
] as const;

export interface CheckedFile {
  file: File;
  rows: CsvRow[];
  accounts: number;
  total: number;
  notes: string[];
}
export type CheckResult =
  | { ok: true; checked: CheckedFile }
  | { ok: false; title: string; errors: string[]; more: number };

const SHOWN = 12;
const fail = (title: string, errors: string[] = []): CheckResult => ({
  ok: false, title, errors: errors.slice(0, SHOWN), more: Math.max(0, errors.length - SHOWN),
});

export async function checkFile(file: File): Promise<CheckResult> {
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    return fail("Файл сохранён не в UTF-8", ["В Excel выберите «Сохранить как» и формат «CSV UTF-8 (разделитель — запятая)»."]);
  }
  return checkText(text, file);
}

export function checkText(text: string, file: File): CheckResult {
  if (!text.trim()) return fail("Файл пустой", ["Выберите CSV с операциями."]);
  const { data } = Papa.parse<string[]>(text.replace(/^\ufeff/, ""), { delimiter: "," });
  const header = data[0].map((h) => h.trim());
  const missing = COLUMNS.filter((c) => !header.includes(c));
  if (missing.length) {
    if (header.length === 1 && header[0].includes(";")) {
      return fail("Колонки разделены точкой с запятой", ["Сохраните файл с запятой в качестве разделителя."]);
    }
    return fail("Не хватает обязательных колонок", [
      `Добавьте: ${missing.join(", ")}`,
      `В файле есть: ${header.filter(Boolean).join(", ") || "нет названий колонок"}`,
    ]);
  }

  const index = Object.fromEntries(COLUMNS.map((c) => [c, header.indexOf(c)])) as Record<(typeof COLUMNS)[number], number>;
  const rows: CsvRow[] = [];
  const errors: string[] = [];
  const seen = new Map<string, number>();
  const accounts = new Set<string>();
  const unknown = new Set<string>();
  let total = 0;

  data.slice(1).forEach((cells, i) => {
    if (cells.every((c) => !c.trim())) return;
    const line = i + 2;
    const get = (c: (typeof COLUMNS)[number]) => (cells[index[c]] ?? "").trim();
    const issues: string[] = [];
    const empty = COLUMNS.filter((c) => !get(c));
    if (empty.length) issues.push(`не заполнено: ${empty.join(", ")}`);
    const id = get("transaction_id");
    if (id && seen.has(id)) issues.push(`номер ${id} уже есть в строке ${seen.get(id)}`);
    else seen.set(id, line);
    const amount = Number(get("amount"));
    if (get("amount") && (!Number.isFinite(amount) || amount < 0)) issues.push(`amount должно быть числом не меньше нуля, а не «${get("amount")}»`);
    const time = get("timestamp");
    if (time && (!/^\d{4}-\d{2}-\d{2}/.test(time) || Number.isNaN(parseTime(time)))) issues.push(`timestamp не похож на дату: «${time}», нужен вид 2026-11-14 03:12:45`);
    const age = get("sender_account_age_days");
    if (age && !/^\d+$/.test(age)) issues.push(`sender_account_age_days должно быть целым числом дней, а не «${age}»`);
    if (issues.length) {
      errors.push(`Строка ${line}: ${issues.join("; ")}`);
      return;
    }
    if (!(get("channel") in CHANNEL)) unknown.add(get("channel"));
    accounts.add(get("sender_account")).add(get("receiver_account"));
    total += amount;
    rows.push({
      transaction_id: id, timestamp: time, sender_account: get("sender_account"), receiver_account: get("receiver_account"),
      amount, channel: get("channel"), city: get("city"), sender_account_age_days: Number(age),
    });
  });

  if (errors.length) return fail(`Ошибки в строках: ${errors.length}`, errors);
  if (!rows.length) return fail("В файле есть заголовок, но нет операций", ["Добавьте строки с операциями под названиями колонок."]);
  const notes = unknown.size ? [`Незнакомые каналы: ${[...unknown].join(", ")}. Они покажутся как есть.`] : [];
  return { ok: true, checked: { file, rows, accounts: accounts.size, total, notes } };
}
