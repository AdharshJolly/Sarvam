import { StateChip } from "../ui/StateChip";
import { Icon } from "../ui/Icon";
import { certaintyChip, finalStateChip } from "../ui/chips";

/** What a finished run looks like, with made-up figures, in the same type and chips as the real page. */
export function ReportExcerpt() {
  const verdict = finalStateChip("SUFFICIENT_WITH_CAVEATS");
  return (
    <figure className="overflow-hidden rounded-xl border border-border-hairline bg-surface">
      <div className="px-5 pb-6 pt-5 sm:px-8 sm:pt-7">
        <p className="text-lg font-bold leading-snug sm:text-xl">Did the pilot reduce patient wait times?</p>
        <p className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-warn-fg">
          <Icon name={verdict.icon} size={16} aria-hidden /> {verdict.label}
        </p>
        <p className="mt-5 font-display text-lg leading-relaxed">
          Yes, at the six sites that reported. Whether it holds at other sites, and what it cost, is not established.
        </p>
        <ul className="mt-5 divide-y divide-border-hairline border-t border-border-hairline">
          <Finding text="Average wait time fell 18%, from 50 to 41 minutes." sources={["health-authority.example", "clinical-audit.example"]} certainty="supported" />
          <Finding text="The pilot covered six sites. One report says eight." sources={["state-filing.example", "newswire.example"]} certainty="contested" />
          <Finding text="Running costs rose slightly in the first quarter." sources={["press-release.example"]} certainty="single-origin" />
        </ul>
      </div>
      <figcaption className="bg-surface-2 px-5 py-3 text-sm text-text-muted sm:px-8">Illustrative: the layout is real, the figures are made up.</figcaption>
    </figure>
  );
}

function Finding({ text, sources, certainty }: { text: string; sources: string[]; certainty: "supported" | "contested" | "single-origin" }) {
  return (
    <li className="py-4">
      <p className="font-display text-lg leading-snug">{text}</p>
      <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-text-muted">
        <StateChip spec={certaintyChip(certainty)} />
        {sources.map((s) => (
          <span key={s}>{s}</span>
        ))}
      </p>
    </li>
  );
}
