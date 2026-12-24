import type { ReactNode } from "react";
import type { Inline, ReportNode } from "../../lib/reportMarkdown";
import { type NumberedNode, layoutReport, plainText, splitChallenge, splitFinding } from "../../lib/reportSections";
import { Icon } from "../ui/Icon";
import { StateChip } from "../ui/StateChip";
import { Tooltip } from "../ui/Tooltip";
import { type ChipSpec, certaintyChip, outcomeChip } from "../ui/chips";

const warned = new Set<string>();

const CITE = "mx-0.5 rounded bg-accent px-1.5 py-0.5 font-sans text-sm font-medium text-brand hover:bg-brand hover:text-on-brand";

export function headingId(index: number): string {
  return `heading-${index}`;
}

export type Preview = (claimId: string) => string | null;

export function Inlines({ nodes, resolvable, onCite, preview }: { nodes: Inline[]; resolvable: Set<string>; onCite: (id: string) => void; preview?: Preview }): ReactNode {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text":
        return <span key={i}>{n.text}</span>;
      case "bold":
        return (
          <strong key={i}>
            <Inlines nodes={n.children} resolvable={resolvable} onCite={onCite} preview={preview} />
          </strong>
        );
      case "certainty":
        return (
          <span key={i} className="mx-1 align-middle">
            <StateChip spec={certaintyChip(n.value)} />
          </span>
        );
      case "cite":
        if (!resolvable.has(n.id)) {
          if (!warned.has(n.id)) {
            warned.add(n.id);
            console.error(`Sarvam: report cites ${n.id} which is missing from citations (contract violation)`);
          }
          return (
            <span key={i} title="This citation id is not in the report's citation list" className="text-warn-fg">
              [{n.id}] <Icon name="AlertTriangle" size={14} className="inline" aria-hidden /> unresolved citation
            </span>
          );
        }
      {
        const chip = (
          <button
            key={i}
            type="button"
            className={CITE}
            aria-label={`Open evidence for claim ${n.id}`}
            onClick={() => onCite(n.id)}
          >
            {n.id}
          </button>
        );
        // Check a citation without losing your place: the stored quote on hover, the drawer on click.
        const text = preview?.(n.id);
        return text ? (
          <Tooltip key={i} text={text}>
            {chip}
          </Tooltip>
        ) : (
          chip
        );
      }
    }
  });
}

/** The sources behind one finding, one button per publisher; each opens every statement it backs. */
function Citations({
  ids,
  resolvable,
  onCite,
  onOpen,
  preview,
  sourceOf,
}: { ids: string[] } & Pick<ReportBodyProps, "resolvable" | "onCite" | "onOpen" | "preview" | "sourceOf">) {
  const bySource = new Map<string, string[]>();
  const loose: string[] = [];
  for (const id of ids) {
    const source = resolvable.has(id) ? sourceOf?.(id) : null;
    if (source) bySource.set(source, [...(bySource.get(source) ?? []), id]);
    else loose.push(id);
  }
  return (
    <>
      {[...bySource].map(([source, claimIds]) => {
        const text = claimIds.map((id) => preview?.(id)).filter(Boolean)[0];
        const button = (
          <button
            key={source}
            type="button"
            className="rounded font-sans text-sm text-text-muted underline decoration-border-strong hover:text-brand hover:decoration-brand"
            aria-label={`Open evidence from ${source} (${claimIds.join(", ")})`}
            onClick={() => (onOpen ? onOpen(claimIds) : onCite(claimIds[0] ?? ""))}
          >
            {source}
            {claimIds.length > 1 ? ` (${claimIds.length})` : ""}
          </button>
        );
        return text ? (
          <Tooltip key={source} text={text}>
            {button}
          </Tooltip>
        ) : (
          button
        );
      })}
      {loose.length > 0 ? (
        <Inlines nodes={loose.map((id) => ({ t: "cite", id }))} resolvable={resolvable} onCite={onCite} preview={preview} />
      ) : null}
    </>
  );
}

/** "(older sources: 2024 [C9] [C10]; undated: [C6])" as alternating words and runs of citations. */
function noteParts(note: Inline[]): Array<string | string[]> {
  const out: Array<string | string[]> = [];
  for (const n of note) {
    const last = out.at(-1);
    if (n.t === "cite") {
      if (Array.isArray(last)) last.push(n.id);
      else out.push([n.id]);
    } else if (n.t === "text") {
      const text = n.text.replace(/[()]/g, "").replace(/^\s*;\s*/, "").trim();
      if (text) out.push(text.charAt(0).toUpperCase() + text.slice(1));
    }
  }
  return out;
}

const OUTCOMES = ["strengthened", "weakened", "unresolved"] as const;

/** The outcome is written as its plain label, so it is matched back to its chip; an unknown one is shown as written. */
function outcomeByLabel(label: string): ChipSpec {
  const known = [...OUTCOMES, null].map(outcomeChip).find((c) => c.label.toLowerCase() === label.toLowerCase());
  return known ?? { icon: "HelpCircle", label, tone: "muted" };
}

