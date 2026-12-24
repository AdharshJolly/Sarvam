import type { Claim, Review } from "@contracts/types";
import { SIDES, STRENGTH_TEXT, isDisputed } from "../lib/papers";
import { EmptyState } from "./ui/EmptyState";
import { TONE_TEXT } from "./ui/chips";

/** Points where studies point different ways, with the results on each side (academic runs). */
export function StudyDisagreements({
  review,
  claims,
  slotNames,
  onOpenClaim,
}: {
  review: Review;
  claims: Claim[];
  slotNames: Map<string, string>;
  onOpenClaim: (id: string) => void;
}) {
  const split = (review.strength ?? []).filter(isDisputed);
  if (split.length === 0) {
    return <EmptyState title="No disagreement between studies" why="No key point has studies that point different ways." />;
  }
  return (
    <ul className="flex flex-col divide-y divide-border-hairline">
      {split.map((s) => {
        const mine = claims.filter((c) => c.slot_id === s.slot_id && !c.secondhand && c.status !== "rejected");
        const strength = STRENGTH_TEXT[s.strength];
        return (
          <li key={s.slot_id} className="flex flex-col gap-4 py-6 first:pt-0">
            <div>
              <h3 className="max-w-[75ch] text-lg font-semibold leading-snug">
                {review.protocol?.propositions?.[s.slot_id] ?? slotNames.get(s.slot_id) ?? s.slot_id}
              </h3>
              <p className="mt-1 text-sm text-text-muted">
                {slotNames.get(s.slot_id)}. Strength of the evidence:{" "}
                <span className={`font-semibold ${TONE_TEXT[strength.tone]}`}>{strength.label}</span>
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {SIDES.map(({ stance, label }) => {
                const side = mine.filter((c) => c.stance === stance);
                if (side.length === 0) return null;
                return (
                  <section key={stance} aria-label={label} className="rounded-lg bg-surface-2 p-4">
                    <h4 className="font-semibold">{label}</h4>
                    <ul className="mt-2 flex flex-col gap-2.5">
                      {side.map((c) => (
                        <li key={c.id}>
                          <button type="button" className="text-left underline decoration-border-strong hover:text-brand" onClick={() => onOpenClaim(c.id)}>
                            {c.text}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
