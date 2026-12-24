import { useMemo, useState } from "react";
import { domainOf } from "../../lib/format";
import { useEvidence } from "../../state/EvidenceContext";
import { dimensionsOf, slotNameMap, slotsOf } from "../../state/selectors";
import { useSession } from "../../state/useRunSession";
import { ClaimList } from "../ClaimList";
import { PapersList } from "../PapersList";
import { PlanTree } from "../PlanTree";
import { SourcesTable } from "../SourcesTable";
import { Icon } from "../ui/Icon";
import { Segmented } from "../ui/Segmented";

export type EvidenceSection = "statements" | "sources" | "plan";

const FIELD = "h-10 rounded-lg border border-border-strong bg-surface text-sm text-text pointer-coarse:h-11";

/** What the run collected: the statements, the pages they came from, and the plan behind the searches. */
export function EvidenceTab({
  section,
  onSection,
  slotFilter,
  onSlotFilter,
}: {
  section: EvidenceSection;
  onSection: (s: EvidenceSection) => void;
  slotFilter: string | null;
  onSlotFilter: (s: string | null) => void;
}) {
  const { view } = useSession();
  const ev = useEvidence();
  const [now] = useState(() => new Date());
  const [query, setQuery] = useState("");
  const names = useMemo(() => slotNameMap(view), [view.plan]);
  const all = Object.values(view.claims);
  const sources = Object.values(view.sources);
  const review = view.run?.research_type === "academic" ? view.review : null;
  const searched = section === "sources" && review ? "papers" : section;
  const q = query.trim().toLowerCase();
  const claims = all.filter(
    (c) => (!slotFilter || c.slot_id === slotFilter) && (!q || `${c.id} ${c.text} ${c.quote}`.toLowerCase().includes(q)),
  );
  const pages = sources.filter((s) => !q || `${s.id} ${s.domain || domainOf(s.url)} ${s.url}`.toLowerCase().includes(q));

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          label="Evidence"
          value={section}
          onChange={onSection}
          options={[
            { id: "statements", label: "Statements", count: all.length },
            review
              ? { id: "sources", label: "Papers", count: (review.papers ?? []).length }
              : { id: "sources", label: "Sources", count: sources.length },
            { id: "plan", label: "Search plan" },
          ]}
        />
        {section !== "plan" ? (
          <label className="relative ml-auto max-md:ml-0 max-sm:w-full">
            <span className="sr-only">Search {searched}</span>
            <Icon name="Search" size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-text-muted" aria-hidden />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search ${searched}`}
              className={`${FIELD} w-64 pl-9 pr-3 placeholder:text-text-muted max-sm:w-full`}
            />
          </label>
        ) : null}
        {section === "statements" ? (
          <label className="max-sm:w-full">
            <span className="sr-only">Key point</span>
            <select
              value={slotFilter ?? ""}
              onChange={(e) => onSlotFilter(e.target.value || null)}
              className={`${FIELD} max-w-72 px-3 max-sm:w-full max-sm:max-w-none`}
            >
              <option value="">All key points</option>
              {[...names].map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      {section === "statements" ? (
        <ClaimList
          claims={claims}
          total={all.length}
          verdicts={view.verdicts}
          slotNames={names}
          rejected={view.rejectedClaims}
          onOpenClaim={(id) => ev.open([id])}
        />
      ) : section === "sources" && review ? (
        <PapersList review={review} query={query} />
      ) : section === "sources" ? (
        pages.length === 0 && sources.length > 0 ? (
          <p className="text-text-muted">No source matches this search.</p>
        ) : (
          <SourcesTable sources={pages} passageCounts={view.passageCounts} now={now} />
        )
      ) : (
        <PlanTree dimensions={dimensionsOf(view)} slots={slotsOf(view)} tasks={Object.values(view.tasks)} />
      )}
    </div>
  );
}