export interface ReportBodyProps {
  nodes: ReportNode[];
  resolvable: Set<string>;
  onCite: (id: string) => void;
  /** Opens several statements at once (all those one publisher backs). */
  onOpen?: (ids: string[]) => void;
  preview?: Preview;
  /** Publisher shown for a citation, for example "iea.org". */
  sourceOf?: (claimId: string) => string | null;
}

const HEADING = {
  1: "text-2xl mt-12",
  2: "text-2xl mt-12",
  3: "text-xl mt-8",
} as const;

/**
 * The report as a reading column of about 70 characters: the answer first and larger, findings with
 * their certainty and publishers on a line of their own, and look-up sections folded at the end.
 */
export function ReportBody({ nodes, resolvable, onCite, onOpen, preview, sourceOf }: ReportBodyProps) {
  const inl = (x: Inline[]) => <Inlines nodes={x} resolvable={resolvable} onCite={onCite} preview={preview} />;
  const layout = layoutReport(nodes);
  const isAnswer = (i: number) => {
    const before = nodes[i - 1];
    return before?.type === "heading" && plainText(before.inline) === "Bottom line";
  };

  const item = (it: Inline[], j: number) => {
    const finding = splitFinding(it);
    if (finding) {
      return (
        <li key={j} className="py-4 first:pt-1">
          <p>{inl(finding.body)}</p>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-sans text-sm text-text-muted">
            {finding.certainty?.t === "certainty" ? <StateChip spec={certaintyChip(finding.certainty.value)} /> : null}
            <Citations ids={finding.cites} resolvable={resolvable} onCite={onCite} onOpen={onOpen} preview={preview} sourceOf={sourceOf} />
            {finding.note.length > 0 ? (
              <span className="flex flex-wrap items-center gap-x-1.5">
                {noteParts(finding.note).map((part, k) =>
                  typeof part === "string" ? (
                    <span key={k}>{part}</span>
                  ) : (
                    <Citations key={k} ids={part} resolvable={resolvable} onCite={onCite} onOpen={onOpen} preview={preview} sourceOf={sourceOf} />
                  ),
                )}
              </span>
            ) : null}
          </p>
        </li>
      );
    }
    const challenge = splitChallenge(it);
    if (challenge) {
      return (
        <li key={j} className="py-4 first:pt-1">
          <p>{challenge.attack}</p>
          <p className="mt-1.5 font-sans text-sm leading-relaxed text-text-muted">
            <span className="mr-2">
              <StateChip spec={outcomeByLabel(challenge.outcome)} />
            </span>
            Would change the conclusion if: {challenge.changesIf}
          </p>
        </li>
      );
    }
    return null;
  };

  const block = ({ index: i, node: n }: NumberedNode) => {
    switch (n.type) {
      case "heading": {
        const Tag = n.level <= 2 ? "h2" : "h3";
        return (
          <Tag key={i} id={headingId(i)} className={`${HEADING[n.level as 1 | 2 | 3] ?? HEADING[3]} scroll-mt-32 font-semibold leading-snug first:mt-0`}>
            {inl(n.inline)}
          </Tag>
        );
      }
      case "paragraph":
        return (
          <p key={i} className={isAnswer(i) ? "mt-3 text-xl leading-relaxed" : "my-4"}>
            {inl(n.inline)}
          </p>
        );
      case "list": {
        const rich = n.items.map(item);
        if (rich.every(Boolean)) {
          return (
            <ul key={i} className="my-2 divide-y divide-border-hairline">
              {rich}
            </ul>
          );
        }
        return (
          <ul key={i} className="my-4 list-disc space-y-2 pl-5 marker:text-text-muted">
            {n.items.map((it, j) => rich[j] ?? <li key={j}>{inl(it)}</li>)}
          </ul>
        );
      }
      case "table":
        return (
          <div key={i} className="my-4 overflow-x-auto font-sans text-sm">
            <table className="w-full text-left">
              <thead>
                <tr>
                  {n.header.map((h, j) => (
                    <th key={j} scope="col" className="border-b border-border-strong py-2 pr-4 font-semibold">
                      {inl(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {n.rows.map((r, j) => (
                  <tr key={j}>
                    {r.map((c, k) => (
                      <td key={k} className="border-b border-border-hairline py-2 pr-4 align-top">
                        {inl(c)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
    }
  };

  return (
    <div className="font-display max-w-[70ch] wrap-break-word text-lg leading-relaxed">
      {layout.main.map(block)}
      {layout.reference.length > 0 ? (
        <div className="mt-14 border-t border-border-hairline">
          {layout.reference.map((r) => (
            <details key={r.index} id={headingId(r.index)} className="disclosure scroll-mt-32 border-b border-border-hairline py-3">
              <summary className="font-sans text-base font-semibold text-text">{r.title}</summary>
              <div className="pb-2 pl-4 text-base">{r.body.map(block)}</div>
            </details>
          ))}
        </div>
      ) : null}
    </div>
  );
}
