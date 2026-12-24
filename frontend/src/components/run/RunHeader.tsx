import type { BudgetUsage, Run } from "@contracts/types";
import { useState } from "react";
import { formatDateTime, formatRunCost, formatSeconds } from "../../lib/format";
import { ModeBadge } from "../ModeBadge";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Skeleton } from "../ui/Skeleton";

const LINK = "underline decoration-border-strong hover:text-brand hover:decoration-brand";

/** Asks once before stopping: the run cannot be resumed. */
function StopControl({ stopping, onStop }: { stopping: boolean; onStop: () => void }) {
  const [confirming, setConfirming] = useState(false);
  if (stopping) {
    return (
      <p aria-live="polite" className="text-sm font-medium text-text-muted">
        Stopping. Writing up what was found so far.
      </p>
    );
  }
  if (!confirming) {
    return (
      <Button size="sm" variant="danger" icon={<Icon name="Square" size={12} aria-hidden />} onClick={() => setConfirming(true)}>
        Stop run
      </Button>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Confirm stop">
      <span className="text-sm text-text">Stop and write up what was found?</span>
      <Button
        size="sm"
        variant="danger"
        onClick={() => {
          setConfirming(false);
          onStop();
        }}
      >
        Yes, stop
      </Button>
      <Button size="sm" onClick={() => setConfirming(false)}>
        Keep going
      </Button>
    </div>
  );
}

/**
 * The top of a run: the question as the page title, then one line with whether it is live or a
 * replay, when it ran, how long it took, what it cost and how much it read. Each figure opens the
 * record behind it.
 */
export function RunHeader({
  run,
  usage,
  sourceCount,
  stopping,
  onStop,
  onOpenDetails,
  onOpenActivity,
  onOpenSources,
  onAsk,
}: {
  run: Run | null;
  usage: BudgetUsage;
  sourceCount: number;
  stopping: boolean;
  onStop: () => void;
  onOpenDetails: () => void;
  onOpenActivity: () => void;
  onOpenSources: () => void;
  onAsk: () => void;
}) {
  if (!run) {
    return (
      <div role="status" className="flex flex-col gap-3 pt-8">
        <span className="sr-only">Loading run...</span>
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-4 w-1/3" />
      </div>
    );
  }
  const running = run.status === "running" || run.status === "queued";
  const scope = [run.scope?.geography, run.scope?.time_horizon, run.scope?.constraints].filter(Boolean).join(", ");
  return (
    <div className="flex flex-col gap-3 pt-6 sm:pt-8">
      <h1 className="balance max-w-4xl text-2xl font-bold leading-tight tracking-tight text-text sm:text-3xl">{run.question}</h1>
      {scope ? <p className="text-base text-text-muted">Limited to: {scope}</p> : null}
      <div className="no-print flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-text-muted">
        <ModeBadge mode={run.mode ?? null} pulsing={running} />
        <span>{formatDateTime(run.started_at)}</span>
        <button type="button" className={`tabular ${LINK}`} onClick={onOpenDetails}>
          {formatSeconds(usage.elapsed_seconds ?? 0)}, {usage.cost_known ? formatRunCost(usage) : "cost not reported"}
        </button>
        <button type="button" className={`tabular ${LINK}`} onClick={onOpenSources}>
          {run.research_type === "academic"
            ? `${sourceCount} ${sourceCount === 1 ? "paper" : "papers"} read`
            : `${sourceCount} ${sourceCount === 1 ? "source" : "sources"}`}
        </button>
        <button type="button" className={LINK} onClick={onOpenActivity}>
          Activity log
        </button>
        <Button size="sm" icon={<Icon name="Search" size={14} aria-hidden />} onClick={onAsk}>
          Ask or search
        </Button>
        {running ? (
          <div className="ml-auto max-sm:ml-0">
            <StopControl stopping={stopping} onStop={onStop} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
