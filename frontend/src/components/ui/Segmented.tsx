/** A small choice between views of the same data, as pressed buttons. */
export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: ReadonlyArray<{ id: T; label: string; count?: number }>;
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full overflow-x-auto rounded-lg bg-surface-2 p-1">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          aria-pressed={value === o.id}
          onClick={() => onChange(o.id)}
          className={`whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium pointer-coarse:min-h-11 ${
            value === o.id ? "bg-surface text-text ring-1 ring-border-hairline" : "text-text-muted hover:text-text"
          }`}
        >
          {o.label}
          {o.count !== undefined ? <span className="tabular ml-1.5 font-normal text-text-muted">{o.count}</span> : null}
        </button>
      ))}
    </div>
  );
}
