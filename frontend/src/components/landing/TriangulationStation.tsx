import { useState } from "react";
import { SurveyDiagram } from "../SurveyDiagram";
import { Icon } from "../ui/Icon";

export function TriangulationStation() {
  const [mode, setMode] = useState<"miss" | "fix">("miss");

  return (
    <div className="w-full space-y-4">
      {/* Mode Selector Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-hairline pb-3">
        <span className="text-sm font-semibold uppercase tracking-wider text-text-muted">
          Interactive Bearing Simulator
        </span>
        <div className="flex rounded-lg border border-border-hairline bg-surface-2 p-1 text-sm font-semibold">
          <button
            type="button"
            onClick={() => setMode("miss")}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 transition-colors cursor-pointer ${
              mode === "miss"
                ? "bg-bad-bg text-bad-fg shadow-xs border border-bad-border"
                : "text-text-muted hover:text-text"
            }`}
          >
            <Icon name="XOctagon" size={14} aria-hidden />
            <span>Conflict: No Fix (Stops)</span>
          </button>
          <button
            type="button"
            onClick={() => setMode("fix")}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 transition-colors cursor-pointer ${
              mode === "fix"
                ? "bg-surface text-brand shadow-xs border border-border-hairline"
                : "text-text-muted hover:text-text"
            }`}
          >
            <Icon name="CheckCircle" size={14} aria-hidden />
            <span>Agreement: Fix Established</span>
          </button>
        </div>
      </div>

      {/* Field Sheet Canvas */}
      <div className="relative rounded-xl border border-border-hairline bg-surface p-5 sm:p-6 shadow-xs">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="font-heading text-base font-bold text-text">
              {mode === "miss" ? "Discrepancy Triangulation" : "Multi-Source Convergence"}
            </h3>
            <p className="text-sm text-text-muted">
              {mode === "miss"
                ? "Bearings diverge when numeric claims conflict. Pure code halts the run."
                : "Three independent origins verify the exact same metric. Report authorized."}
            </p>
          </div>
          <span
            className={`rounded-md px-2.5 py-1 text-sm font-bold ${
              mode === "miss"
                ? "bg-bad-bg text-bad-fg border border-bad-border"
                : "bg-ok-bg text-ok-fg border border-ok-border"
            }`}
          >
            {mode === "miss" ? "NO FIX" : "FIX FOUND"}
          </span>
        </div>

        {/* The Survey Diagram Canvas */}
        <div className="max-w-[440px] mx-auto">
          <SurveyDiagram key={mode} state={mode} deferred={false} />
        </div>

        {/* Real-time State Card under the diagram */}
        <div className="mt-4 rounded-lg border border-border-hairline bg-surface-2 p-3 text-sm">
          {mode === "miss" ? (
            <div className="space-y-1">
              <div className="flex items-center justify-between font-semibold text-bad-fg">
                <span>Code Trigger: Conflict Detected</span>
                <span>Stop Rule #4</span>
              </div>
              <p className="text-text-muted">
                Source A claims 6 sites; Source C claims 8 sites. Code refuses to average or pick one. It names the gap and terminates.
              </p>
            </div>
          ) : (
            <div className="space-y-1">
              <div className="flex items-center justify-between font-semibold text-ok-fg">
                <span>Code Trigger: 3 Independent Confirmations</span>
                <span>Consensus Rule #1</span>
              </div>
              <p className="text-text-muted">
                Clinical Audit, State Filing, and Site Report all confirm 18% wait time reduction. Zero contradiction.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
