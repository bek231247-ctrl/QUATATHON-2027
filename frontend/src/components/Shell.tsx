import { AnimatePresence, motion } from "framer-motion";
import { lazy, Suspense, useEffect } from "react";
import { IS_MOCK } from "../api/client";
import { ExportScreen } from "../screens/ExportScreen";
import { OperationsScreen } from "../screens/OperationsScreen";
import { useRoom, type View } from "../state/CaseContext";
import { CasePanel } from "./CasePanel";
import { DemoLabel } from "./Brand";

const DashboardScreen = lazy(() => import("../screens/DashboardScreen"));
const GraphScreen = lazy(() => import("../screens/GraphScreen"));

const VIEWS: { id: View; label: string; icon: string }[] = [
  { id: "dashboard", label: "Обзор", icon: "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z" },
  { id: "operations", label: "Операции", icon: "M4 6h16M4 12h16M4 18h10" },
  { id: "graph", label: "Граф", icon: "M8 7.5l8 2M7 9l3.5 7M15.5 12.5 13 16.500M3.500 6.500a2.500 2.500 0 1 0 5 0 2.500 2.500 0 1 0-5 0M15.500 10a2.500 2.500 0 1 0 5 0 2.500 2.500 0 1 0-5 0M9 18.500a2.500 2.500 0 1 0 5 0 2.500 2.500 0 1 0-5 0" },
  { id: "export", label: "Экспорт", icon: "M12 4v11M7.500 10.500 12 15l4.500-4.500M4 20h16" },
];

export function Shell({ onNewFile }: { onNewFile: () => void }) {
  const { c, view, go, subject, open, marks } = useRoom();
  useEffect(() => {
    const close = (e: KeyboardEvent) => e.key === "Escape" && open(null);
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [open]);

  return (
    <div className="flex h-screen overflow-hidden max-md:flex-col-reverse">
      <header className="z-10 flex w-[104px] shrink-0 flex-col items-center gap-6 border-r border-room-line bg-room py-5 max-md:w-full max-md:flex-row max-md:justify-between max-md:border-t max-md:px-3 max-md:py-2">
        <span className="text-center font-display text-xl font-extrabold leading-none max-md:hidden">
          <svg viewBox="0 0 30 22" width="44" className="mx-auto mb-1.5" aria-hidden="true">
            <path d="M3 4h10v14h14" fill="none" stroke="#ffc83d" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
          </svg>
          TRACE Lite
        </span>
        {IS_MOCK && <span className="-my-2 text-[13px] [&>span]:px-1.5"><DemoLabel /></span>}
        <nav aria-label="Разделы" className="grid w-full gap-1.5 px-2 max-md:w-auto max-md:grid-flow-col">
          {VIEWS.map((v) => (
            <button
              key={v.id} type="button" aria-current={view === v.id ? "page" : undefined} onClick={() => go(v.id)}
              className={`relative isolate grid justify-items-center gap-1 rounded-2xl px-1 py-3 text-[15px] font-bold ${view === v.id ? "text-white" : "text-room-soft hover:bg-paper hover:text-white"}`}
            >
              {view === v.id && <motion.span layoutId="tab" className="absolute inset-0 -z-10 rounded-2xl bg-[#2b3d92]" />}
              <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke={view === v.id ? "#ffc83d" : "currentColor"} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={v.icon} /></svg>
              {v.label}
              {v.id === "export" && marks.size > 0 && (
                <span className="absolute right-2 top-1.5 grid size-6 place-content-center rounded-full bg-money text-[13px] text-room-deep">{marks.size}<span className="sr-only"> отмечено</span></span>
              )}
            </button>
          ))}
        </nav>
        <button type="button" className="mt-auto grid justify-items-center gap-1 rounded-2xl px-2 py-2 text-sm font-bold text-room-soft hover:text-white max-md:mt-0" onClick={onNewFile} title={`Открыт файл ${c.name}`}>
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M13 3H6v18h12V8zM13 3v5h5M12 18v-6M9 15h6" /></svg>
          Другой файл
        </button>
      </header>

      <div className="relative flex min-h-0 min-w-0 flex-1">
        <main className="scroll-dark min-w-0 flex-1 overflow-y-auto">
          <AnimatePresence mode="wait">
            <motion.div
              key={view} className="h-full"
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}
            >
              <Suspense fallback={<p role="status" className="p-8 text-lg text-room-soft">Открываем раздел…</p>}>
                {view === "dashboard" && <DashboardScreen />}
                {view === "operations" && <OperationsScreen />}
                {view === "graph" && <GraphScreen />}
                {view === "export" && <ExportScreen />}
              </Suspense>
            </motion.div>
          </AnimatePresence>
        </main>
        <AnimatePresence>
          {subject && <CasePanel key="panel" subject={subject} />}
        </AnimatePresence>
      </div>
    </div>
  );
}
