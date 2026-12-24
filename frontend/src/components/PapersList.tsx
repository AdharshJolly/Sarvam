import type { Paper, Review, StudyCard } from "@contracts/types";
import { useState } from "react";
import { safeHref } from "../lib/format";
import { addable } from "../lib/grow";
import { type PaperGroup, cardRows, depthText, designText, groupOf, paperWarning, publicationLine, shortName } from "../lib/papers";
import { AddPapers, type Adding, GrowthResult, PdfButton, useAddPapers } from "./AddPapers";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { Icon } from "./ui/Icon";
import { Segmented } from "./ui/Segmented";
import { TONE_TEXT } from "./ui/chips";

/** What the paper says about how the study was done, each value with the sentence behind it. */
export function StudyDetails({ card }: { card: StudyCard | null | undefined }) {
  const { rows, missing } = cardRows(card);
  if (rows.length === 0) return <p className="text-sm text-text-muted">No study details could be confirmed from the text.</p>;
  return (
    <div className="text-sm">
      <dl className="divide-y divide-border-hairline">
        {rows.map((r) => (
          <div key={r.label} className="grid gap-x-6 gap-y-0.5 py-2.5 sm:grid-cols-[11rem_minmax(0,75ch)]">
            <dt className="text-text-muted">{r.label}</dt>
            <dd>
              <span className="text-text">{r.value}</span>
              {r.quote.trim() !== r.value.trim() ? <q className="mt-0.5 block font-display text-text-muted">{r.quote}</q> : null}
            </dd>
          </div>
        ))}
      </dl>
      {missing.length > 0 ? <p className="mt-2 text-text-muted">Not found in the text: {missing.join(", ")}.</p> : null}
    </div>
  );
}

export function PaperWarning({ paper }: { paper: Paper }) {
  const warning = paperWarning(paper);
  if (!warning) return null;
  return (
    <p className={`flex items-start gap-1.5 text-sm font-semibold ${TONE_TEXT[warning.tone]}`}>
      <Icon name={warning.tone === "bad" ? "XOctagon" : "AlertTriangle"} size={16} className="mt-0.5 shrink-0" aria-hidden />
      <span>
        {warning.text}
        {paper.retraction_note ? <span className="font-normal"> {paper.retraction_note}</span> : null}
      </span>
    </p>
  );
}

interface RowActions {
  adding: Adding;
  chosen: boolean;
  onChoose: () => void;
}

/** Have an unread paper read, or give the full text of one known only by its abstract. */
function PaperActions({ paper, actions }: { paper: Paper; actions: RowActions }) {
  const can = addable(paper);
  if (!actions.adding.allowed || !can) return null;
  return (
    <div className="mt-1">
      {can === "file" ? (
        <PdfButton label="Add its full text (PDF)" disabled={actions.adding.busy} onFile={(f) => void actions.adding.file(f, paper.id)} />
      ) : (
        <Button
          size="sm"
          aria-pressed={actions.chosen}
          icon={<Icon name={actions.chosen ? "Check" : "Plus"} size={14} aria-hidden />}
          onClick={actions.onChoose}
        >
          {actions.chosen ? "Chosen" : "Read this too"}
        </Button>
      )}
    </div>
  );
}

function PaperRow({ paper, actions }: { paper: Paper; actions: RowActions }) {
  const group = groupOf(paper);
  const href = safeHref(paper.url);
  return (
    <li id={paper.source_id ? `source-${paper.source_id}` : undefined} className="scroll-mt-32 py-4">
      <div className="flex flex-col gap-1.5">
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer" className="max-w-[75ch] font-semibold leading-snug text-text hover:underline">
            {paper.title}
          </a>
        ) : (
          <span className="max-w-[75ch] font-semibold leading-snug">{paper.title}</span>
        )}
        <p className="text-sm text-text-muted">
          {shortName(paper)}. {publicationLine(paper)}
        </p>
        <PaperWarning paper={paper} />
        {group === "read" ? (
          <div className="flex flex-wrap items-center gap-2">
            <Badge>{designText(paper)}</Badge>
            <Badge>{depthText(paper)}</Badge>
            {paper.card?.sample_size ? <Badge>{paper.card.sample_size.toLocaleString()} studied</Badge> : null}
            {paper.found_by === "reader" ? <Badge>Added by you</Badge> : null}
          </div>
        ) : paper.screening_reason ? (
          <p className="text-sm text-text-muted">
            {group === "excluded" ? "Left out" : "Relevant"}: {paper.screening_reason}
          </p>
        ) : null}
        {group === "read" ? (
          <details className="disclosure mt-1">
            <summary className="text-sm font-semibold">Study details</summary>
            <div className="pt-1">
              <StudyDetails card={paper.card} />
            </div>
          </details>
        ) : null}
        <PaperActions paper={paper} actions={actions} />
      </div>
    </li>
  );
}

const WHY: Record<PaperGroup, string> = {
  read: "Papers appear here once their text has been read.",
  unread: "Every relevant paper found so far has been read.",
  excluded: "No paper has been left out.",
};

/** Every paper an academic run found: read, relevant but not read, and left out with the reason. */
export function PapersList({ review, query }: { review: Review; query: string }) {
  const [group, setGroup] = useState<PaperGroup>("read");
  const adding = useAddPapers();
  const [chosen, setChosen] = useState<string[]>([]);
  const papers = review.papers ?? [];
  const picked = papers.filter((p) => chosen.includes(p.id) && addable(p) === "read");
  const inGroup = (g: PaperGroup) => papers.filter((p) => groupOf(p) === g);
  const q = query.trim().toLowerCase();
  const shown = inGroup(group).filter((p) => !q || `${p.title} ${(p.authors ?? []).join(" ")} ${p.venue ?? ""} ${p.doi ?? ""}`.toLowerCase().includes(q));
  const searches = review.searches ?? [];
  const failed = searches.filter((s) => s.failure).length;
  return (
    <div className="flex flex-col gap-4">
      <GrowthResult busy={adding.busy} onRetry={() => void adding.papers([])} />
      <AddPapers chosen={picked} onClear={() => setChosen([])} adding={adding} />
      <div>
        <Segmented
          label="Papers"
          value={group}
          onChange={setGroup}
          options={[
            { id: "read", label: "Read", count: inGroup("read").length },
            { id: "unread", label: "Relevant, not read", count: inGroup("unread").length },
            { id: "excluded", label: "Left out", count: inGroup("excluded").length },
          ]}
        />
      </div>
      <p className="text-sm text-text-muted">
        {papers.length} distinct papers from {searches.length} searches
        {failed > 0 ? `, ${failed} of which failed` : ""}.
      </p>
      {shown.length > 0 ? (
        <ul className="divide-y divide-border-hairline border-y border-border-hairline">
          {shown.map((p) => (
            <PaperRow
              key={p.id}
              paper={p}
              actions={{
                adding,
                chosen: chosen.includes(p.id),
                onChoose: () => setChosen((old) => (old.includes(p.id) ? old.filter((x) => x !== p.id) : [...old, p.id])),
              }}
            />
          ))}
        </ul>
      ) : q && inGroup(group).length > 0 ? (
        <p className="text-text-muted">No paper matches this search.</p>
      ) : (
        <EmptyState title="Nothing here" why={WHY[group]} />
      )}
    </div>
  );
}
