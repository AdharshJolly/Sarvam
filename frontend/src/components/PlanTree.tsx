import type { Dimension, EvidenceSlot, Task } from "@contracts/types";
import { humanise } from "../lib/format";
import { counted } from "../lib/terms";
import { taskStatusView } from "./ChallengeList";
import { EmptyState } from "./ui/EmptyState";
import { Icon } from "./ui/Icon";

/** The plan: each topic, the key points under it, what counts as enough, and the searches made. */
export function PlanTree({
  dimensions,
  slots,
  tasks,
}: {
  dimensions: Dimension[];
  slots: EvidenceSlot[];
  tasks: Task[];
}) {
  if (dimensions.length === 0) {
    return <EmptyState title="No plan yet" why="The plan appears when the planner finishes." />;
  }
  return (
    <div className="flex max-w-4xl flex-col gap-12">
      {dimensions.map((d) => (
        <section key={d.id}>
          <h3 className="text-lg font-semibold text-text">{d.name}</h3>
          {d.description ? <p className="mt-1 max-w-[70ch] text-text-muted">{d.description}</p> : null}
          <ul className="mt-3 divide-y divide-border-hairline border-y border-border-hairline">
            {slots
              .filter((s) => s.dimension_id === d.id)
              .map((s) => {
                const searches = tasks.filter((t) => t.slot_id === s.id);
                const looksFor = (s.attributes ?? []).map(humanise).join(", ");
                return (
                  <li key={s.id} id={`slot-${s.id}`} className="py-4">
                    <h4 className="font-semibold text-text">{s.name}</h4>
                    <p className="mt-0.5 max-w-[70ch]">{s.description}</p>
                    <p className="mt-1.5 text-sm text-text-muted">
                      {s.critical ? "Needed for the answer; " : ""}
                      needs {counted("origin", s.min_independent ?? 2)}
                      {s.primary_ok ? ", or one official source is enough" : ""}.{looksFor ? ` Looks for: ${looksFor}.` : ""}
                    </p>
                    {searches.length > 0 ? (
                      <details className="disclosure mt-2 text-sm">
                        <summary className="text-text-muted">
                          {searches.length} {searches.length === 1 ? "search" : "searches"}
                        </summary>
                        <ul className="mt-1.5 flex flex-col gap-1.5 pl-4">
                          {searches.map((t) => {
                            const st = taskStatusView(t.status);
                            return (
                              <li key={t.id} className="flex items-start justify-between gap-4">
                                <span>{t.query_text}</span>
                                <span className={`flex shrink-0 items-center gap-1 ${st.tone}`}>
                                  <Icon name={st.icon} size={14} aria-hidden /> {st.word}
                                </span>
                              </li>
                            );
                          })}
                        </ul>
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
