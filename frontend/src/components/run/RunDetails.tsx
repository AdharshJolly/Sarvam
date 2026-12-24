import { setReadingMode, useReadingMode } from "../../lib/readingMode";
import { useSession } from "../../state/useRunSession";
import { BudgetMeters, type MeterKind } from "../BudgetMeters";
import { PhaseStepper } from "../PhaseStepper";
import { Banner } from "../ui/Banner";

const CONNECTION = {
  open: "Connected. Updates arrive as they happen.",
  connecting: "Reconnecting to the server...",
  closed: "Not receiving updates.",
} as const;

/** What the run used against its limits, the steps it went through, and how it is displayed. */
export function RunDetails({ onOpenMeter }: { onOpenMeter: (k: MeterKind) => void }) {
  const { view } = useSession();
  const mode = useReadingMode();
  const run = view.run;
  const running = run?.status === "running" || run?.status === "queued";
  return (
    <div className="flex flex-col gap-8 pb-6">
      {view.budgetWarnings.length > 0 ? (
        <Banner tone="warn">
          Close to a limit: {view.budgetWarnings.map((w) => `${w.limit.replaceAll("_", " ")}, ${w.used} of ${w.max}`).join("; ")}
        </Banner>
      ) : null}
      <BudgetMeters usage={run ? view.usage : null} budget={run?.budget} onOpenKind={onOpenMeter} />
      <PhaseStepper current={view.phase} finished={run?.status === "completed"} live={running} />
      {running ? <p className="text-sm text-text-muted">{CONNECTION[view.connection]}</p> : null}
      <label className="flex cursor-pointer items-start gap-2.5 text-sm text-text">
        <input
          type="checkbox"
          className="mt-0.5 accent-brand"
          checked={mode === "detailed"}
          onChange={(e) => setReadingMode(e.target.checked ? "detailed" : "simple")}
        />
        <span>
          Show technical terms
          <span className="block text-text-muted">Adds the stored state names, such as GREEN, beside the plain wording.</span>
        </span>
      </label>
      {run ? (
        <p className="text-sm text-text-muted">
          Run <span className="mono">{run.id}</span>
        </p>
      ) : null}
    </div>
  );
}
