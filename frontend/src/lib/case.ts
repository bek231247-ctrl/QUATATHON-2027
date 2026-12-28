import type { Account, AnalyzeResponse, Chain, Community, Transaction } from "../api/types";
import { parseTime } from "./format";
import { ALERT } from "./risk";

export type ChainKind = "ring" | "relay" | "collect" | "split";
export interface CaseChain extends Chain {
  key: string;
  kind: ChainKind;
  /** Accounts without the repeated end of a ring. */
  stops: string[];
  legs: Transaction[];
  score: number;
  duration: number;
  /** What reached the end of the route. */
  arrived: number;
}
export const CHAIN_NAME: Record<ChainKind, string> = {
  ring: "Кольцо",
  relay: "Цепочка посредников",
  collect: "Сбор и вывод",
  split: "Разделили и собрали",
};

/** The server reply with lookups added. */
export interface Case {
  name: string;
  data: AnalyzeResponse;
  tx: Map<string, Transaction>;
  account: Map<string, Account>;
  history: Map<string, Transaction[]>;
  suspicious: Transaction[];
  chains: CaseChain[];
  communities: Community[];
  communityByAccount: Map<string, Community>;
}

export function openCase(name: string, data: AnalyzeResponse): Case {
  const tx = new Map(data.transactions.map((t) => [t.transaction_id, t]));
  const account = new Map(data.accounts.map((a) => [a.id, a]));
  const history = new Map<string, Transaction[]>();
  const newest = [...data.transactions].sort((a, b) => parseTime(b.timestamp) - parseTime(a.timestamp));
  for (const t of newest) {
    for (const id of new Set([t.sender_account, t.receiver_account])) {
      const list = history.get(id);
      if (list) list.push(t);
      else history.set(id, [t]);
    }
  }
  const communities = data.communities ?? [];
  const communityByAccount = new Map<string, Community>();
  for (const comm of communities) {
    for (const accId of comm.accounts) communityByAccount.set(accId, comm);
  }
  return {
    name, data, tx, account, history,
    suspicious: data.transactions.filter((t) => t.risk_score >= ALERT).sort((a, b) => b.risk_score - a.risk_score),
    chains: data.chains.map((c) => describeChain(c, tx)).filter((c) => c !== null)
      .sort((a, b) => b.score - a.score || b.total_amount - a.total_amount),
    communities,
    communityByAccount,
  };
}

export function describeChain(chain: Chain, tx: Map<string, Transaction>): CaseChain | null {
  const legs = chain.transaction_ids.map((id) => tx.get(id)).filter((t) => t !== undefined)
    .sort((a, b) => parseTime(a.timestamp) - parseTime(b.timestamp));
  if (!legs.length) return null;
  const last = legs[legs.length - 1];
  const gathered = legs.filter((l) => l.receiver_account === last.receiver_account);
  const kind: ChainKind =
    gathered.length > 1 && legs.filter((l) => l.sender_account === legs[0].receiver_account).length > 1 ? "split"
    : last.receiver_account === legs[0].sender_account ? "ring"
    : new Set(legs.map((l) => l.sender_account)).size > 2 && legs.slice(0, -1).every((l) => l.receiver_account === last.sender_account) ? "collect"
    : "relay";
  // Accounts are listed again from the transfers, in case the reply orders or omits some.
  const stops = [...new Set([...chain.accounts, ...legs.flatMap((l) => [l.sender_account, l.receiver_account])])];
  return {
    ...chain,
    key: chain.transaction_ids.join("|"),
    kind, stops, legs,
    score: Math.max(...legs.map((l) => l.risk_score)),
    duration: parseTime(last.timestamp) - parseTime(legs[0].timestamp),
    arrived: kind === "split" ? gathered.reduce((sum, l) => sum + l.amount, 0) : last.amount,
  };
}

/** Fixed positions for replaying a chain: a circle for rings, left to right for the rest. */
export function chainLayout(chain: CaseChain): Map<string, { x: number; y: number }> {
  const spots = new Map<string, { x: number; y: number }>();
  if (chain.kind === "ring") {
    const r = 46 + chain.stops.length * 12;
    chain.stops.forEach((id, i) => {
      const turn = (i / chain.stops.length) * 2 * Math.PI - Math.PI / 2;
      spots.set(id, { x: r * Math.cos(turn) * 1.35, y: r * Math.sin(turn) });
    });
    return spots;
  }
  const depth = new Map<string, number>();
  for (const leg of chain.legs) {
    const from = depth.get(leg.sender_account) ?? 0;
    depth.set(leg.sender_account, from);
    depth.set(leg.receiver_account, Math.max(depth.get(leg.receiver_account) ?? 0, from + 1));
  }
  const layers = new Map<number, string[]>();
  for (const id of chain.stops) layers.set(depth.get(id) ?? 0, [...(layers.get(depth.get(id) ?? 0) ?? []), id]);
  for (const [layer, ids] of layers) {
    ids.forEach((id, i) => spots.set(id, {
      x: layer * 110 - Math.abs(i - (ids.length - 1) / 2) * -10,
      y: (i - (ids.length - 1) / 2) * 38 + (ids.length === 1 && chain.kind === "relay" ? (layer % 2 ? 16 : -16) : 0),
    }));
  }
  return spots;
}
