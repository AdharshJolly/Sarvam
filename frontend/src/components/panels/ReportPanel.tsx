import type { ReportView } from "@contracts/types";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { runApi } from "../../api";
import { ApiError, downloadFile } from "../../api/client";
import { routes } from "../../api/url";
import { onAnchorClick } from "../../lib/anchor";
import { formatDateTime, formatRunCost } from "../../lib/format";
import { collectCitationIds, parseReport, readableMarkdown, unresolvedCitations } from "../../lib/reportMarkdown";
import type { ReportNode } from "../../lib/reportMarkdown";
import { layoutReport, screenMarkdown } from "../../lib/reportSections";
import { REVIEW_FILES, shortName } from "../../lib/papers";
import { buildHash } from "../../lib/route";
import { termTitle } from "../../lib/terms";
import { useEvidence } from "../../state/EvidenceContext";
import { openConflictCount } from "../../state/selectors";
import { errorText, useSession } from "../../state/useRunSession";
import type { MeterKind } from "../BudgetMeters";
import { GrowthResult } from "../AddPapers";
import { RunProgress } from "../RunProgress";
import { ReportBody } from "../report/ReportBody";
import { type ContentsEntry, ReportContents } from "../report/ReportContents";
import { RunMetadata, SourcesCited } from "../report/ReportMeta";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { Icon } from "../ui/Icon";
import { SkeletonLines } from "../ui/Skeleton";
import { TONE_TEXT, finalStateChip } from "../ui/chips";
import { VerdictPanel } from "./VerdictPanel";

/** The h2 and h3 headings of the report, with their position so each can be jumped to. */
export function contentsEntries(nodes: ReportNode[]): ContentsEntry[] {
  const { main, reference } = layoutReport(nodes);
  const out: ContentsEntry[] = [];
  for (const { index, node } of main) {
    if (node.type === "heading" && node.level > 1) out.push({ index, level: node.level, inline: node.inline });
  }
  for (const r of reference) out.push({ index: r.index, level: 2, inline: [{ t: "text", text: r.title }] });
  return out;
}

/** Folded sections are part of the document, so they are opened for printing and closed again after. */
function useOpenForPrint() {
  useEffect(() => {
    let opened: HTMLDetailsElement[] = [];
    const before = () => {
      opened = [...document.querySelectorAll<HTMLDetailsElement>(".print-area details:not([open])")];
      for (const d of opened) d.open = true;
    };
    const after = () => {
      for (const d of opened) d.open = false;
    };
    window.addEventListener("beforeprint", before);
    window.addEventListener("afterprint", after);
    return () => {
      window.removeEventListener("beforeprint", before);
      window.removeEventListener("afterprint", after);
    };
  }, []);
}

const LATEST = 5;

/**
 * The Answer tab. While the run is going it shows progress; once written, the report reads as a
 * document with its contents on the left and the verdict on the right. The columns follow the room
 * there is (container queries), so an open evidence drawer folds them without a layout of its own.
 */
