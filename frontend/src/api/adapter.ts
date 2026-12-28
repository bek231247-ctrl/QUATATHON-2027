import type { Account, AnalyzeResponse, Chain, Community, Reason, RiskLevel, Transaction } from "./types";

/**
 * Turns a server reply into the contract in ./types.
 *
 * Two shapes are accepted: the contract itself, and the reply of the current TRACE Lite backend
 * (contracts/api.json v0.1.0: from_account, risk_level, reasons[].message, no chains).
 * Nothing here calculates a score. A reply without scores is an error, never a zero.
 */

/** The team's own risk features: money returning in a ring, and a sum split up and gathered again. */
const CUSTOM_CODES = new Set(["CYCLE_RETURN", "SPLIT_AND_MERGE"]);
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
    const before = sorted.filter(
      (t) => t !== out && t.receiver_account === hub && at(t) <= at(out) && at(out) - at(t) <= 2 * DAY,
    );
    // The engine names the paying-in transfers itself; older replies only had a one-day window.
    const named = before.filter((t) => t.reasons.some((r) => r.code === "COLLECT_SOURCE"));
    const inflow = named.length ? named : before.filter((t) => at(out) - at(t) <= DAY);
    if (!inflow.length) continue;
    const payers = [...new Set(inflow.map((t) => t.sender_account))].filter((a) => a !== out.receiver_account);
    push([...payers, hub, out.receiver_account], [...inflow, out]);
  }

  // Split and merge: every leg carries the same sentence, naming the hub first and the gatherer last.
  const splits = new Map<string, Transaction[]>();
  for (const t of sorted) {
    const why = t.reasons.find((r) => r.code === "SPLIT_AND_MERGE")?.text;
    if (!why) continue;
    const hub = why.split(" ")[0];
    const legs = splits.get(why);
    if (t.receiver_account === hub && legs?.some((l) => l.sender_account === hub)) {
      splits.set(`${why}#${t.transaction_id}`, legs);
      splits.set(why, [t]);
    } else splits.set(why, [...(legs ?? []), t]);
  }
  for (const [why, legs] of splits) {
    const hub = why.split(" ")[0];
    const middles = legs.filter((l) => l.sender_account === hub).map((l) => l.receiver_account);
    const sources = legs.filter((l) => l.receiver_account === hub).map((l) => l.sender_account);
    const ends = legs.filter((l) => middles.includes(l.sender_account)).map((l) => l.receiver_account);
    if (middles.length > 1 && ends.length > 1) push([...new Set([...sources, hub, ...middles, ...ends])], legs);
  }
  return chains;
}

const COMMUNITY_CODES = new Set([
  "CYCLE_RETURN",
  "RELAY_CHAIN",
  "COLLECT_AND_FORWARD",
  "PASS_THROUGH_TRANSIT",
  "PASS_THROUGH_SOURCE",
  "FAN_IN_RECEIVER",
]);

function riskLevelFromScore(scoreValue: number): RiskLevel {
  return scoreValue >= 70 ? "high" : scoreValue >= 40 ? "medium" : "low";
}

