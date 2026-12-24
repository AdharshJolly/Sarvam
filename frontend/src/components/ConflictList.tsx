import type { Claim, Conflict, ConflictKind } from "@contracts/types";
import { useClaimEvidence } from "../state/useClaimEvidence";
import { useSession } from "../state/useRunSession";
import { EmptyState } from "./ui/EmptyState";
import { Skeleton } from "./ui/Skeleton";
import { StateChip } from "./ui/StateChip";
import { conflictKindText, conflictStatusChip } from "./ui/chips";
import { Icon } from "./ui/Icon";
import { Button } from "./ui/Button";
import { humanise } from "../lib/format";
import { term } from "../lib/terms";

const whyItMatters: Record<ConflictKind, string> = {
  genuine: "Different values are reported for the same thing and period. Sarvam cannot pick a winner from the evidence it has.",
  unit_error: "The figures look far apart only because they use different units or periods. Once normalised they agree.",
  scope_difference: "The two statements describe different scopes, so both can be right.",
  temporal: "The two statements describe different time periods, so both can be right.",
  definition: "The sources define the measured thing differently, so the numbers are not directly comparable.",
};

function valueText(c: Claim): string {
  const period = c.period && c.period !== "one_time" ? ` per ${humanise(c.period)}` : "";
  return `${(c.value_num ?? 0).toLocaleString()} ${humanise(c.unit ?? "")}`.trim() + period;
}

export function Side({ side, claimId, claim }: { side: "A" | "B"; claimId: string; claim: Claim | undefined }) {
  const { runId } = useSession();
  const { load } = useClaimEvidence(runId, claimId);
  return (
    <div className="min-w-0 rounded-lg bg-surface-2 p-4">
      <p className="label mb-1">
        Source {side}
      </p>
      {claim?.value_num != null ? <p className="tabular text-xl font-bold leading-tight">{valueText(claim)}</p> : null}
      <p className="mt-1 text-base">{claim?.text ?? "(statement text not loaded)"}</p>
      <div className="mt-2 text-sm text-text-muted">
        {load.status === "loading" ? (
          <Skeleton className="h-4 w-2/3" />
        ) : load.status === "ok" ? (
          <span className="flex flex-wrap items-center gap-1">
            {load.data.source.domain}
            <span>({humanise(load.data.source.source_type ?? "unknown")})</span>
          </span>
        ) : (
          <span>Source unavailable: {load.message}</span>
        )}
      </div>
    </div>
  );
}

export function ConflictList({
  conflicts,
  claims,
  slotNames,
  onCompare,
}: {
  conflicts: Conflict[];
  claims: Map<string, Claim>;
  slotNames: Map<string, string>;
  onCompare: (claimIds: string[]) => void;
}) {
  if (conflicts.length === 0) {
    return (
      <EmptyState
        icon="Zap"
        title={`No disagreements found in the ${term("claim", 2)} collected so far`}
        why="Conflicts appear after the analysis pass compares figures within one key point. Explained disagreements stay visible too."
      />
    );
  }
  const sorted = [...conflicts].sort((a, b) => Number(b.status !== "explained") - Number(a.status !== "explained"));
  return (
    <ul className="max-w-5xl divide-y divide-border-hairline border-y border-border-hairline">
      {sorted.map((c) => {
        const status = c.status ?? "open";
        const kind = c.kind ?? "genuine";
        return (
          <li key={c.id} className="py-6">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <StateChip spec={conflictStatusChip(status)} />
              <strong className="text-lg font-semibold">{slotNames.get(c.slot_id) ?? c.slot_id}</strong>
            </div>
            <div className="grid gap-2 md:grid-cols-[1fr_auto_1fr]">
              <Side side="A" claimId={c.claim_a} claim={claims.get(c.claim_a)} />
              <p className="tabular self-center px-2 text-center text-sm text-text-muted">{c.delta_pct != null ? `${c.delta_pct.toFixed(1)}% apart` : "versus"}</p>
              <Side side="B" claimId={c.claim_b} claim={claims.get(c.claim_b)} />
            </div>
            <div className="mt-4 grid gap-4 text-sm md:grid-cols-2">
              <div>
                <p className="label mb-1">Type</p>
                <p>{conflictKindText[kind]}</p>
              </div>
              <div>
                <p className="label mb-1">Why this matters</p>
                <p className="text-base">{whyItMatters[kind]}</p>
              </div>
            </div>
            {c.explanation ? (
              <p className="mt-3 max-w-[70ch] text-base">
                <strong>Explanation: </strong>
                {c.explanation}
              </p>
            ) : null}
            {status === "explained" ? (
              <p className="mt-1 text-sm text-text-muted">
                Explained, so it does not lower how well this key point is supported.
              </p>
            ) : null}
            <Button
              className="mt-3"
              icon={<Icon name="ArrowRight" size={16} aria-hidden />}
              onClick={() => onCompare([c.claim_a, c.claim_b])}
            >
              Compare evidence
            </Button>
          </li>
        );
      })}
    </ul>
  );
}
