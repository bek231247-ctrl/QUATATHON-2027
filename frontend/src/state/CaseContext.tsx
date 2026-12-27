import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { Case } from "../lib/case";
import { NO_FILTERS, SUSPICIOUS, type Filters } from "../lib/filters";

export type View = "dashboard" | "operations" | "graph" | "export";
export type Subject = { kind: "tx" | "account"; id: string };
export type ReviewStatus = "new" | "in_review" | "false_positive";

export interface ReviewEntry {
  status: ReviewStatus;
  note: string;
}

export const REVIEW_STATUS_LABEL: Record<ReviewStatus, string> = {
  new: "Новое",
  in_review: "На проверке",
  false_positive: "Ложная тревога",
};

const EMPTY_REVIEW: ReviewEntry = { status: "new", note: "" };

interface Room {
  c: Case;
  view: View;
  go: (view: View) => void;
  /** What the side panel shows. */
  subject: Subject | null;
  open: (subject: Subject | null) => void;
  marks: Set<string>;
  toggleMark: (key: string) => void;
  reviews: Record<string, ReviewEntry>;
  getReview: (key: string) => ReviewEntry;
  setReview: (key: string, patch: Partial<ReviewEntry>) => void;
  focus: string;
  /** Open the graph around one account. */
  showOnGraph: (account: string) => void;
  /** Chain being replayed on the graph. */
  chain: string | null;
  replay: (chain: string | null) => void;
  /** Community highlighted/filtered on the graph. */
  community: string | null;
  selectCommunity: (id: string | null) => void;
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

function readReviews(key: string): Record<string, ReviewEntry> {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) ?? "{}");
    if (!saved || typeof saved !== "object") return {};
    const out: Record<string, ReviewEntry> = {};
    for (const [k, v] of Object.entries(saved as Record<string, unknown>)) {
      if (!v || typeof v !== "object") continue;
      const entry = v as { status?: unknown; note?: unknown };
      const status: ReviewStatus =
        entry.status === "in_review" || entry.status === "false_positive" || entry.status === "new"
          ? entry.status
          : "new";
      out[k] = { status, note: typeof entry.note === "string" ? entry.note : "" };
    }
    return out;
  } catch {
    return {};
  }
}

/** Marks & reviews belong to a set of operations, so they return when the same file is opened again. */
function caseHash(c: Case): string {
  let hash = 0;
  for (const t of c.data.transactions) {
    for (const ch of `${t.transaction_id}${t.sender_account}${t.amount}`) hash = (Math.imul(hash, 31) + ch.charCodeAt(0)) | 0;
  }
  return `${c.data.transactions.length}:${hash}`;
}

export function CaseProvider({ c, children }: { c: Case; children: ReactNode }) {
  const suffix = useMemo(() => caseHash(c), [c]);
  const marksStorageKey = `trace-marks:${suffix}`;
  const reviewsStorageKey = `trace-reviews:${suffix}`;
  const [marks, setMarks] = useState(() => readMarks(marksStorageKey));
  const [reviews, setReviews] = useState(() => readReviews(reviewsStorageKey));
  const [view, setView] = useState<View>("dashboard");
  const [subject, open] = useState<Subject | null>(null);
  const [focus, setFocus] = useState(
    () => c.data.accounts.reduce((a, b) => (b.risk_score > a.risk_score ? b : a), c.data.accounts[0])?.id ?? "",
  );
  const [chain, setChain] = useState<string | null>(null);
  const [community, setCommunity] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(c.suspicious.length ? SUSPICIOUS : NO_FILTERS);

  const persistMarks = useCallback((next: Set<string>) => {
    setMarks(next);
    try {
      localStorage.setItem(marksStorageKey, JSON.stringify([...next]));
    } catch {
      // Storage can be blocked. Marks then last until the page is closed.
    }
  }, [marksStorageKey]);

  const persistReviews = useCallback((next: Record<string, ReviewEntry>) => {
    setReviews(next);
    try {
      localStorage.setItem(reviewsStorageKey, JSON.stringify(next));
    } catch {
      // Storage can be blocked. Reviews then last until the page is closed.
    }
  }, [reviewsStorageKey]);

  const toggleMark = useCallback((id: string) => {
    const nextMarks = new Set(marks);
    const added = !nextMarks.delete(id);
    if (added) nextMarks.add(id);
    persistMarks(nextMarks);

    const prev = reviews[id] ?? EMPTY_REVIEW;
    const nextStatus: ReviewStatus = added ? "in_review" : prev.status === "in_review" ? "new" : prev.status;
    persistReviews({ ...reviews, [id]: { ...prev, status: nextStatus } });
  }, [marks, reviews, persistMarks, persistReviews]);

  const getReview = useCallback((id: string): ReviewEntry => reviews[id] ?? EMPTY_REVIEW, [reviews]);

  const setReview = useCallback((id: string, patch: Partial<ReviewEntry>) => {
    const prev = reviews[id] ?? EMPTY_REVIEW;
    const updated: ReviewEntry = {
      status: patch.status ?? prev.status,
      note: patch.note ?? prev.note,
    };
    persistReviews({ ...reviews, [id]: updated });

    if (patch.status !== undefined) {
      const nextMarks = new Set(marks);
      if (updated.status === "in_review") nextMarks.add(id);
      else nextMarks.delete(id);
      persistMarks(nextMarks);
    }
  }, [marks, reviews, persistMarks, persistReviews]);

  const room: Room = {
    c, view, go: setView, subject, open, marks, toggleMark,
    reviews, getReview, setReview,
    focus, chain, community, filters, setFilters,
    showOnGraph: (id) => { setFocus(id); setChain(null); setCommunity(null); setView("graph"); },
    replay: (id) => { setChain(id); if (id) { setCommunity(null); open(null); setView("graph"); } },
    selectCommunity: (id) => { setCommunity(id); if (id) { setChain(null); setView("graph"); } },
    showOperations: (f) => { setFilters({ ...NO_FILTERS, ...f }); setView("operations"); },
  };
  return <Context.Provider value={room}>{children}</Context.Provider>;
}
