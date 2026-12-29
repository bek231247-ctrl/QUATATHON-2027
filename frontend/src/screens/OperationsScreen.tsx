import { createColumnHelper, createSortedRowModel, rowSortingFeature, tableFeatures, useTable, type SortingState } from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useDeferredValue, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { Transaction } from "../api/types";
import { CustomMark, LevelShape, ScoreTile, Segmented } from "../components/ui";
import { applyFilters, NO_FILTERS, SUSPICIOUS, type Filters } from "../lib/filters";
import { channelName, count, dateTime, money, parseTime, plural } from "../lib/format";
import { LEVEL, LEVELS, needsEthicsWarning } from "../lib/risk";
import { SCHEMES, type SchemeId } from "../lib/schemes";
import { REVIEW_STATUS_LABEL, useRoom } from "../state/CaseContext";

const features = tableFeatures({ rowSortingFeature, sortedRowModel: createSortedRowModel() });
const helper = createColumnHelper<typeof features, Transaction>();
const numeric = (pick: (t: Transaction) => number) =>
  (a: { original: Transaction }, b: { original: Transaction }) => pick(a.original) - pick(b.original);
const columns = helper.columns([
  helper.accessor("risk_score", { id: "risk", header: "Риск", sortFn: numeric((t) => t.risk_score), sortDescFirst: true }),
  helper.accessor("timestamp", { id: "time", header: "Операция", sortFn: numeric((t) => parseTime(t.timestamp)), sortDescFirst: true }),
  helper.accessor("sender_account", { id: "route", header: "Кто кому", sortFn: (a, b) => a.original.sender_account.localeCompare(b.original.sender_account) }),
  helper.accessor("amount", { id: "amount", header: "Сумма", sortFn: numeric((t) => t.amount), sortDescFirst: true }),
  helper.accessor("city", { id: "place", header: "Канал и город", sortFn: (a, b) => a.original.city.localeCompare(b.original.city, "ru") }),
  helper.accessor((t) => t.reasons.length, { id: "why", header: "Причины", enableSorting: false }),
]);

