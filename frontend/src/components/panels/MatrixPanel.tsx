import { phaseName } from "../../lib/labels";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  cellsForRound,
  dimensionsOf,
  latestRound,
  originsForSlot,
  rollupsForRound,
  roundDiff,
  roundsAvailable,
  slotStats,
  slotsOf,
} from "../../state/selectors";
import { coverageReasonText } from "../../lib/format";
import { useSession } from "../../state/useRunSession";
import { CoverageMatrix, MatrixTable } from "../CoverageMatrix";
import { OriginGroupView } from "../OriginGroupView";
import { EmptyState } from "../ui/EmptyState";
import { Skeleton } from "../ui/Skeleton";
import { StateChip } from "../ui/StateChip";
import { coverageChip } from "../ui/chips";
import { Icon } from "../ui/Icon";
import { Button } from "../ui/Button";
import { Segmented } from "../ui/Segmented";

export function countChange(changes: Record<string, string>, kind: string): number {
  return Object.values(changes).filter((c) => c === kind).length;
}

function MatrixSkeleton({ phase }: { phase: string }) {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-3">
      <p className="text-base text-text-muted flex items-center gap-2">
        <Icon name="Activity" size={16} className="blink" aria-hidden /> {phase}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="rounded-lg border border-border-hairline p-3">
            <Skeleton className="mb-2 h-4 w-1/3" />
            <Skeleton className="mb-2 h-5 w-4/5" />
            <Skeleton className="h-3 w-3/5" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function MatrixPanel({
  onOpenClaims,
  onOpenConflicts,
  onOpenSource,
}: {
  onOpenClaims: (slotId: string) => void;
  onOpenConflicts: () => void;
  onOpenSource: (sourceId: string) => void;
}) {
  const { view, hydrating } = useSession();
  const rounds = roundsAvailable(view);
  const latest = latestRound(view);
  const [picked, setPicked] = useState<number | null>(null);
  const [compare, setCompare] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [matrixView, setMatrixView] = useState<"grid" | "table">("grid");
  const detailRef = useRef<HTMLElement>(null);
  // Below the grid on narrow screens, so bring it into view; beside it on wide ones, where this is a no-op.
  useEffect(() => {
    if (selected) detailRef.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  const round = picked !== null && rounds.includes(picked) ? picked : latest;

  const slots = useMemo(() => slotsOf(view), [view.plan, view.run?.id]);
  const dims = useMemo(() => dimensionsOf(view), [view.plan, view.run?.id]);
  const stats = useMemo(() => slotStats(view), [view.sources, view.origins, view.tasks, view.plan]);

  const running = view.run?.status === "running" || view.run?.status === "queued";
  const phaseText = view.phase ? view.nowReason || phaseName(view.phase) : "Starting the run...";

  if (hydrating) return <MatrixSkeleton phase="Loading run state..." />;
  if (!view.plan) {
    return running ? (
      <MatrixSkeleton phase={`Planning research: ${phaseText}`} />
    ) : (
      <EmptyState title="No plan for this run" why="Coverage is laid out from the plan; this run never produced one." />
    );
  }
  if (round === null) {
    return running ? (
      <div className="flex flex-col gap-3">
        <EmptyState
          icon="Clock"
          title="Coverage is computed after the first analysis pass"
          why={`Current phase: ${phaseText}`}
        />
        <MatrixSkeleton phase="Waiting for the first evidence" />
      </div>
    ) : (
      <EmptyState
        title="No coverage analysis for this run"
        why="This run finished without a coverage analysis, so there is nothing to show here. Its plan, sources and statements are on the Evidence tab."
      />
    );
  }
  const cells = cellsForRound(view, round);
  const prevRound = rounds.filter((r) => r < round).at(-1);
  const changes = compare && prevRound !== undefined ? roundDiff(cellsForRound(view, prevRound), cells) : undefined;
  const sel = slots.find((s) => s.id === selected);
  const selCell = cells.find((c) => c.slot_id === selected);
  const counts = { GREEN: 0, AMBER: 0, RED: 0 };
  for (const c of cells) counts[c.state] += 1;

  const props = {
    dimensions: dims,
    slots,
    cells,
    rollups: rollupsForRound(view, round),
    stats,
    ...(changes ? { changes } : {}),
    selected,
    onSelect: setSelected,
  };
  const total = slots.length;

  return (
    <div className="@container flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <p className="text-lg font-semibold text-text">
          {counts.GREEN} of {total} key points well supported
          <span className="font-normal text-text-muted">
            , {counts.AMBER} partly, {total - counts.GREEN - counts.AMBER} without enough evidence
          </span>
        </p>
        <div className="ml-auto flex flex-wrap items-center gap-3 max-md:ml-0">
          {prevRound !== undefined ? (
            <label className="flex cursor-pointer items-center gap-2 text-sm">
              <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} className="accent-brand" /> Compare with round {prevRound}
            </label>
          ) : null}
          {rounds.length > 1 ? (
            <Segmented
              label="Research round"
              value={String(round)}
              onChange={(r) => setPicked(Number(r))}
              options={rounds.map((r) => ({ id: String(r), label: r === latest ? `Round ${r}, latest` : `Round ${r}` }))}
            />
          ) : null}
          <Segmented
            label="Matrix view"
            value={matrixView}
            onChange={setMatrixView}
            options={[
              { id: "grid", label: "Cards" },
              { id: "table", label: "Table" },
            ]}
          />
        </div>
      </div>

      {changes && prevRound !== undefined ? (
        <p className="rounded-lg bg-surface-2 px-4 py-3 text-sm">
          Since round {prevRound}: {countChange(changes, "improved")} improved, {countChange(changes, "worse")} worse, {countChange(changes, "new")} new,{" "}
          {countChange(changes, "same")} unchanged.
        </p>
      ) : null}

      <div className={`grid items-start gap-8 ${sel ? "@4xl:grid-cols-[minmax(0,1fr)_22rem]" : "max-w-5xl"}`}>
        <div className="@container min-w-0">{matrixView === "grid" ? <CoverageMatrix {...props} /> : <MatrixTable {...props} />}</div>
        {sel ? (
          <aside
            ref={detailRef}
            aria-label="Key point detail"
            className="scroll-mt-32 rounded-card bg-surface-2 p-5 @4xl:sticky @4xl:top-32 @4xl:max-h-[calc(100dvh-9rem)] @4xl:overflow-y-auto"
          >
            <div className="flex items-start justify-between gap-3">
              <h3 className="text-lg font-semibold leading-snug">{sel.name}</h3>
              <Button size="icon" variant="ghost" aria-label="Close detail" className="-mr-2 -mt-2" icon={<Icon name="X" size={18} aria-hidden />} onClick={() => setSelected(null)} />
            </div>
            {selCell ? (
              <div className="mt-2">
                <StateChip spec={coverageChip(selCell.state)} />
              </div>
            ) : null}
            <p className="mt-3 text-sm">{sel.description}</p>
            {selCell ? <p className="mt-3 text-sm text-text-muted">{coverageReasonText(selCell.reason)}</p> : null}
            <div className="mt-4 flex flex-wrap gap-2">
              <Button size="sm" variant="primary" onClick={() => onOpenClaims(sel.id)}>
                Read its statements
              </Button>
              {(selCell?.open_conflicts ?? 0) > 0 ? (
                <Button size="sm" onClick={onOpenConflicts}>
                  {selCell?.open_conflicts} {selCell?.open_conflicts === 1 ? "disagreement" : "disagreements"} not yet explained
                </Button>
              ) : null}
            </div>
            <details className="disclosure mt-5 border-t border-border-hairline pt-4">
              <summary className="text-sm font-semibold">Pages found by its own searches</summary>
              <p className="mb-2 mt-2 text-sm text-text-muted">Statements from pages found for other key points can count too, so these totals can differ.</p>
              <OriginGroupView slotName={sel.name} groups={originsForSlot(view, sel.id)} onOpenSource={onOpenSource} />
            </details>
          </aside>
        ) : null}
      </div>
    </div>
  );
}
