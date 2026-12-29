import type { RiskLevel, Transaction } from "../api/types";
import { parseTime } from "./format";
import { schemeOf, type SchemeId } from "./schemes";

export interface Filters {
  search: string;
  level: RiskLevel | "all";
  scheme: SchemeId | "";
  channel: string;
  city: string;
  min: string;
  max: string;
  from: string;
  to: string;
  hourFrom: number;
  hourTo: number;
  custom: boolean;
  marked: boolean;
}
export const NO_FILTERS: Filters = {
  search: "", level: "all", scheme: "", channel: "", city: "", min: "", max: "", from: "", to: "",
  hourFrom: 0, hourTo: 23, custom: false, marked: false,
};
export const SUSPICIOUS: Filters = { ...NO_FILTERS, level: "high" };

export function applyFilters(rows: Transaction[], f: Filters, marks: Set<string>): Transaction[] {
  const search = f.search.trim().toLowerCase();
  const min = f.min === "" ? -Infinity : Number(f.min);
  const max = f.max === "" ? Infinity : Number(f.max);
  const from = f.from ? Date.parse(f.from) : -Infinity;
  const to = f.to ? Date.parse(f.to) + 86_400_000 : Infinity;
  return rows.filter((t) => {
    if (f.level !== "all" && t.level !== f.level) return false;
    if (f.scheme && schemeOf(t) !== f.scheme) return false;
    if (f.channel && t.channel !== f.channel) return false;
    if (f.city && t.city !== f.city) return false;
    if (t.amount < min || t.amount > max) return false;
    if (f.custom && !t.reasons.some((r) => r.is_custom)) return false;
    if (f.marked && !marks.has(`tx:${t.transaction_id}`)) return false;
    const time = parseTime(t.timestamp);
    if (time < from || time >= to) return false;
    const hour = new Date(time).getUTCHours();
    // A range such as 22–5 runs over midnight.
    const inHours = f.hourFrom <= f.hourTo ? hour >= f.hourFrom && hour <= f.hourTo : hour >= f.hourFrom || hour <= f.hourTo;
    if (!inHours) return false;
    return !search || `${t.transaction_id} ${t.sender_account} ${t.receiver_account} ${t.reasons.map((r) => r.text).join(" ")}`.toLowerCase().includes(search);
  });
}
