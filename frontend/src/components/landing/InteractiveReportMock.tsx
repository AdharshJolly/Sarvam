import { useState } from "react";
import { Icon } from "../ui/Icon";

const COVERAGE = [
  { topic: "Wait time", state: "Answered", sources: 2, detail: "Confirmed by clinical audit & state records." },
  { topic: "Cost per site", state: "Thin", sources: 1, detail: "Single unaudited press release; unverified." },
  { topic: "Staffing", state: "No evidence", sources: 0, detail: "Zero public documents disclose shift headcounts." },
] as const;

type FocusMode = "all" | "quote" | "coverage" | "conflict";

export function InteractiveReportMock() {
  const [focus, setFocus] = useState<FocusMode>("all");

  return (
    <figure className="rounded-xl border border-border-hairline bg-surface shadow-xs transition-all">
      {/* Interactive Inspector Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-hairline bg-surface-2/60 px-4 py-2.5 sm:px-6 text-sm">
        <div className="flex items-center gap-2 font-mono font-semibold text-text-muted text-sm">
          <Icon name="FileText" size={14} className="text-brand" aria-hidden />
          <span>RESEARCH BRIEF PREVIEW</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setFocus("all")}
            className={`rounded px-2.5 py-1 text-sm font-semibold cursor-pointer transition-colors ${
              focus === "all" ? "bg-surface text-text shadow-xs" : "text-text-muted hover:text-text"
            }`}
          >
            Full View
          </button>
          <button
            type="button"
            onClick={() => setFocus("quote")}
            className={`rounded px-2.5 py-1 text-sm font-semibold cursor-pointer transition-colors ${
              focus === "quote" ? "bg-brand/10 text-brand font-bold shadow-xs" : "text-text-muted hover:text-text"
            }`}
          >
            Quote Lens
          </button>
          <button
            type="button"
            onClick={() => setFocus("conflict")}
            className={`rounded px-2.5 py-1 text-sm font-semibold cursor-pointer transition-colors ${
              focus === "conflict" ? "bg-bad-bg text-bad-fg font-bold shadow-xs" : "text-text-muted hover:text-text"
            }`}
          >
            Conflict
          </button>
        </div>
      </div>

      {/* Inquiry Question Header */}
      <div className="border-b border-border-hairline px-5 py-4 sm:px-6">
        <p className="text-sm font-semibold uppercase tracking-wider text-text-muted">Question</p>
        <p className="font-heading text-lg font-bold text-text">Did the pilot reduce patient wait times?</p>
      </div>

      {/* Primary Defensible Claim Card */}
      <div
        className={`border-b border-border-hairline px-5 py-4 sm:px-6 transition-colors ${
          focus === "quote" ? "bg-brand/5 border-l-4 border-l-brand" : ""
        }`}
      >
        <div className="flex items-center justify-between">
          <p className="font-semibold text-text">Claim: Average wait time fell 18% across six sites.</p>
          {focus === "quote" && (
            <span className="rounded bg-brand px-2 py-0.5 text-sm font-bold text-on-brand">
              INSPECTED
            </span>
          )}
        </div>
        <p className="mt-1 text-sm font-semibold text-ok-fg">Supported by 2 independent sources</p>
        <blockquote className="mt-3 rounded-md bg-surface-2/60 p-3 text-sm leading-relaxed text-text-muted font-serif">
          &ldquo;…average wait time fell from 50 to 41 minutes,{" "}
          <mark className="rounded-sm bg-brand/20 px-1 font-sans font-semibold text-text underline decoration-brand decoration-2 underline-offset-4">
            a reduction of 18%
          </mark>
          , measured over the first quarter…&rdquo;
        </blockquote>
        <p className="mt-2 text-sm font-mono text-text-muted flex items-center gap-1.5">
          <Icon name="ShieldCheck" size={14} className="text-ok-fg" aria-hidden />
          <span>Quote found word for word in stored passage P-014.</span>
        </p>
      </div>

      {/* Coverage Matrix Mini-Visual */}
      <div
        className={`border-b border-border-hairline px-5 py-4 sm:px-6 transition-colors ${
          focus === "coverage" ? "bg-surface-2" : ""
        }`}
      >
        <div className="flex items-center justify-between">
          <p className="text-sm font-semibold text-text">Coverage</p>
          <span className="text-sm font-mono text-text-muted">3 topics investigated</span>
        </div>
        <ul className="mt-2 divide-y divide-border-hairline text-sm">
          {COVERAGE.map((c) => (
            <li key={c.topic} className="flex items-center justify-between py-2">
              <div className="flex items-center gap-2">
                <span
                  className={`h-2 w-2 rounded-full ${
                    c.state === "Answered"
                      ? "bg-ok-fg"
                      : c.state === "Thin"
                      ? "bg-warn-fg"
                      : "bg-bad-fg"
                  }`}
                />
                <span className="text-text font-medium">{c.topic}</span>
              </div>
              <div className="flex items-center gap-2">
                <span
                  className={`text-sm font-semibold ${
                    c.state === "No evidence"
                      ? "text-bad-fg"
                      : c.state === "Answered"
                      ? "text-ok-fg"
                      : "text-warn-fg"
                  }`}
                >
                  {c.state}
                </span>
                <span className="rounded bg-surface-2 px-1.5 py-0.5 text-sm font-mono text-text-muted">
                  {c.sources} src
                </span>
              </div>
            </li>
          ))}
        </ul>
      </div>

      {/* Conflict Surface Mini-Visual */}
      <div
        className={`px-5 py-4 sm:px-6 transition-colors ${
          focus === "conflict" ? "bg-bad-bg/30 border-l-4 border-l-bad-fg" : ""
        }`}
      >
        <div className="flex items-center justify-between">
          <p className="text-sm font-semibold text-text">Conflict: sites in the pilot</p>
          <span className="rounded bg-bad-bg px-2 py-0.5 text-sm font-bold text-bad-fg border border-bad-border">
            UNRESOLVED DISCREPANCY
          </span>
        </div>
        <dl className="mt-2 grid grid-cols-2 gap-4 text-sm">
          <div className="rounded-lg border border-border-hairline bg-surface p-2.5">
            <dt className="text-sm font-semibold text-text-muted">Source A</dt>
            <dd className="text-base font-bold text-text">6 sites</dd>
            <span className="text-sm text-text-muted">Hospital consortium</span>
          </div>
          <div className="rounded-lg border border-border-hairline bg-surface p-2.5">
            <dt className="text-sm font-semibold text-text-muted">Source C</dt>
            <dd className="text-base font-bold text-bad-fg">8 sites</dd>
            <span className="text-sm text-text-muted">Third-party news wire</span>
          </div>
        </dl>
        <p className="mt-2 text-sm text-text-muted">
          Sarvam lists both without guessing, prompting a targeted follow-up query.
        </p>
      </div>

      {/* Illustrative Label Caption */}
      <figcaption className="border-t border-border-hairline bg-surface-2/40 px-5 py-3 text-sm text-text-muted sm:px-6 flex items-center justify-between">
        <span>Illustrative report. The layout is real; the figures are made up.</span>
        <span className="font-mono text-sm">Audit Hash: #REP-8041</span>
      </figcaption>
    </figure>
  );
}
