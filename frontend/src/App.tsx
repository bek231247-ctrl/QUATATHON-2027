import { AnimatePresence, motion } from "framer-motion";
import { useState } from "react";
import type { AnalyzeResponse } from "./api/types";
import { Shell } from "./components/Shell";
import { openCase, type Case } from "./lib/case";
import { UploadScreen } from "./screens/UploadScreen";
import { CaseProvider } from "./state/CaseContext";

export function App() {
  const [c, setCase] = useState<Case | null>(null);
  return (
    <AnimatePresence mode="wait">
      <motion.div key={c ? "case" : "upload"} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
        {c ? (
          <CaseProvider c={c}>
            <Shell onNewFile={() => setCase(null)} />
          </CaseProvider>
        ) : (
          <UploadScreen onReady={(name: string, data: AnalyzeResponse) => setCase(openCase(name, data))} />
        )}
      </motion.div>
    </AnimatePresence>
  );
}
