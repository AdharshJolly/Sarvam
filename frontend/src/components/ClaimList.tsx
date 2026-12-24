import type { Claim, ClaimRejectedPayload, ClaimStatus, Verdict } from "@contracts/types";
import { figureText, humanise } from "../lib/format";
import { term } from "../lib/terms";
import { EmptyState } from "./ui/EmptyState";
import { StateChip } from "./ui/StateChip";
import { verdictChip } from "./ui/chips";

/** The verdict is an event, so after a reload only the stored status is left to show it. */
const FROM_STATUS: Partial<Record<ClaimStatus, Verdict>> = {
  supported: "supports",
  partial: "partial",
  contested: "contradicts",
  rejected: "irrelevant",
};

/** Every stored statement, grouped by key point. A row opens the page passage behind it. */
export function ClaimList({
  claims,
  total = claims.length,
  verdicts,
  slotNames,
  rejected,
  onOpenClaim,
}: {
  claims: Claim[];
  /** Statements before filtering, to tell "none yet" from "none match". */
  total?: number;
  verdicts: Record<string, Verdict>;
  slotNames: Map<string, string>;
  rejected: ClaimRejectedPayload[];
  onOpenClaim: (claimId: string) => void;
}) {
  const bySlot = new Map<string, Claim[]>();
  for (const c of claims) bySlot.set(c.slot_id, [...(bySlot.get(c.slot_id) ?? []), c]);
  return (
    <div className="flex max-w-4xl flex-col gap-10">
      {total === 0 ? (
        <EmptyState title={`No verified ${term("claim", 2)} yet`} why="Statements appear once extraction finds quotes that exist in a stored passage." />
      ) : claims.length === 0 ? (
        <p className="text-text-muted">No statement matches. Clear the search or choose another key point.</p>
      ) : null}
      {[...bySlot.entries()].map(([slotId, list]) => (
        <section key={slotId}>
          <h3 className="text-lg font-semibold text-text">
            {slotNames.get(slotId) ?? slotId} <span className="tabular text-base font-normal text-text-muted">{list.length}</span>
          </h3>
          <ul className="mt-2 divide-y divide-border-hairline border-y border-border-hairline">
            {list.map((c) => {
              const v = verdicts[c.id] ?? (c.status ? FROM_STATUS[c.status] : undefined);
              const value = figureText(c);
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    className="group flex w-full flex-col items-start gap-1.5 py-3.5 text-left hover:bg-surface-2"
                    onClick={() => onOpenClaim(c.id)}
                  >
                    <span className="text-base leading-relaxed text-text group-hover:underline group-hover:decoration-border-strong">{c.text}</span>
                    <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-text-muted">
                      <StateChip spec={v ? verdictChip(v) : { icon: "Clock", label: "Not yet checked", tone: "muted" }} />
                      {value ? <span className="tabular">{value}</span> : null}
                      <span className="mono">{c.id}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      <details className="disclosure">
        <summary className="font-semibold">Rejected because the quote was not on the page ({rejected.length})</summary>
        {rejected.length === 0 ? (
          <p className="mt-2 text-text-muted">Nothing rejected so far.</p>
        ) : (
          <ul className="mt-2 divide-y divide-border-hairline text-sm">
            {rejected.map((r, i) => (
              <li key={`${r.slot_id}-${i}`} className="py-2.5">
                <p>&ldquo;{r.quote}&rdquo;</p>
                <p className="text-text-muted">
                  {slotNames.get(r.slot_id) ?? r.slot_id}: {humanise(r.reason)}
                </p>
              </li>
            ))}
          </ul>
        )}
      </details>
    </div>
  );
}
