import type { Origin, OriginMethod, Source } from "@contracts/types";
import { domainOf, safeHref, sentence } from "../lib/format";
import { Badge } from "./ui/Badge";
import { term, termTitle } from "../lib/terms";

export const methodText: Record<OriginMethod, string> = {
  domain: "same publisher",
  near_duplicate: "near-identical text",
  shared_number: "same number and phrase",
  attribution: "cites the same source",
  none: "no signal",
};

export interface OriginGroup {
  key: string;
  origin: Origin | null;
  sources: Source[];
}

/**
 * How pages collapse into independent sources: one entry per origin with its pages under it, why
 * they were grouped, and any doubt about its independence. Copies count once.
 */
export function OriginGroupView({
  slotName,
  groups,
  onOpenSource,
}: {
  slotName: string;
  groups: OriginGroup[];
  onOpenSource?: (sourceId: string) => void;
}) {
  const total = groups.reduce((n, g) => n + g.sources.length, 0);
  const collapsedAway = total - groups.length;
  return (
    <section aria-label={`Origin groups for ${slotName}`} className="text-sm">
      <p className="text-text-muted">
        {total} {total === 1 ? "page" : "pages"} found, {groups.length} {term("origin", groups.length)}.
        {collapsedAway > 0
          ? ` ${collapsedAway} ${collapsedAway === 1 ? "page adds" : "pages add"} no independent confirmation: copies count once.`
          : ""}
      </p>
      <ul className="mt-2 divide-y divide-border-hairline">
        {groups.map((g, gi) => {
          const unestablished = !g.origin || g.origin.method === "none";
          const collapsed = g.sources.length > 1;
          const letter = String.fromCharCode(65 + (gi % 26));
          return (
            <li key={g.key} aria-label={`Origin ${letter}`} className="flex flex-col gap-1.5 py-3">
              {collapsed ? (
                <p className="flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold">{g.origin?.label ?? `${termTitle("origin")} not yet assigned`}</span>
                  <Badge>{`${g.sources.length} pages, 1 ${term("origin")}`}</Badge>
                  {g.origin ? <Badge>{methodText[g.origin.method ?? "none"]}</Badge> : null}
                </p>
              ) : null}
              <ul aria-label={`Source pages in origin ${letter}`} className={`flex flex-col gap-1.5 ${collapsed ? "pl-4" : ""}`}>
                {g.sources.map((s) => {
                  const href = safeHref(s.url);
                  const domain = s.domain || domainOf(s.url);
                  return (
                    <li key={s.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                      {href ? (
                        <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium underline decoration-border-strong hover:text-brand">
                          {domain}
                        </a>
                      ) : (
                        <span className="font-medium">{domain}</span>
                      )}
                      <span className="text-text-muted">{sentence(s.source_type ?? "unknown")}</span>
                      <button type="button" className="mono text-text-muted underline decoration-border-strong hover:text-brand" onClick={() => onOpenSource?.(s.id)}>
                        {s.id}
                      </button>
                    </li>
                  );
                })}
              </ul>
              {unestablished ? (
                <span>
                  <Badge title="Counted as one independent source for coverage, but its independence could not be established.">
                    {"? independence not established"}
                  </Badge>
                </span>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
