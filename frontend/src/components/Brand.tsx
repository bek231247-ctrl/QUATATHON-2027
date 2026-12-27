export function Brand() {
  return (
    <span className="inline-flex shrink-0 items-center gap-2.5 font-display text-3xl font-extrabold">
      <svg viewBox="0 0 30 22" width="30" height="22" aria-hidden="true">
        <path d="M3 4h10v14h14" fill="none" stroke="#ffc83d" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      TRACE Lite
    </span>
  );
}

export function DemoLabel() {
  return (
    <span className="shrink-0 rounded border-2 border-dashed border-money bg-room-deep px-2.5 py-1 font-semibold" title="Вымышленные операции, сервер не используется">
      Демо-данные
    </span>
  );
}
