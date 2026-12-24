import { useMemo } from "react";
import { isDisputed } from "../../lib/papers";
import { cellsForRound, latestRound, worstCriticalSlots } from "../../state/selectors";
import { useDigDeeper } from "../../state/useDigDeeper";
import { useSession } from "../../state/useRunSession";
import { StopCard } from "../StopCard";

/** The stop card for the loaded run; nothing until the run has decided to stop. */
export function VerdictPanel({ onOpenSlot, onOpenConflicts }: { onOpenSlot: (slotId: string) => void; onOpenConflicts: () => void }) {
  const { view, runId } = useSession();
  const digDeeper = useDigDeeper();
  const counts = useMemo(() => {
    const cells = cellsForRound(view, latestRound(view));
    if (cells.length === 0) return undefined;
    const n = { GREEN: 0, AMBER: 0, RED: 0 };
    for (const c of cells) n[c.state] += 1;
    return n;
  }, [view]);
  if (!runId || !view.stop) return null;
  return (
    <StopCard
      runId={runId}
      stop={view.stop}
      gaps={worstCriticalSlots(view)}
      challenges={Object.values(view.challenges)}
      onOpenSlot={onOpenSlot}
      onOpenConflicts={onOpenConflicts}
      onDigDeeper={digDeeper}
      counts={counts}
      disputedPoints={view.run?.research_type === "academic" ? (view.review?.strength ?? []).filter(isDisputed).length : undefined}
    />
  );
}
