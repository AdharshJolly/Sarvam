import { failReasonText } from "../../lib/labels";
import { useState } from "react";
import { ageBucket, figureText, formatDate, formatDateTime, safeHref, sentence } from "../../lib/format";
import { highlightRanges } from "../../lib/quote";
import { useEvidence } from "../../state/EvidenceContext";
import { useClaimEvidence } from "../../state/useClaimEvidence";
import { useSession } from "../../state/useRunSession";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { depthText, designText, publicationLine, shortName } from "../../lib/papers";
import { methodText } from "../OriginGroupView";
import { PaperWarning, StudyDetails } from "../PapersList";
import { Skeleton } from "../ui/Skeleton";
import { StateChip } from "../ui/StateChip";
import { verdictChip } from "../ui/chips";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { termTitle } from "../../lib/terms";

function ClaimEvidenceView({ runId, claimId }: { runId: string; claimId: string }) {
  const { load, retry } = useClaimEvidence(runId, claimId);
  const [now] = useState(() => new Date());

  if (load.status === "loading")
    return (
      <div role="status" aria-live="polite" className="flex flex-col gap-3">
        <span className="sr-only">Loading evidence for {claimId}...</span>
        <Skeleton className="h-5 w-4/5" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-4 w-1/3" />
        <Skeleton className="h-4 w-2/3" />
      </div>
    );
  if (load.status === "error")
    return (
      <div role="alert" className="text-bad-fg font-semibold flex items-center gap-2 bg-bad-bg p-3 rounded-md border border-bad-border">
        <Icon name="XOctagon" size={16} aria-hidden />
        <p className="flex-1">
          Could not load evidence for {claimId}: {load.message}
        </p>
        <button type="button" className="underline hover:text-bad-fg/80" onClick={retry}>
          Retry
        </button>
      </div>
    );
  const { claim, passage, source, origin, verdict, paper } = load.data || {};
  const hl = highlightRanges(passage?.text || "", load.data?.quote_start, load.data?.quote_end, claim?.quote || "");
  const unestablished = load.data?.independence === "unestablished";
  const href = source?.url ? safeHref(source.url) : undefined;
  const figure = claim ? figureText(claim) : null;
  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-2">
        <h3 className="text-lg font-semibold leading-snug">{claim?.text}</h3>
        {figure ? <p className="tabular text-sm text-text-muted">{figure}</p> : null}
        {verdict ? (
          <p className="text-sm leading-relaxed text-text-muted">
            <span className="mr-2">
              <StateChip spec={verdictChip(verdict)} />
            </span>
            {load.data?.verdict_rationale}
          </p>
        ) : (
          <p className="text-sm text-text-muted">Not yet checked against its quote.</p>
        )}
      </header>

      <section aria-label="Stored passage">
        <h4 className="label mb-2">
          {paper ? `What the paper says${passage?.section && passage.section !== "other" ? ` (${passage.section})` : ""}` : "What the page says"}
        </h4>
        <p className="font-display whitespace-pre-wrap rounded-lg bg-surface-2 p-4 text-base leading-relaxed">
          {hl.segments.map((s, i) =>
            s.mark ? (
              <mark key={i} className="bg-warn-bg px-0.5 text-text">
                {s.text}
              </mark>
            ) : (
              <span key={i}>{s.text}</span>
            ),
          )}
        </p>
        {!hl.located ? (
          <p role="alert" className="mt-2 flex items-center gap-1.5 font-semibold text-bad-fg">
            <Icon name="XOctagon" size={16} aria-hidden /> Quote could not be located in the stored passage.
          </p>
        ) : null}
      </section>

      {claim?.secondhand ? (
        <p className="flex items-start gap-1.5 text-sm font-semibold text-warn-fg">
          <Icon name="AlertTriangle" size={16} className="mt-0.5 shrink-0" aria-hidden />
          This paper is repeating another study's result, so it is not used as evidence.
        </p>
      ) : null}

      {paper ? (
        <section aria-label="Paper" className="flex flex-col gap-2 text-sm">
          <h4 className="label">Paper</h4>
          {href ? (
            <a href={href} target="_blank" rel="noopener noreferrer" className="text-base font-semibold leading-snug text-text hover:underline">
              {paper.title}
            </a>
          ) : (
            <span className="text-base font-semibold leading-snug">{paper.title}</span>
          )}
          <p className="text-text-muted">
            {shortName(paper)}. {publicationLine(paper)}.
          </p>
          <p>
            {designText(paper)}. {depthText(paper)}
            {paper.text_from ? ` (${paper.text_from})` : ""}.
          </p>
          <PaperWarning paper={paper} />
          <details className="disclosure">
            <summary className="font-semibold">Study details</summary>
            <div className="pt-1">
              <StudyDetails card={paper.card} />
            </div>
          </details>
        </section>
      ) : null}

      <section aria-label="Source" className="text-sm" hidden={!!paper}>
        <h4 className="label mb-1.5">Source</h4>
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer" className="group block">
            <span className="text-base font-semibold text-text group-hover:underline">{source?.domain}</span>
            <span className="block break-all text-text-muted">{source?.url}</span>
          </a>
        ) : (
          <span className="break-all">{source?.url} (not a web link)</span>
        )}
        <p className="mt-1.5 text-text-muted">
          {sentence(source?.source_type ?? "unknown")}.{" "}
          {source?.published_at ? `Published ${formatDate(source.published_at)}${ageBucket(source.published_at, now) === "over 36 months" ? ", over 3 years old" : ""}.` : "No publication date stated."}
        </p>
        {source?.fail_reason ? (
          <p className={source.fail_reason === "provider_text_fallback" ? "text-text-muted" : "text-bad-fg"}>{failReasonText(source.fail_reason)}</p>
        ) : null}
      </section>

      <details className="disclosure text-sm">
        <summary className="font-semibold">Record details</summary>
        <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5">
          <dt className="text-text-muted">{termTitle("claim")}</dt>
          <dd className="mono">{claim?.id}</dd>
          <dt className="text-text-muted">Passage</dt>
          <dd>
            <span className="mono">{passage?.id}</span>, characters {passage?.char_start} to {passage?.char_end} of the page
          </dd>
          <dt className="text-text-muted">Page</dt>
          <dd className="mono">{source?.id}</dd>
          <dt className="text-text-muted">Retrieved</dt>
          <dd>{source?.retrieved_at ? formatDateTime(source.retrieved_at) : "unknown"}</dd>
          <dt className="text-text-muted">{termTitle("origin")}</dt>
          <dd>
            {origin ? `${origin.label} (${methodText[origin.method ?? "none"]})` : "Not yet assigned"}
            {unestablished ? ". Its independence is not established, so it counts as one source." : ""}
          </dd>
        </dl>
      </details>
    </article>
  );
}

/** Right drawer: claim, highlighted passage, verdict, origin, source (FR-24). Single instance via context. */
export function EvidenceDrawer() {
  const ev = useEvidence();
  const { runId } = useSession();
  const { close } = ev;
  const docked = useMediaQuery("(min-width: 1280px)");

  return (
    <Dialog
      isOpen={ev.isOpen}
      onClose={close}
      title="Evidence"
      placement="right"
      docked={docked}
    >
      {ev.isOpen && runId ? (
        <div className="flex flex-col gap-8 divide-y divide-border-hairline pb-8 *:not-first:pt-8">
          {ev.openIds.map((id) => (
            <ClaimEvidenceView key={`${runId}:${id}`} runId={runId} claimId={id} />
          ))}
        </div>
      ) : (
        <p className="text-text-muted">Select a statement or citation to see the passage it came from.</p>
      )}
    </Dialog>
  );
}
