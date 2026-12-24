import type { Challenge, Task } from "@contracts/types";
import { Icon, type IconName } from "./ui/Icon";
import { EmptyState } from "./ui/EmptyState";
import { StateChip } from "./ui/StateChip";
import { outcomeChip } from "./ui/chips";

const outcomeNote = {
  strengthened: "The test found nothing against it: the conclusion stands after looking for counter-evidence.",
  weakened: "The test found evidence that weakens the conclusion.",
  unresolved: "Sarvam could not settle this either way with the evidence it could reach.",
} as const;

/** A follow-up query's status as an icon and a word; unknown statuses are shown as given, never hidden. */
export function taskStatusView(status: string | undefined): { icon: IconName; word: string; tone: string } {
  switch (status ?? "pending") {
    case "done":
      return { icon: "Check", word: "Done", tone: "text-ok-fg" };
    case "running":
      return { icon: "Activity", word: "Running", tone: "text-brand" };
    case "blocked":
    case "failed":
      return { icon: "XOctagon", word: status === "failed" ? "Failed" : "Blocked", tone: "text-bad-fg" };
    case "pending":
      return { icon: "Clock", word: "Pending", tone: "text-text-muted" };
    default:
      return { icon: "Clock", word: status ?? "Pending", tone: "text-text-muted" };
  }
}

/** slotNames maps a slot id to a readable path such as "Pricing → Competitor subscription pricing". */
export function ChallengeList({
  challenges,
  tasks,
  slotNames,
  onOpenClaim,
}: {
  challenges: Challenge[];
  tasks: Task[];
  slotNames: Map<string, string>;
  onOpenClaim: (claimId: string) => void;
}) {
  if (challenges.length === 0) {
    return (
      <EmptyState
        icon="Swords"
        title="No challenges yet"
        why="At least one challenge round must run before the answer can be called solid; a hard budget or time limit can skip it, and the answer says so."
      />
    );
  }
  const rounds = [...new Set(challenges.map((c) => c.round))].sort((a, b) => a - b);
  const taskById = new Map(tasks.map((t) => [t.id, t]));
  return (
    <div className="flex max-w-4xl flex-col gap-10">
      <p className="max-w-[70ch] text-text-muted">
        Before finishing, Sarvam argues against its own answer and searches for evidence that would prove it wrong.
      </p>
      {rounds.map((r) => (
        <section key={r} aria-label={`Challenge round ${r}`}>
          {rounds.length > 1 ? <h3 className="text-lg font-semibold">Round {r}</h3> : null}
          <ul className="mt-2 divide-y divide-border-hairline border-y border-border-hairline">
            {challenges
              .filter((c) => c.round === r)
              .map((c) => {
                const searches = c.followup_task_ids ?? [];
                return (
                  <li key={c.id} className="flex flex-col gap-3 py-6">
                    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-text-muted">
                      <StateChip spec={outcomeChip(c.outcome)} />
                      {c.target_slot ? <span>{slotNames.get(c.target_slot) ?? c.target_slot}</span> : null}
                      {c.target_claim ? (
                        <button type="button" className="mono underline decoration-border-strong hover:text-brand" onClick={() => onOpenClaim(c.target_claim ?? "")}>
                          {c.target_claim}
                        </button>
                      ) : null}
                    </p>
                    <div>
                      <p className="label">What was tested</p>
                      <p className="mt-0.5 max-w-[70ch] text-lg leading-snug">{c.attack}</p>
                    </div>
                    <p className="max-w-[70ch] text-text-muted">{c.outcome ? outcomeNote[c.outcome] : "Still being tested."}</p>
                    {c.would_change_if ? (
                      <p className="max-w-[70ch]">
                        <span className="font-semibold">Would change the conclusion if:</span> {c.would_change_if}
                      </p>
                    ) : null}
                    {searches.length > 0 || c.required_evidence ? (
                      <details className="disclosure text-sm">
                        <summary className="font-semibold">Follow-up searches ({searches.length})</summary>
                        <div className="mt-2 flex flex-col gap-2 pl-4">
                          {c.required_evidence ? <p className="text-text-muted">Looked for: {c.required_evidence}</p> : null}
                          <ul className="flex flex-col gap-1.5">
                            {searches.map((id) => {
                              const t = taskById.get(id);
                              const s = taskStatusView(t?.status);
                              return (
                                <li key={id} className="flex items-start justify-between gap-4">
                                  <span className="min-w-0">{t ? t.query_text : id}</span>
                                  {t ? (
                                    <span className={`flex shrink-0 items-center gap-1 ${s.tone}`}>
                                      <Icon name={s.icon} size={14} aria-hidden /> {s.word}
                                    </span>
                                  ) : null}
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      </details>
                    ) : null}
                  </li>
                );
              })}
          </ul>
        </section>
      ))}
    </div>
  );
}
