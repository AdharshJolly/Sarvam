import type { ReportView } from "@contracts/types";
import { domainOf, safeHref } from "../../lib/format";

type Citation = NonNullable<ReportView["citations"]>[number];

/** One row per page, with the statements it backs; a page cited five times is still one source. */
function byPage(cited: Citation[]): Array<{ url: string; claims: string[] }> {
  const pages = new Map<string, string[]>();
  for (const c of cited) pages.set(c.url, [...(pages.get(c.url) ?? []), c.claim_id]);
  return [...pages].map(([url, claims]) => ({ url, claims }));
}

export function SourcesCited({ cited, onOpenClaim }: { cited: Citation[]; onOpenClaim: (claimId: string) => void }) {
  const pages = byPage(cited);
  return (
    <details id="sources-cited" className="disclosure scroll-mt-32 border-b border-border-hairline py-3">
      <summary className="text-base font-semibold text-text">Sources cited ({pages.length})</summary>
      <ul className="divide-y divide-border-hairline pl-4 pt-2 text-sm">
        {pages.map((p) => {
          const href = safeHref(p.url);
          return (
            <li key={p.url} className="flex flex-col gap-1 py-2.5">
              {href ? (
                <a href={href} target="_blank" rel="noopener noreferrer" className="group">
                  <span className="font-semibold text-text group-hover:underline">{domainOf(p.url)}</span>
                  <span className="block break-all text-text-muted">{p.url}</span>
                </a>
              ) : (
                <span className="break-all">{p.url}</span>
              )}
              <span className="flex flex-wrap items-center gap-1.5 text-text-muted">
                Backs
                {p.claims.map((id) => (
                  <button
                    key={id}
                    type="button"
                    className="mono underline decoration-border-strong hover:text-brand"
                    aria-label={`Open evidence for claim ${id}`}
                    onClick={() => onOpenClaim(id)}
                  >
                    {id}
                  </button>
                ))}
              </span>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

export function RunMetadata({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <details id="method-metadata" className="disclosure scroll-mt-32 border-b border-border-hairline py-3">
      <summary className="text-base font-semibold text-text">Method and run metadata</summary>
      <dl className="pl-4 pt-2 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-baseline justify-between gap-4 border-b border-border-hairline py-2 last:border-0">
            <dt className="text-text-muted">{k}</dt>
            <dd className="tabular text-right text-text">{v}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