/** Fallback BFS community grouping (matches backend/communities.py) when server omits `communities`. */
export function communitiesFromTransactions(transactions: Transaction[], accounts: Account[]): Community[] {
  const adj = new Map<string, Set<string>>();
  const relevant: Transaction[] = [];

  for (const t of transactions) {
    if (t.sender_account === t.receiver_account) continue;
    const isRelevant = t.risk_score >= 40 || t.reasons.some((r) => r.code !== undefined && COMMUNITY_CODES.has(r.code));
    if (!isRelevant) continue;
    relevant.push(t);
    if (!adj.has(t.sender_account)) adj.set(t.sender_account, new Set());
    if (!adj.has(t.receiver_account)) adj.set(t.receiver_account, new Set());
    adj.get(t.sender_account)!.add(t.receiver_account);
    adj.get(t.receiver_account)!.add(t.sender_account);
  }

  const visited = new Set<string>();
  const scoreById = new Map(accounts.map((a) => [a.id, a.risk_score]));
  const raw: Omit<Community, "community_id">[] = [];

  for (const start of [...adj.keys()].sort()) {
    if (visited.has(start)) continue;
    const queue = [start];
    visited.add(start);
    const members: string[] = [];
    while (queue.length) {
      const cur = queue.shift()!;
      members.push(cur);
      for (const next of [...(adj.get(cur) ?? [])].sort()) {
        if (!visited.has(next)) {
          visited.add(next);
          queue.push(next);
        }
      }
    }
    if (members.length < 2) continue;
    members.sort();
    const set = new Set(members);
    let txCount = 0;
    let totalVolume = 0;
    let maxRisk = Math.max(0, ...members.map((m) => scoreById.get(m) ?? 0));
    const codes = new Set<string>();
    for (const t of relevant) {
      if (set.has(t.sender_account) && set.has(t.receiver_account)) {
        txCount += 1;
        totalVolume += t.amount;
        maxRisk = Math.max(maxRisk, t.risk_score);
        for (const r of t.reasons) {
          if (r.code && r.code !== "NORMAL_ACTIVITY" && r.code !== "NORMAL_ACCOUNT_ACTIVITY") codes.add(r.code);
        }
      }
    }
    const hasCycle = codes.has("CYCLE_RETURN");
    const hasRelay = codes.has("RELAY_CHAIN");
    const label = hasCycle
      ? "Кольцо и связи"
      : hasRelay
        ? "Цепочка посредников"
        : maxRisk >= 70
          ? "Группа повышенного риска"
          : "Связанная группа";
    raw.push({
      label,
      accounts: members,
      size: members.length,
      tx_count: txCount,
      total_volume: Math.round(totalVolume * 100) / 100,
      max_risk_score: maxRisk,
      risk_level: riskLevelFromScore(maxRisk),
      has_cycle: hasCycle,
      has_relay: hasRelay,
      reason_codes: [...codes].sort(),
    });
  }

  raw.sort((a, b) =>
    b.max_risk_score - a.max_risk_score
    || Number(b.has_cycle) - Number(a.has_cycle)
    || Number(b.has_relay) - Number(a.has_relay)
    || b.size - a.size
    || a.accounts[0].localeCompare(b.accounts[0]),
  );

  return raw.map((g, i) => ({
    community_id: `COMM_${String(i + 1).padStart(2, "0")}`,
    ...g,
  }));
}

export function toContract(body: unknown): AnalyzeResponse {
  const raw = body as Json | null;
  if (!raw || !Array.isArray(raw.transactions) || !Array.isArray(raw.accounts)) {
    throw new ContractError("нет списка операций или счетов");
  }
  const transactions = (raw.transactions as Json[]).map(transaction);
  const rawAccounts: Account[] = (raw.accounts as Json[]).map((a) => {
    const id = text(a.id ?? a.account_id);
    const communityId = typeof a.community_id === "string" && a.community_id ? a.community_id : null;
    return {
      id,
      risk_score: score(a, `счёт ${id}`),
      level: level(a, `счёт ${id}`),
      reasons: reasons(a),
      ...(communityId ? { community_id: communityId } : {}),
    };
  });
  const communities: Community[] = Array.isArray(raw.communities)
    ? (raw.communities as Community[])
    : communitiesFromTransactions(transactions, rawAccounts);
  const commByAcc = new Map<string, string>();
  for (const comm of communities) {
    for (const accId of comm.accounts) commByAcc.set(accId, comm.community_id);
  }
  const accounts: Account[] = rawAccounts.map((a) =>
    a.community_id ? a : commByAcc.has(a.id) ? { ...a, community_id: commByAcc.get(a.id)! } : a,
  );
  const s = (raw.summary ?? {}) as Json;
  return {
    ...(typeof raw.job_id === "string" ? { job_id: raw.job_id } : {}),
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
    communities,
  };
}
