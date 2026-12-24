import type { Budget, BudgetUsage, Phase } from "@contracts/types";
import { formatSeconds, formatUsd } from "../lib/format";
import { type MeterKind } from "./BudgetMeters";
import { PHASE_ORDER, phaseLabel } from "./PhaseStepper";
import { Icon } from "./ui/Icon";
import { Meter } from "./ui/Meter";

type Status = "done" | "active" | "pending";

export function phaseStatus(index: number, current: number, finished: boolean): Status {
  return finished || index < current ? "done" : index === current ? "active" : "pending";
}

export interface FoundStatement {
  id: string;
  text: string;
}

const STATUS_WORD: Record<Status, string> = { done: "done", active: "current", pending: "not started" };

/**
 * The Answer view while a run is going: what it is doing now, the ten steps, the statements it has
 * recorded so far (newest first), and what it has used against its limits.
 */
export function RunProgress({
  current,
  now,
  live,
  usage,
  budget,
  onOpenMeter,
  found = [],
  onOpenStatement,
}: {
  current: Phase | null;
  now: string;
  live: boolean;
  usage: BudgetUsage;
  budget: Budget | undefined;
  onOpenMeter: (k: MeterKind) => void;
  found?: FoundStatement[];
  onOpenStatement?: (id: string) => void;
}) {
  const idx = current ? PHASE_ORDER.indexOf(current) : -1;
  const n = (x: number) => String(Math.round(x));

  return (
    <section aria-labelledby="progress-h" className="no-print flex flex-col gap-10">
      <div className="grid gap-10 lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-16">
        <ol className="flex flex-col gap-2.5 max-lg:order-2" aria-label="Steps">
          {PHASE_ORDER.map((p, i) => {
            const status = phaseStatus(i, idx, false);
            return (
              <li
                key={p}
                aria-current={status === "active" ? "step" : undefined}
                className={`flex items-center gap-3 text-base ${
                  status === "active" ? "font-semibold text-text" : status === "done" ? "text-text" : "text-text-muted"
                }`}
              >
                <span aria-hidden="true" className="flex h-5 w-5 shrink-0 items-center justify-center">
                  {status === "done" ? (
                    <Icon name="Check" size={16} className="text-ok-fg" aria-hidden />
                  ) : status === "active" ? (
                    <span className={`text-brand ${live ? "pulse-dot" : "h-2 w-2 rounded-full bg-brand"}`} />
                  ) : (
                    <span className="h-1.5 w-1.5 rounded-full bg-border-strong" />
                  )}
                </span>
                {phaseLabel(p)}
                <span className="sr-only"> ({STATUS_WORD[status]})</span>
              </li>
            );
          })}
        </ol>

        <div className="flex min-w-0 flex-col gap-8">
          <div>
            <h2 id="progress-h" className="label">
              {live ? "Now" : "Last step"}
            </h2>
            <p className="mt-1.5 max-w-[48ch] text-xl font-semibold leading-snug text-text sm:text-2xl">{now}</p>
          </div>
          {found.length > 0 ? (
            <div>
              <h3 className="label">Latest statements found</h3>
              <ul className="mt-2 divide-y divide-border-hairline border-y border-border-hairline">
                {found.map((f) => (
                  <li key={f.id}>
                    <button
                      type="button"
                      className="anim-in block w-full py-3 text-left text-base leading-relaxed text-text hover:text-brand"
                      onClick={() => onOpenStatement?.(f.id)}
                    >
                      {f.text}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="max-w-[60ch] text-base leading-relaxed text-text-muted">
              The answer appears here when the run finishes, usually in a few minutes. You can leave this page; the run is kept in
              your history.
            </p>
          )}
        </div>
      </div>

      {budget ? (
        <div className="grid grid-cols-1 gap-x-8 gap-y-4 border-t border-border-hairline pt-6 sm:grid-cols-2 lg:grid-cols-5">
          <Meter label="Searches" used={usage.searches ?? 0} max={budget.max_searches} fmt={n} onClick={() => onOpenMeter("searches")} />
          <Meter label="Pages read" used={usage.fetches ?? 0} max={budget.max_fetches} fmt={n} onClick={() => onOpenMeter("fetches")} />
          <Meter label="AI calls" used={usage.llm_calls ?? 0} max={budget.max_llm_calls} fmt={n} onClick={() => onOpenMeter("llm")} />
          {usage.cost_known ? (
            <Meter label="Cost, estimated" used={usage.cost_usd ?? 0} max={budget.max_cost_usd} fmt={formatUsd} onClick={() => onOpenMeter("cost")} />
          ) : (
            <Meter label="Tokens" used={usage.tokens ?? 0} max={undefined} fmt={(v) => `${Math.round(v / 1000)}k`} onClick={() => onOpenMeter("llm")} />
          )}
          <Meter label="Time" used={usage.elapsed_seconds ?? 0} max={budget.max_wall_seconds_soft} fmt={formatSeconds} onClick={() => onOpenMeter("time")} />
        </div>
      ) : null}
    </section>
  );
}
