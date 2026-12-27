import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { Case } from "../lib/case";
import { NO_FILTERS, SUSPICIOUS, type Filters } from "../lib/filters";

export type View = "dashboard" | "operations" | "graph" | "export";
export type Subject = { kind: "tx" | "account"; id: string };

interface Room {
  c: Case;
  view: View;
  go: (view: View) => void;
  /** What the side panel shows. */
  subject: Subject | null;
  open: (subject: Subject | null) => void;
  marks: Set<string>;
  toggleMark: (key: string) => void;
  focus: string;
  /** Open the graph around one account. */
  showOnGraph: (account: string) => void;
  /** Chain being replayed on the graph. */
  chain: string | null;
  replay: (chain: string | null) => void;
  filters: Filters;
  setFilters: (f: Filters) => void;
  showOperations: (f: Partial<Filters>) => void;
}

const Context = createContext<Room | null>(null);

export function useRoom(): Room {
  const room = useContext(Context);
  if (!room) throw new Error("useRoom must be used inside CaseProvider");
  return room;
}

function readMarks(key: string): Set<string> {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    return new Set(Array.isArray(saved) ? saved.map(String) : []);
  } catch {
    return new Set();
  }
}

/** Marks belong to a set of operations, so they return when the same file is opened again. */
function marksKey(c: Case): string {
  let hash = 0;
  for (const t of c.data.transactions) {
    for (const ch of `${t.transaction_id}${t.sender_account}${t.amount}`) hash = (Math.imul(hash, 31) + ch.charCodeAt(0)) | 0;
  }
  return `trace-marks:${c.data.transactions.length}:${hash}`;
}

export function CaseProvider({ c, children }: { c: Case; children: ReactNode }) {
  const key = useMemo(() => marksKey(c), [c]);
  const [marks, setMarks] = useState(() => readMarks(key));
  const [view, setView] = useState<View>("dashboard");
  const [subject, open] = useState<Subject | null>(null);
  const [focus, setFocus] = useState(
    () => c.data.accounts.reduce((a, b) => (b.risk_score > a.risk_score ? b : a), c.data.accounts[0])?.id ?? "",
  );
  const [chain, setChain] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(c.suspicious.length ? SUSPICIOUS : NO_FILTERS);

  const toggleMark = useCallback((id: string) => {
    const next = new Set(marks);
    if (!next.delete(id)) next.add(id);
    setMarks(next);
    try {
      localStorage.setItem(key, JSON.stringify([...next]));
    } catch {
      // Storage can be blocked. Marks then last until the page is closed.
    }
  }, [key, marks]);

  const room: Room = {
    c, view, go: setView, subject, open, marks, toggleMark, focus, chain, filters, setFilters,
    showOnGraph: (id) => { setFocus(id); setChain(null); setView("graph"); },
    replay: (id) => { setChain(id); if (id) { open(null); setView("graph"); } },
    showOperations: (f) => { setFilters({ ...NO_FILTERS, ...f }); setView("operations"); },
  };
  return <Context.Provider value={room}>{children}</Context.Provider>;
}
