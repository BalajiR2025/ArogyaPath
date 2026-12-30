export interface TabItem<T extends string> {
  id: T;
  label: string;
  testId?: string;
}

export function Tabs<T extends string>({
  items,
  active,
  onChange,
  ariaLabel = "Section tabs",
}: {
  items: ReadonlyArray<TabItem<T>>;
  active: T;
  onChange: (id: T) => void;
  ariaLabel?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className="flex flex-wrap gap-2 p-1.5 rounded-2xl bg-slate-100 border border-slate-200"
    >
      {items.map((item) => {
        const selected = item.id === active;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={selected}
            data-testid={item.testId}
            onClick={() => onChange(item.id)}
            className={`min-h-[44px] px-4 rounded-xl text-sm font-bold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0284C7] ${
              selected
                ? "bg-[#084752] text-white shadow-sm"
                : "text-slate-700 hover:bg-white/80 hover:text-slate-900"
            }`}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}
