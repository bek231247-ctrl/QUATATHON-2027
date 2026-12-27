import type { AnalyzeResponse, Chain, Reason, RiskLevel, Transaction } from "./types";

/**
 * Turns a server reply into the contract in ./types.
 *
 * Two shapes are accepted: the contract itself, and the reply of the current TRACE Lite backend
 * (contracts/api.json v0.1.0: from_account, risk_level, reasons[].message, no chains).
 * Nothing here calculates a score. A reply without scores is an error, never a zero.
 */

/** The team's own risk feature: money returning to its sender through a ring of accounts. */
const CUSTOM_CODES = new Set(["CYCLE_RETURN"]);
const DAY = 86_400_000;

type Json = Record<string, unknown>;

export class ContractError extends Error {}

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));

function score(item: Json, what: string): number {
  const value = item.risk_score;
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > 100) {
    throw new ContractError(`нет оценки риска от 0 до 100: ${what}`);
  }
  return value;
}

function level(item: Json, what: string): RiskLevel {
  const value = item.level ?? item.risk_level;
  if (value !== "low" && value !== "medium" && value !== "high") {
    throw new ContractError(`нет уровня риска: ${what}`);
  }
  return value;
}

function reasons(item: Json): Reason[] {
  if (!Array.isArray(item.reasons)) return [];
  return (item.reasons as Json[]).slice(0, 3).map((r) => {
    const code = typeof r.code === "string" ? r.code : undefined;
    return {
      text: text(r.text ?? r.message),
      is_custom: typeof r.is_custom === "boolean" ? r.is_custom : code !== undefined && CUSTOM_CODES.has(code),
      ...(code ? { code } : {}),
    };
  });
}

function transaction(item: Json): Transaction {
  const id = text(item.transaction_id ?? item.tx_id);
  const age = item.sender_account_age_days;
  return {
    transaction_id: id,
    timestamp: text(item.timestamp),
    sender_account: text(item.sender_account ?? item.from_account),
    receiver_account: text(item.receiver_account ?? item.to_account),
    amount: Number(item.amount),
    channel: text(item.channel),
    city: text(item.city),
    sender_account_age_days: age === null || age === undefined || age === "" ? null : Number(age),
    risk_score: score(item, `операция ${id}`),
    level: level(item, `операция ${id}`),
    reasons: reasons(item),
  };
}

/** The current backend names chains only inside reason texts, so whole chains are read from there. */
export function chainsFromReasons(transactions: Transaction[]): Chain[] {
  const at = (t: Transaction) => Date.parse(t.timestamp);
  const sorted = [...transactions].sort((a, b) => at(a) - at(b));
  const chains: Chain[] = [];
  const push = (accounts: string[], legs: Transaction[]) =>
    chains.push({
      accounts,
      transaction_ids: legs.map((l) => l.transaction_id),
      total_amount: legs.reduce((sum, l) => sum + l.amount, 0),
    });

  for (const code of ["CYCLE_RETURN", "RELAY_CHAIN"]) {
    const byPath = new Map<string, Transaction[]>();
    for (const t of sorted) {
      const why = t.reasons.find((r) => r.code === code)?.text;
      if (!why) continue;
      const path = why.slice(why.indexOf(": ") + 2);
      byPath.set(path, [...(byPath.get(path) ?? []), t]);
    }
    for (const [path, list] of byPath) {
      const stops = path.split(" → ");
      // The same accounts can repeat a route on another day: each pass is a separate chain.
      let legs: Transaction[] = [];
      for (const t of list) {
        if (t.sender_account === stops[0] && t.receiver_account === stops[1]) legs = [];
        if (t.sender_account !== stops[legs.length] || t.receiver_account !== stops[legs.length + 1]) continue;
        legs.push(t);
        if (legs.length === stops.length - 1) {
          push(stops, legs);
          legs = [];
        }
      }
    }
  }

  for (const out of sorted) {
    if (!out.reasons.some((r) => r.code === "COLLECT_AND_FORWARD")) continue;
    const hub = out.sender_account;
    const inflow = sorted.filter(
      (t) => t !== out && t.receiver_account === hub && at(t) <= at(out) && at(out) - at(t) <= DAY,
    );
    if (!inflow.length) continue;
    const payers = [...new Set(inflow.map((t) => t.sender_account))].filter((a) => a !== out.receiver_account);
    push([...payers, hub, out.receiver_account], [...inflow, out]);
  }
  return chains;
}

export function toContract(body: unknown): AnalyzeResponse {
  const raw = body as Json | null;
  if (!raw || !Array.isArray(raw.transactions) || !Array.isArray(raw.accounts)) {
    throw new ContractError("нет списка операций или счетов");
  }
  const transactions = (raw.transactions as Json[]).map(transaction);
  const accounts = (raw.accounts as Json[]).map((a) => {
    const id = text(a.id ?? a.account_id);
    return { id, risk_score: score(a, `счёт ${id}`), level: level(a, `счёт ${id}`), reasons: reasons(a) };
  });
  const s = (raw.summary ?? {}) as Json;
  return {
    summary: {
      transactions: Number(s.transactions ?? s.total_transactions ?? transactions.length),
      accounts: Number(s.accounts ?? s.total_accounts ?? accounts.length),
      total_amount: Number(s.total_amount ?? 0),
    },
    transactions,
    accounts,
    graph: (raw.graph as AnalyzeResponse["graph"] | undefined) ?? {
      nodes: accounts.map(({ id, risk_score }) => ({ id, risk_score })),
      edges: transactions.map((t) => ({
        from: t.sender_account, to: t.receiver_account, amount: t.amount,
        timestamp: t.timestamp, transaction_id: t.transaction_id,
      })),
    },
    chains: Array.isArray(raw.chains) ? (raw.chains as Chain[]) : chainsFromReasons(transactions),
  };
}
