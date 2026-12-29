import type { Transaction } from "../api/types";

/** What an operation was flagged for. Read from the server's reason codes, never calculated here. */
export type SchemeId = "split" | "ring" | "relay" | "collect" | "night" | "pieces" | "other";

export const SCHEMES: { id: SchemeId; name: string; about: string; codes: string[]; custom?: boolean }[] = [
  { id: "split", name: "Разделили и собрали", about: "Сумма прошла через несколько счетов и собралась на одном", codes: ["SPLIT_AND_MERGE"], custom: true },
  { id: "ring", name: "Кольцо", about: "Деньги вернулись отправителю", codes: ["CYCLE_RETURN"], custom: true },
  { id: "relay", name: "Цепочка посредников", about: "Каждый быстро переслал деньги дальше", codes: ["RELAY_CHAIN"] },
  { id: "collect", name: "Сбор и вывод", about: "Много отправителей, затем один вывод", codes: ["COLLECT_AND_FORWARD", "COLLECT_SOURCE"] },
  { id: "night", name: "Ночная серия", about: "За минуты деньги ушли на разные счета", codes: ["NIGHT_SERIES"] },
  { id: "pieces", name: "Дробление суммы", about: "Несколько переводов чуть ниже круглого порога", codes: ["SPLIT_PAYMENT"] },
  { id: "other", name: "Другие признаки", about: "Необычная сумма, время или получатель", codes: [] },
];

/** Every operation belongs to exactly one scheme, so the counts add up to the total. */
export function schemeOf(t: Transaction): SchemeId {
  const codes = new Set(t.reasons.map((r) => r.code));
  return SCHEMES.find((s) => s.codes.some((code) => codes.has(code)))?.id ?? "other";
}

export function schemeTotals(suspicious: Transaction[]) {
  return SCHEMES.map((s) => {
    const rows = suspicious.filter((t) => schemeOf(t) === s.id);
    return { ...s, count: rows.length };
  }).filter((s) => s.count > 0).sort((a, b) => b.count - a.count);
}