export function OperationsScreen() {
  const { c, marks, getReview, filters, setFilters, subject, open } = useRoom();
  const rows = c.data.transactions;
  const [sorting, setSorting] = useState<SortingState>([{ id: "risk", desc: true }]);
  const search = useDeferredValue(filters.search);
  const applied = useMemo(() => ({ ...filters, search }), [filters, search]);
  const data = useMemo(() => applyFilters(rows, applied, marks), [rows, applied, marks]);
  const table = useTable({ features, columns, data, state: { sorting }, onSortingChange: setSorting, getRowId: (t) => t.transaction_id });
  const sorted = table.getRowModel().rows;

  const scroller = useRef<HTMLDivElement>(null);
  const virtual = useVirtualizer({
    count: sorted.length,
    getScrollElement: () => scroller.current,
    estimateSize: () => 92,
    getItemKey: (i) => sorted[i].id,
    overscan: 8,
  });
  const [intro, setIntro] = useState(true);
  useEffect(() => {
    const timer = setTimeout(() => setIntro(false), 1100);
    return () => clearTimeout(timer);
  }, []);
  useEffect(() => { scroller.current?.scrollTo({ top: 0 }); }, [applied, sorting]);

  const compact = subject !== null;
  const grid: CSSProperties = {
    gridTemplateColumns: compact ? "76px 124px 166px 90px minmax(150px,1fr)" : "76px 150px 190px 130px 150px minmax(280px,1fr)",
  };
  const total = data.reduce((sum, t) => sum + t.amount, 0);

  return (
    <div className="flex h-full flex-col gap-4 px-6 pb-5 pt-6">
      <div className="flex flex-wrap items-baseline gap-x-5">
        <h1 className="text-5xl">Операции</h1>
        <p className="text-lg text-room-soft" aria-live="polite">
          {count(data.length)} {plural(data.length, "операция", "операции", "операций")} на {money(total)}
        </p>
      </div>
      <FilterBar rows={rows} filters={filters} onChange={setFilters} marked={marks.size} />

      <div className="paper panel min-h-0 flex-1 overflow-hidden max-md:min-h-[45vh]">
        {sorted.length ? (
          <div ref={scroller} className="scroll-dark h-full overflow-auto" role="table" aria-label="Операции" aria-rowcount={sorted.length + 1}>
            <div className={compact ? "min-w-[700px]" : "min-w-[960px]"}>
              <div role="rowgroup" className="sticky top-0 z-[1] bg-paper-dim">
                {table.getHeaderGroups().map((group) => (
                  <div key={group.id} role="row" className="grid gap-4 px-5" style={grid}>
                    {group.headers.filter((h) => !(compact && h.id === "place")).map((h) => {
                      const dir = h.column.getIsSorted();
                      return (
                        <div key={h.id} role="columnheader" aria-sort={dir ? (dir === "asc" ? "ascending" : "descending") : undefined} className={h.id === "amount" ? "text-right" : undefined}>
                          {h.column.getCanSort() ? (
                            <button type="button" className="py-2.5 font-semibold hover:underline" onClick={h.column.getToggleSortingHandler()}>
                              <table.FlexRender header={h} /> <span aria-hidden="true">{dir === "asc" ? "▴" : dir === "desc" ? "▾" : ""}</span>
                            </button>
                          ) : <span className="inline-block py-2.5 font-semibold"><table.FlexRender header={h} /></span>}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
              <div role="rowgroup" className="relative" style={{ height: virtual.getTotalSize() }}>
                {virtual.getVirtualItems().map((item) => {
                  const t = sorted[item.index].original;
                  const active = subject?.kind === "tx" && subject.id === t.transaction_id;
                  return (
                    <div
                      key={item.key} role="row" aria-rowindex={item.index + 2} data-index={item.index} ref={virtual.measureElement}
                      className="absolute inset-x-0 top-0" style={{ transform: `translateY(${item.start}px)` }}
                    >
                      <div
                        className={`grid cursor-pointer gap-4 border-b border-[#1f2c68] px-5 py-3 ${active ? "bg-[#24347c]" : "hover:bg-paper-dim"} ${intro && item.index < 16 ? "row-in" : ""}`}
                        style={{ ...grid, animationDelay: `${item.index * 40}ms` }}
                        onClick={() => open({ kind: "tx", id: t.transaction_id })}
                      >
                        <div role="cell"><ScoreTile score={t.risk_score} level={t.level} /></div>
                        <div role="cell">
                          <button type="button" className="textlink font-semibold" onClick={(e) => { e.stopPropagation(); open({ kind: "tx", id: t.transaction_id }); }}>{t.transaction_id}</button>
                          <div className="text-[15px] text-ink-soft">{dateTime(t.timestamp)}</div>
                          {(() => {
                            const review = getReview(`tx:${t.transaction_id}`);
                            if (review.status === "in_review") {
                              return <div className="mt-1 inline-block rounded bg-money px-1.5 text-[13px] font-bold text-room-deep">{REVIEW_STATUS_LABEL.in_review}</div>;
                            }
                            if (review.status === "false_positive") {
                              return <div className="mt-1 inline-block rounded border border-rule bg-room-deep px-1.5 text-[13px] font-semibold text-room-soft">{REVIEW_STATUS_LABEL.false_positive}</div>;
                            }
                            if (marks.has(`tx:${t.transaction_id}`)) {
                              return <div className="mt-1 inline-block rounded bg-money px-1.5 text-[13px] font-bold text-room-deep">Отмечена</div>;
                            }
                            return null;
                          })()}
                          {getReview(`tx:${t.transaction_id}`).note.trim() && (
                            <div className="mt-0.5 text-[12px] text-sky">Есть заметка</div>
                          )}
                        </div>
                        <div role="cell" className="font-semibold">{t.sender_account} → {t.receiver_account}</div>
                        <div role="cell" className="whitespace-nowrap text-right font-display text-2xl font-bold leading-tight text-money">{money(t.amount)}</div>
                        {!compact && <div role="cell">{channelName(t.channel)}<div className="text-[15px] text-ink-soft">{t.city}</div></div>}
                        <div role="cell" className="[overflow-wrap:anywhere]">
                          {needsEthicsWarning(t) && <b className="block text-[#ffa04a]">Причин недостаточно, проверьте вручную</b>}
                          {t.reasons.some((r) => r.is_custom) && <span className="mb-1 block"><CustomMark /></span>}
                          <p className={compact ? "line-clamp-3" : undefined}>
                            {t.reasons.map((r, i) => (
                              <span key={r.text} className={r.is_custom ? "font-semibold text-[#8fdff0]" : undefined}>{i ? ". " : ""}{r.text}</span>
                            ))}
                          </p>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          <div className="grid h-full place-content-center justify-items-center gap-4 p-8 text-center">
            <h2 className="text-3xl">{filters.marked && !marks.size ? "Вы ещё ничего не отметили" : "Под эти фильтры ничего не подходит"}</h2>
            <p>{filters.marked && !marks.size ? "Откройте операцию и нажмите «Отметить для проверки»." : "Расширьте диапазон или сбросьте фильтры."}</p>
            <button type="button" className="btn" onClick={() => setFilters(NO_FILTERS)}>Показать все операции</button>
          </div>
        )}
      </div>
    </div>
  );
}

const HOURS = Array.from({ length: 24 }, (_, h) => h);

function FilterBar({ rows, filters: f, onChange, marked }: { rows: Transaction[]; filters: Filters; onChange: (f: Filters) => void; marked: number }) {
  const options = useMemo(() => ({
    channels: [...new Set(rows.map((t) => t.channel))].filter(Boolean).sort(),
    cities: [...new Set(rows.map((t) => t.city))].filter(Boolean).sort((a, b) => a.localeCompare(b, "ru")),
  }), [rows]);
  const set = (part: Partial<Filters>) => onChange({ ...f, ...part });
  const { search, level, ...rest } = f;
  const { search: _s, level: _l, ...none } = NO_FILTERS;
  const active = Object.keys(rest).filter((k) => rest[k as keyof typeof rest] !== none[k as keyof typeof none]).length;
  // On a phone the open panel would hide the list, so there the counter on the button has to do.
  const [more, setMore] = useState(() => active > 0 && window.matchMedia("(min-width: 768px)").matches);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <div className="flex items-center gap-3 max-md:flex-wrap">
        <Segmented
          label="Уровень риска" value={level} onChange={(v) => set({ level: v })}
          options={[...LEVELS.map((l) => ({ value: l as Filters["level"], label: <><LevelShape level={l} color={level === l ? LEVEL[l].color : LEVEL[l].color} />{LEVEL[l].name}</> })), { value: "all" as const, label: "Все" }]}
        />
        <input type="search" className="field w-[290px] shrink max-xl:w-[210px] max-md:w-full" aria-label="Поиск" placeholder="Операция, счёт или причина" value={search} onChange={(e) => set({ search: e.target.value })} />
        <button type="button" className="btn" aria-expanded={more} onClick={() => setMore(!more)}>Фильтры{active ? `: ${active}` : ""}</button>
        {(active > 0 || search) && <button type="button" className="textlink" onClick={() => onChange({ ...SUSPICIOUS, level })}>Сбросить</button>}
      </div>
      {more && (
        <div className="flex flex-wrap items-end gap-x-4 gap-y-3 panel p-4 max-md:grid max-md:grid-cols-2 max-md:[&_.field]:w-full max-md:[&>label:first-child]:col-span-2">
          <Labeled text="Схема">
            <select className="field" value={f.scheme} onChange={(e) => set({ scheme: e.target.value as SchemeId | "" })}>
              <option value="">Любая</option>
              {SCHEMES.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Labeled>
          <Labeled text="Канал">
            <select className="field" value={f.channel} onChange={(e) => set({ channel: e.target.value })}>
              <option value="">Любой</option>
              {options.channels.map((x) => <option key={x} value={x}>{channelName(x)}</option>)}
            </select>
          </Labeled>
          <Labeled text="Город">
            <select className="field" value={f.city} onChange={(e) => set({ city: e.target.value })}>
              <option value="">Любой</option>
              {options.cities.map((x) => <option key={x}>{x}</option>)}
            </select>
          </Labeled>
          <Labeled text="Сумма от, ₸"><input type="number" min="0" className="field w-28" value={f.min} onChange={(e) => set({ min: e.target.value })} /></Labeled>
          <Labeled text="до, ₸"><input type="number" min="0" className="field w-28" value={f.max} onChange={(e) => set({ max: e.target.value })} /></Labeled>
          <Labeled text="Дата с"><input type="date" className="field" value={f.from} onChange={(e) => set({ from: e.target.value })} /></Labeled>
          <Labeled text="по"><input type="date" className="field" value={f.to} onChange={(e) => set({ to: e.target.value })} /></Labeled>
          <Labeled text="Время с">
            <select className="field" value={f.hourFrom} onChange={(e) => set({ hourFrom: Number(e.target.value) })}>{HOURS.map((h) => <option key={h} value={h}>{h}:00</option>)}</select>
          </Labeled>
          <Labeled text="по">
            <select className="field" value={f.hourTo} onChange={(e) => set({ hourTo: Number(e.target.value) })}>{HOURS.map((h) => <option key={h} value={h}>{h}:59</option>)}</select>
          </Labeled>
          <Check checked={f.custom} onChange={(custom) => set({ custom })}>С признаком команды</Check>
          <Check checked={f.marked} onChange={(v) => set({ marked: v })}>Отмеченные{marked ? `: ${marked}` : ""}</Check>
        </div>
      )}
    </div>
  );
}

function Labeled({ text, children }: { text: string; children: React.ReactNode }) {
  return <label className="grid gap-1 text-[15px] font-semibold">{text}{children}</label>;
}
function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="flex min-h-10 cursor-pointer items-center gap-2 font-semibold max-md:col-span-2">
      <input type="checkbox" className="size-[18px] shrink-0 accent-[#45d0ea]" checked={checked} onChange={(e) => onChange(e.target.checked)} />{children}
    </label>
  );
}
