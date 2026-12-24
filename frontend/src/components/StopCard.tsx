import { plainStates } from "../lib/format";
import type { Challenge, StopDecision, TerminationReason } from "@contracts/types";
import { GLOSSARY } from "@contracts/glossary";
import { buildHash } from "../lib/route";
import { ReadingGuide } from "./ReadingGuide";
import { Banner } from "./ui/Banner";
import { Button } from "./ui/Button";
import { Icon } from "./ui/Icon";
import { TONE_TEXT, coverageChip, finalStateChip, gloss } from "./ui/chips";

/** Plain sentence for why the run stopped (contracts/glossary.py). */
export const terminationText = Object.fromEntries(
  (Object.keys(GLOSSARY.termination_reason) as TerminationReason[]).map((k) => {
    const g = gloss("termination_reason", k);
    return [k, `${g.label}. ${g.meaning}`];
  }),
) as Record<TerminationReason, string>;

export interface StopGap {
  slotId: string;
  name: string;
  /** Plain sentence (lib/gap.ts): what is missing and why. */
  reason: string;
  /** What a reader can do about it. */
  nextStep: string;
}

/** One entry per gap: its name, why it is a gap, and the next step. */
export function GapList({
  gaps,
  onOpenSlot,
  onDigDeeper,
}: {
  gaps: StopGap[];
  onOpenSlot: (slotId: string) => void;
  /** Opens the new-run form prefilled for this gap. Hidden when absent (e.g. no run loaded). */
  onDigDeeper?: (gap: StopGap) => void;
}) {
  return (
    <ul className="flex flex-col gap-4">
      {gaps.map((g) => (
        <li key={g.slotId} className="flex flex-col items-start gap-1">
          <button
            type="button"
            className="text-left font-semibold text-text underline decoration-border-strong hover:text-brand"
            onClick={() => onOpenSlot(g.slotId)}
          >
            {g.name}
          </button>
          <span className="text-text-muted">{g.reason}.</span>
          {g.nextStep ? (
            <span>
              <span className="font-semibold">Next step:</span> {g.nextStep}
            </span>
          ) : null}
          {onDigDeeper ? (
            <Button
              size="sm"
              className="mt-1.5"
              icon={<Icon name="Search" size={14} aria-hidden />}
              title="Opens the new-run form with a question about this gap. Nothing runs until you press Start."
              onClick={() => onDigDeeper(g)}
            >
              Dig deeper on this
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** Reasons where the run was cut short, so "complete" would overstate it. */
const CUT_SHORT: TerminationReason[] = ["budget", "timeout", "user_stopped", "blocked"];

const H3 = "text-sm font-semibold text-text";

/**
 * The verdict beside the answer: how far the evidence goes, where each key point stands, what is
 * missing, why the run stopped and what could change the conclusion. Announced once when it appears.
 */
export function StopCard({
  runId,
  stop,
  gaps,
  challenges,
  onOpenSlot,
  onOpenConflicts,
  onDigDeeper,
  counts,
  disputedPoints,
}: {
  runId: string;
  stop: StopDecision;
  gaps: StopGap[];
  challenges: Challenge[];
  onOpenSlot: (slotId: string) => void;
  onOpenConflicts: () => void;
  onDigDeeper?: (gap: StopGap) => void;
  counts?: { GREEN: number; AMBER: number; RED: number };
  /** Literature reviews: key points where studies point different ways. */
  disputedPoints?: number;
}) {
  const stored = stop.critical_slots as Record<string, number> | undefined;
  const count = (s: "GREEN" | "AMBER" | "RED") => counts?.[s] ?? stored?.[s] ?? stored?.[s.toLowerCase()] ?? 0;
  const openConflicts = stop.open_conflicts ?? 0;
  const rounds = stop.challenge_rounds_completed ?? 0;
  const cutShort = CUT_SHORT.includes(stop.termination_reason);
  const wouldChange = challenges.filter((c) => c.would_change_if);
  const weakened = challenges.filter((c) => c.outcome === "weakened").length;
  const caveats = stop.caveats ?? [];
  const chip = finalStateChip(stop.state);

  return (
    <section aria-live="polite" aria-label="Stop decision" className="flex flex-col gap-6 text-sm leading-relaxed text-text">
      <div>
        <div className={`flex items-start gap-2 ${TONE_TEXT[chip.tone]}`}>
          <Icon name={chip.icon} size={20} className="mt-0.5 shrink-0" aria-hidden />
          <h2 className="balance text-lg font-bold leading-snug">{gloss("final_state", stop.state).label}</h2>
        </div>
        <p className="mt-1.5 text-text-muted">{gloss("final_state", stop.state).meaning}</p>
      </div>

      <section aria-labelledby="stop-slots">
        <h3 id="stop-slots" className={H3}>
          Key points checked
        </h3>
        <ul className="mt-2 divide-y divide-border-hairline border-y border-border-hairline">
          {(["GREEN", "AMBER", "RED"] as const).map((s) => {
            const c = coverageChip(s);
            const n = count(s);
            return (
              <li key={s}>
                <a href={buildHash(runId, "matrix")} className="group flex items-center gap-2 py-2 hover:text-brand">
                  <Icon name={c.icon} size={16} className={n > 0 ? TONE_TEXT[c.tone] : "text-text-muted"} aria-hidden />
                  <span className="flex-1 group-hover:underline">{c.label}</span>
                  <span className={`tabular font-semibold ${n > 0 ? "" : "text-text-muted"}`}>{n}</span>
                </a>
              </li>
            );
          })}
        </ul>
        {disputedPoints !== undefined ? (
          disputedPoints === 0 ? (
            <p className="mt-2 text-text-muted">No key point has studies that disagree.</p>
          ) : (
            <button type="button" className="mt-2 text-left font-medium text-bad-fg underline" onClick={onOpenConflicts}>
              Studies disagree on {disputedPoints} {disputedPoints === 1 ? "key point" : "key points"}
            </button>
          )
        ) : openConflicts === 0 ? (
          <p className="mt-2 text-text-muted">No unexplained disagreements between sources.</p>
        ) : (
          <button type="button" className="mt-2 text-left font-medium text-bad-fg underline" onClick={onOpenConflicts}>
            {openConflicts} {openConflicts === 1 ? "disagreement" : "disagreements"} between sources not yet explained
          </button>
        )}
      </section>

      <section aria-labelledby="stop-missing">
        <h3 id="stop-missing" className={H3}>
          What is missing
        </h3>
        {gaps.length > 0 || caveats.length > 0 ? (
          <div className="mt-2 flex flex-col gap-4">
            {gaps.length > 0 ? <GapList gaps={gaps} onOpenSlot={onOpenSlot} onDigDeeper={onDigDeeper} /> : null}
            {caveats.length > 0 ? (
              <ul className="list-disc space-y-1 pl-4 text-text-muted">
                {caveats.map((c) => (
                  <li key={c}>{plainStates(c)}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <p className="mt-1 text-text-muted">No critical gaps or caveats.</p>
        )}
      </section>

      <section aria-labelledby="stop-why">
        <h3 id="stop-why" className={H3}>
          {cutShort ? "Research stopped" : "Research complete"}
        </h3>
        <p className="mt-1 text-text-muted">{terminationText[stop.termination_reason]}</p>
        {cutShort && rounds === 0 ? (
          <div className="mt-2">
            <Banner tone="warn">The challenge round was not completed</Banner>
          </div>
        ) : (
          <p className="mt-1 text-text-muted">
            It tried to disprove its own answer in {rounds} round{rounds === 1 ? "" : "s"}.{" "}
            {weakened === 0 ? "No weakened conclusions." : `${weakened} conclusion${weakened === 1 ? "" : "s"} weakened.`}
          </p>
        )}
      </section>

      {wouldChange.length > 0 ? (
        <details className="disclosure">
          <summary className={H3}>What could change this conclusion ({wouldChange.length})</summary>
          <ul className="mt-2 list-disc space-y-1.5 pl-4 text-text-muted">
            {wouldChange.map((c) => (
              <li key={c.id}>{c.would_change_if}</li>
            ))}
          </ul>
        </details>
      ) : null}
      <ReadingGuide />
    </section>
  );
}