export function ReportPanel({
  onOpenMeter,
  onOpenSlot,
  onOpenConflicts,
}: {
  onOpenMeter: (k: MeterKind) => void;
  onOpenSlot: (slotId: string) => void;
  onOpenConflicts: () => void;
}) {
  const { view, runId } = useSession();
  const ev = useEvidence();
  const [report, setReport] = useState<ReportView | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "missing" | "error">("idle");
  const [err, setErr] = useState("");
  const version = view.reportVersion;

  useEffect(() => {
    setReport(null);
    if (!runId || version === null) {
      setState(runId ? "missing" : "idle");
      return;
    }
    let cancelled = false;
    setState("loading");
    runApi
      .getReport(runId)
      .then((r) => {
        if (!cancelled) {
          setReport(r);
          setState("idle");
        }
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        if (e instanceof ApiError && e.status === 404) setState("missing");
        else {
          setErr(errorText(e));
          setState("error");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [runId, version]);

  const nodes = useMemo(() => (report ? parseReport(screenMarkdown(report.markdown)) : []), [report]);
  const resolvable = useMemo(() => new Set((report?.citations ?? []).map((c) => c.claim_id)), [report]);
  const unresolved = report ? unresolvedCitations(collectCitationIds(nodes), resolvable) : [];
  const headings = useMemo(() => contentsEntries(nodes), [nodes]);
  const dropped = report?.dropped_sentences ?? [];

  useOpenForPrint();

  const academic = view.run?.research_type === "academic";
  const paperOf = useMemo(() => new Map((view.review?.papers ?? []).map((p) => [p.source_id, shortName(p)])), [view.review]);
  const [fileError, setFileError] = useState("");
  const downloadReviewFile = (name: string) => {
    if (!report) return;
    setFileError("");
    downloadFile(routes.file(report.run_id, name), `sarvam-${report.run_id}-${name}`).catch((e: unknown) =>
      setFileError(`${name} could not be downloaded: ${errorText(e)}`),
    );
  };
  const sourceOf = (claimId: string) => {
    const cited = report?.citations?.find((c) => c.claim_id === claimId);
    if (cited && paperOf.has(cited.source_id)) return paperOf.get(cited.source_id) ?? null;
    return cited ? (view.sources[cited.source_id]?.domain ?? null) : null;
  };
  const preview = (claimId: string) => {
    const claim = view.claims[claimId];
    if (!claim) return null;
    const domain = sourceOf(claimId);
    const quote = claim.quote.length > 180 ? `${claim.quote.slice(0, 177)}...` : claim.quote;
    return `"${quote}"${domain ? ` (${domain})` : ""}`;
  };

  const download = () => {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([readableMarkdown(report.markdown)], { type: "text/markdown" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `sarvam-report-${report.run_id}-v${report.version}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const link = (tab: "evidence" | "conflicts" | "challenge", text: ReactNode) => (
    <a href={buildHash(report?.run_id ?? "", tab)} className="underline decoration-border-strong hover:text-brand">
      {text}
    </a>
  );
  const metaRows: [string, ReactNode][] = report
    ? [
        ["Mode", view.run?.mode === "REPLAY" ? "Replay of a recorded run" : "Live"],
        ["Run", <span key="run" className="mono">{report.run_id}</span>],
        ["Report version", String(report.version)],
        ["Started", view.run ? formatDateTime(view.run.started_at) : "unknown"],
        ["Sources", link("evidence", Object.keys(view.sources).length)],
        [termTitle("origin", 2), Object.keys(view.origins).length], // no list exists
        ["Verified statements", link("evidence", Object.keys(view.claims).length)],
        ["Statements rejected: quote not found", link("evidence", view.rejectedClaims.length)],
        ...(academic ? [] : ([["Disagreements, open of total", link("conflicts", `${openConflictCount(view)} of ${Object.keys(view.conflicts).length}`)]] as [string, ReactNode][])),
        ["Challenges", link("challenge", Object.keys(view.challenges).length)],
        ["Cost", formatRunCost(view.usage)],
        ["AI calls and tokens", `${view.usage.llm_calls ?? 0} calls, ${(view.usage.tokens ?? 0).toLocaleString()} tokens`],
      ]
    : [];

  const running = view.run?.status === "running" || view.run?.status === "queued";
  const verdict = <VerdictPanel onOpenSlot={onOpenSlot} onOpenConflicts={onOpenConflicts} />;

  if (!report) {
    if (state === "loading") return <SkeletonLines rows={8} label="Loading report..." />;
    if (state === "error") return <Banner tone="bad">Could not load the report: {err}</Banner>;
    const found = Object.values(view.claims)
      .slice(-LATEST)
      .reverse()
      .map((c) => ({ id: c.id, text: c.text }));
    return (
      <div className="flex flex-col gap-10">
        {running ? (
          <RunProgress
            current={view.phase}
            now={view.nowReason || "Waiting for the first step..."}
            live
            usage={view.usage}
            budget={view.run?.budget}
            onOpenMeter={onOpenMeter}
            found={found}
            onOpenStatement={(id) => ev.open([id])}
          />
        ) : (
          <EmptyState
            icon="AlignLeft"
            title="This run has no written answer"
            why="It ended before the report was written. What it collected is on the Coverage and Evidence tabs."
          />
        )}
        <div className="max-w-xl">{verdict}</div>
      </div>
    );
  }

  const chip = view.stop ? finalStateChip(view.stop.state) : null;
  return (
    <div className="@container">
      {running || view.growth ? (
        <div className="no-print mb-8">
          {running ? (
            <Banner tone="info" icon="LoaderCircle">
              <p className="font-semibold">Added papers are being read. Until they are done, this is the earlier version.</p>
              <p className="mt-1 text-sm">{view.nowReason}</p>
            </Banner>
          ) : (
            <GrowthResult />
          )}
        </div>
      ) : null}
      <div className="grid gap-x-12 gap-y-12 @4xl:grid-cols-[minmax(0,1fr)_17rem] @6xl:grid-cols-[11rem_minmax(0,1fr)_18rem]">
        <div className="no-print hidden @6xl:block">
          <div className="sticky top-32 max-h-[calc(100dvh-9rem)] overflow-y-auto">
            <ReportContents headings={headings} sources={!academic} />
          </div>
        </div>

        <div className="print-area min-w-0 @6xl:mx-auto">
          <p className="hidden pb-4 text-2xl font-bold print:block">{view.run?.question}</p>
          <article className="report">
            {chip ? (
              <p className={`mb-6 flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold print:flex @4xl:hidden ${TONE_TEXT[chip.tone]}`}>
                <Icon name={chip.icon} size={18} className="shrink-0" aria-hidden />
                {chip.label}
                <a href="#verdict" onClick={onAnchorClick("verdict")} className="no-print text-sm font-normal text-text-muted underline">
                  Why, and what is missing
                </a>
              </p>
            ) : null}
            {unresolved.length > 0 ? (
              <div className="mb-6">
                <Banner tone="warn">
                  {unresolved.length} unresolved citation(s): {unresolved.join(", ")}
                </Banner>
              </div>
            ) : null}
            <ReportBody
              nodes={nodes}
              resolvable={resolvable}
              onCite={(id) => ev.open([id])}
              onOpen={ev.open}
              preview={preview}
              sourceOf={sourceOf}
            />
          </article>
          <div className="max-w-[78ch]">
            {academic ? null : <SourcesCited cited={report.citations ?? []} onOpenClaim={(id) => ev.open([id])} />}
            <div className="no-print">
              {dropped.length > 0 ? (
                <details className="disclosure border-b border-border-hairline py-3">
                  <summary className="text-base font-semibold text-text">Left out by the final check ({dropped.length})</summary>
                  <div className="pl-4 pt-2 text-sm">
                    <p className="text-text-muted">These sentences had no stored statement behind them, so they were left out of the report.</p>
                    <ul className="mt-2 list-disc space-y-1.5 pl-4">
                      {dropped.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                </details>
              ) : null}
              <RunMetadata rows={metaRows} />
            </div>
          </div>
        </div>

        <aside id="verdict" aria-label="How far the evidence goes" className="no-print scroll-mt-32">
          <div className="@4xl:sticky @4xl:top-32 @4xl:max-h-[calc(100dvh-9rem)] @4xl:overflow-y-auto">
            {verdict}
            <div className="mt-6 flex flex-wrap gap-2 border-t border-border-hairline pt-6">
              <Button size="sm" icon={<Icon name="Download" size={14} aria-hidden />} onClick={() => window.print()}>
                Save as PDF
              </Button>
              {academic ? (
                <Button size="sm" icon={<Icon name="Download" size={14} aria-hidden />} onClick={() => downloadReviewFile("review.zip")}>
                  All files (ZIP)
                </Button>
              ) : (
                <Button size="sm" icon={<Icon name="FileText" size={14} aria-hidden />} onClick={download}>
                  Download Markdown
                </Button>
              )}
            </div>
            {academic ? (
              <div className="mt-5 text-sm">
                <h3 className="font-semibold">Research files</h3>
                <ul className="mt-1.5 flex flex-col">
                  {REVIEW_FILES.map((f) => (
                    <li key={f.name}>
                      <button
                        type="button"
                        className="py-1 text-left underline decoration-border-strong hover:text-brand pointer-coarse:min-h-11"
                        onClick={() => downloadReviewFile(f.name)}
                      >
                        {f.label}
                      </button>
                    </li>
                  ))}
                </ul>
                {fileError ? (
                  <p role="alert" className="mt-2 font-semibold text-bad-fg">
                    {fileError}
                  </p>
                ) : null}
              </div>
            ) : null}
          </div>
        </aside>
      </div>
    </div>
  );
}
