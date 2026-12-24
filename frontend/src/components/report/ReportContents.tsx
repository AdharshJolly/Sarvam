import type { Inline } from "../../lib/reportMarkdown";
import { onAnchorClick } from "../../lib/anchor";
import { Inlines, headingId } from "./ReportBody";

export interface ContentsEntry {
  index: number;
  level: number;
  inline: Inline[];
}

const LINK = "block py-1 leading-snug hover:text-brand";

/** Contents for the report: real links, but in-page jumps that leave the router's hash alone. */
export function ReportContents({ headings, sources = true }: { headings: ContentsEntry[]; sources?: boolean }) {
  return (
    <nav aria-label="Report contents" className="text-sm">
      <p className="label mb-1.5">On this page</p>
      <ul>
        {headings.map((h) => (
          <li key={h.index} className={h.level === 3 ? "pl-3" : ""}>
            <a
              href={`#${headingId(h.index)}`}
              onClick={onAnchorClick(headingId(h.index))}
              className={`${LINK} ${h.level === 3 ? "text-text-muted" : "text-text"}`}
            >
              <Inlines nodes={h.inline} resolvable={new Set()} onCite={() => undefined} />
            </a>
          </li>
        ))}
        {sources ? (
          <li>
            <a href="#sources-cited" onClick={onAnchorClick("sources-cited")} className={`${LINK} text-text`}>
              Sources cited
            </a>
          </li>
        ) : null}
        <li>
          <a href="#method-metadata" onClick={onAnchorClick("method-metadata")} className={`${LINK} text-text`}>
            Method and run metadata
          </a>
        </li>
      </ul>
    </nav>
  );
}
