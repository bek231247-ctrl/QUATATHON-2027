/** The API contract. Scores and levels always come from the server. */
export type RiskLevel = "low" | "medium" | "high";

export interface Reason {
  text: string;
  /** True for the risk feature the team designed itself. */
  is_custom: boolean;
  /** Optional machine code, sent by the current backend. */
  code?: string;
}

export interface CsvRow {
  transaction_id: string;
  timestamp: string;
  sender_account: string;
  receiver_account: string;
  amount: number;
  channel: string;
  city: string;
  sender_account_age_days: number | null;
}

export interface Transaction extends CsvRow {
  risk_score: number;
  level: RiskLevel;
  reasons: Reason[];
}

export interface Account {
  id: string;
  risk_score: number;
  level: RiskLevel;
  reasons: Reason[];
  community_id?: string | null;
}

export interface Community {
  community_id: string;
  label: string;
  accounts: string[];
  size: number;
  tx_count: number;
  total_volume: number;
  max_risk_score: number;
  risk_level: RiskLevel;
  has_cycle: boolean;
  has_relay: boolean;
  reason_codes: string[];
}

export interface AccountExplanation {
  account_id: string;
  is_draft: true;
  source: "llm" | "deterministic_fallback";
  disclaimer: string;
  summary: string;
  risk_score: number;
  risk_level: RiskLevel;
  reasons: Reason[];
  neighbors: string[];
  transaction_ids: string[];
  community_id?: string | null;
}

export interface GraphEdge {
  from: string;
  to: string;
  amount: number;
  timestamp: string;
  transaction_id: string;
}

export interface Chain {
  accounts: string[];
  transaction_ids: string[];
  total_amount: number;
}

export interface AnalyzeResponse {
  job_id?: string;
  summary: { transactions: number; accounts: number; total_amount: number };
  transactions: Transaction[];
  accounts: Account[];
  graph: { nodes: { id: string; risk_score: number }[]; edges: GraphEdge[] };
  chains: Chain[];
  communities?: Community[];
}
