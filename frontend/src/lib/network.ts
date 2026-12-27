import type { Community, RiskLevel } from "../api/types";
import { chainLayout, type Case, type CaseChain } from "./case";
import { ALERT } from "./risk";

export interface GNode {
  id: string;
  score: number;
  level: RiskLevel;
  community?: string | null;
  x?: number;
  y?: number;
  fx?: number;
  fy?: number;
}
export interface GLink {
  source: string | GNode;
  target: string | GNode;
  from: string;
  to: string;
  amount: number;
  transfers: number;
  risk: number;
  curve: number;
  /** Position in a chain replay, or -1. */
  step: number;
}
export interface GData { nodes: GNode[]; links: GLink[] }

function node(c: Case, id: string): GNode {
  const a = c.account.get(id);
  const comm = c.communityByAccount.get(id)?.community_id ?? a?.community_id ?? null;
  return { id, score: a?.risk_score ?? 0, level: a?.level ?? "low", community: comm };
}

/** One link per direction between two accounts, transfers added up. */
function collect(c: Case, riskyOnly: boolean): Map<string, GLink> {
  const links = new Map<string, GLink>();
  for (const e of c.data.graph.edges) {
    const risk = c.tx.get(e.transaction_id)?.risk_score ?? 0;
    if ((riskyOnly && risk < ALERT) || e.from === e.to) continue;
    const key = `${e.from}|${e.to}`;
    const link = links.get(key);
    if (link) {
      link.amount += e.amount;
      link.transfers++;
      link.risk = Math.max(link.risk, risk);
    } else {
      links.set(key, { source: e.from, target: e.to, from: e.from, to: e.to, amount: e.amount, transfers: 1, risk, curve: 0, step: -1 });
    }
  }
  return links;
}

/** The whole file. */
export function whole(c: Case): GData {
  return { nodes: c.data.accounts.map((a) => node(c, a.id)), links: [...collect(c, false).values()] };
}

/** Accounts within `hops` transfers of the focus, in either direction. */
export function around(c: Case, focus: string, hops: 1 | 2, riskyOnly: boolean): GData {
  const links = collect(c, riskyOnly);
  const near = new Set([focus]);
  for (let i = 0; i < hops; i++) {
    const edge = new Set(near);
    for (const l of links.values()) {
      if (edge.has(l.from)) near.add(l.to);
      if (edge.has(l.to)) near.add(l.from);
    }
  }
  const kept = [...links.values()].filter((l) => near.has(l.from) && near.has(l.to));
  for (const l of kept) if (links.has(`${l.to}|${l.from}`)) l.curve = 0.22;
  return { nodes: [...near].map((id) => (id === focus ? { ...node(c, id), fx: 0, fy: 0 } : node(c, id))), links: kept };
}

/** One link per transfer, so a replay can walk through them in time order. */
export function chainGraph(c: Case, chain: CaseChain): GData {
  const spots = chainLayout(chain);
  return {
    nodes: chain.stops.map((id) => ({ ...node(c, id), fx: spots.get(id)!.x, fy: spots.get(id)!.y })),
    links: chain.legs.map((t, step) => ({
      source: t.sender_account, target: t.receiver_account, from: t.sender_account, to: t.receiver_account,
      amount: t.amount, transfers: 1, risk: t.risk_score, curve: 0, step,
    })),
  };
}

/** Subgraph containing every account and internal transfer of a detected community. */
export function communityGraph(c: Case, community: Community): GData {
  const members = new Set(community.accounts);
  const links = collect(c, false);
  const kept = [...links.values()].filter((l) => members.has(l.from) && members.has(l.to));
  for (const l of kept) if (links.has(`${l.to}|${l.from}`)) l.curve = 0.22;
  return {
    nodes: community.accounts.map((id) => node(c, id)),
    links: kept,
  };
}
