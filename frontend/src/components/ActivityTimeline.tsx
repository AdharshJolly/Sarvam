import { useEffect, useRef } from "react";
import { formatSeconds } from "../lib/format";
import { eventHint, eventLabel } from "../lib/labels";
import { useReadingMode } from "../lib/readingMode";
import { termTitle } from "../lib/terms";
import type { TimelineItem } from "../state/runStore";
import type { MeterKind } from "./BudgetMeters";
import { StateChip } from "./ui/StateChip";
import { failureChip } from "./ui/chips";
import { Icon } from "./ui/Icon";
import type { IconName } from "./ui/Icon";

export type DockFilter = "all" | "phases" | "sources" | "claims" | "assurance" | "failures" | MeterKind;

const CHIPS: { id: DockFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "phases", label: "Steps" },
  { id: "sources", label: "Sources" },
  { id: "claims", label: termTitle("claim", 2) },
  { id: "assurance", label: "Quality checks" },
  { id: "failures", label: "Failures" },
];

export function matchesFilter(item: TimelineItem, f: DockFilter): boolean {
  switch (f) {
    case "all":
      return true;
    case "phases":
      return item.kind === "phase";
    case "sources":
      return item.kind === "source";
    case "claims":
      return item.kind === "claim";
    case "assurance":
      return item.kind === "assurance";
    case "failures":
      return item.kind === "failure";
    case "searches":
      return item.type === "task.started";
    case "fetches":
      return item.type === "source.fetched" || item.type === "source.failed";
    case "llm":
      return item.tokens !== null;
    case "cost":
      return item.costUsd !== null;
    case "time":
      return item.stepMs !== null;
  }
}

const FILTER_NAME: Partial<Record<DockFilter, string>> = { searches: "searches", fetches: "pages read", llm: "AI calls", cost: "cost", time: "time taken" };

const ICON: Record<TimelineItem["kind"], IconName> = {
  phase: "Play",
  source: "FileText",
  claim: "Quote",
  assurance: "ShieldCheck",
  failure: "XOctagon",
  other: "Circle",
};

const TEXT_COLOR: Record<TimelineItem["kind"], string> = {
  phase: "text-info-fg",
  source: "text-text-muted",
  claim: "text-ok-fg",
  assurance: "text-warn-fg",
  failure: "text-bad-fg",
  other: "text-text-muted",
};

/** Filter chips plus the filtered event list. Shown in the Activity log. */
export function ActivityTimeline({
  timeline,
  startedAt,
  filter,
  onFilter,
  onOpenClaim,
  onOpenSource,
}: {
  timeline: TimelineItem[];
  startedAt: string | undefined;
  filter: DockFilter;
  onFilter: (f: DockFilter) => void;
  onOpenClaim: (id: string) => void;
  onOpenSource: (id: string) => void;
}) {
  const mode = useReadingMode();
  const listRef = useRef<HTMLOListElement | null>(null);
  const stick = useRef(true);
  const items = timeline.filter((t) => matchesFilter(t, filter));
  const t0 = startedAt ? Date.parse(startedAt) : Number.NaN;

  useEffect(() => {
    const el = listRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [items.length]);

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-2 pb-3">
        {CHIPS.map((c) => (
          <button
            key={c.id}
            type="button"
            aria-pressed={filter === c.id}
            className={`rounded-full border px-3 py-1 text-sm transition-colors pointer-coarse:min-h-11 ${
              filter === c.id
                ? "border-brand bg-brand font-semibold text-on-brand"
                : "border-border-strong bg-transparent font-medium hover:bg-surface-2"
            }`}
            onClick={() => onFilter(c.id)}
          >
            {c.label}
          </button>
        ))}
        {!CHIPS.some((c) => c.id === filter) ? (
          <span className="text-sm font-medium">
            Showing: {FILTER_NAME[filter] ?? filter}{" "}
            <button type="button" className="underline hover:text-brand-secondary" onClick={() => onFilter("all")}>
              clear
            </button>
          </span>
        ) : null}
      </div>
      <ol
        ref={listRef}
        aria-label="Events"
        className="min-h-24 flex-1 overflow-y-auto border-t border-border-hairline py-3"
        onScroll={(e) => {
          const el = e.currentTarget;
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
        }}
      >
        {items.length === 0 ? <li className="text-text-muted">No events match this filter yet.</li> : null}
        {items.map((it) => {
          const ref = it.claimId ?? it.sourceId;
          const offset = Number.isNaN(t0) ? "" : formatSeconds((Date.parse(it.ts) - t0) / 1000);
          const c = TEXT_COLOR[it.kind];
          return (
            <li key={it.id} className="grid grid-cols-[3.25rem_1.25rem_minmax(0,1fr)] items-baseline gap-x-2 border-b border-border-hairline py-2 text-sm last:border-0">
              <span className="tabular text-text-muted">{offset}</span>
              <span aria-hidden="true" className={c}>
                <Icon name={ICON[it.kind]} size={14} className="inline-block -mt-0.5" />
              </span>
              <span className="min-w-0">
                <span title={eventHint(it.type)} className="mr-1.5 font-semibold text-text">
                  {eventLabel(it.type, mode)}
                </span>
                {it.failure ? (
                  <span className="mr-2">
                    <StateChip spec={failureChip(it.failure)} />
                  </span>
                ) : null}
                {ref ? (
                  <button
                    type="button"
                    className="text-left text-text underline decoration-border-strong hover:text-brand"
                    onClick={() => (it.claimId ? onOpenClaim(it.claimId) : it.sourceId ? onOpenSource(it.sourceId) : undefined)}
                  >
                    {it.text}
                  </button>
                ) : (
                  <span className="text-text-muted">{it.text}</span>
                )}
                <span className="tabular ml-2 text-text-muted">
                  {[
                    it.stepMs !== null ? `${(it.stepMs / 1000).toFixed(1)}s` : null,
                    it.tokens !== null ? `${it.tokens.toLocaleString()} tokens` : null,
                    it.costUsd !== null ? `$${it.costUsd.toFixed(3)}` : null,
                  ]
                    .filter(Boolean)
                    .join(", ")}
                </span>
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
