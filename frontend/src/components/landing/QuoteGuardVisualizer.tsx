import { useState } from "react";
import { Icon } from "../ui/Icon";

interface ComparisonCase {
  id: string;
  label: string;
  aiPrompt: string;
  aiOutput: string;
  aiIssue: string;
  passageId: string;
  passageSource: string;
  passageTextPrefix: string;
  verbatimQuote: string;
  passageTextSuffix: string;
  verifiedClaim: string;
  byteRange: string;
  sourcesCount: number;
}

const CASES: readonly ComparisonCase[] = [
  {
    id: "wait-times",
    label: "Wait Time Metric",
    aiPrompt: "Did the pilot program reduce patient wait times?",
    aiOutput: "The pilot reduced wait times by about 20%, according to recent studies.",
    aiIssue: "Hallucinated percentage and unlinked 'studies'. No traceable byte origin.",
    passageId: "P-014",
    passageSource: "Regional Health Authority Q1 Clinical Audit (Table 4.2)",
    passageTextPrefix: "Across participating clinical facilities, average wait time fell from 50 to 41 minutes, ",
    verbatimQuote: "a reduction of 18%",
    passageTextSuffix: ", measured over the first quarter following triage automation.",
    verifiedClaim: "Average wait time fell 18% across six sites.",
    byteRange: "Bytes 1,420 – 1,438",
    sourcesCount: 2,
  },
  {
    id: "cost-per-bed",
    label: "Cost Per Facility",
    aiPrompt: "What was the capital expenditure per hospital site?",
    aiOutput: "Implementation costs were approximately $1.2M per hospital, saving $400k annually.",
    aiIssue: "Averaged disparate figures. Fails to note cost variance across urban and rural sites.",
    passageId: "P-089",
    passageSource: "State Budgetary Oversight Committee Review (Page 18)",
    passageTextPrefix: "Capital outlays were capped at ",
    verbatimQuote: "$1.45M for tertiary centres and $820k for community clinics",
    passageTextSuffix: "; annual operational savings remain unverified due to staggered rollout.",
    verifiedClaim: "Capital outlay varied by tier ($1.45M tertiary vs $820k community); operational savings unverified.",
    byteRange: "Bytes 8,112 – 8,178",
    sourcesCount: 3,
  },
];

const DEFAULT_CASE: ComparisonCase = CASES[0] as ComparisonCase;

export function QuoteGuardVisualizer() {
  const [selectedCaseId, setSelectedCaseId] = useState(DEFAULT_CASE.id);
  const activeCase: ComparisonCase = CASES.find((c) => c.id === selectedCaseId) ?? DEFAULT_CASE;

  return (
    <div className="w-full space-y-6">
      {/* Case Selector Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-hairline pb-4">
        <div className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-text-muted">
          <Icon name="ShieldCheck" size={16} className="text-brand" aria-hidden />
          <span>Interactive Quote Guard Comparator</span>
        </div>
        <div className="flex rounded-lg border border-border-hairline bg-surface-2 p-1 text-sm font-semibold">
          {CASES.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setSelectedCaseId(c.id)}
              className={`rounded-md px-3 py-1.5 transition-colors cursor-pointer ${
                c.id === activeCase.id
                  ? "bg-surface text-text shadow-xs"
                  : "text-text-muted hover:text-text"
              }`}
            >
              {c.label}
            </button>
          ))}
        </div>
      </div>

      {/* Side-by-Side Comparison Grid */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* LEFT: Standard LLM Hallucination */}
        <div className="flex flex-col justify-between rounded-xl border border-bad-border bg-bad-bg/25 p-5 sm:p-6 transition-all">
          <div>
            <div className="flex items-center justify-between border-b border-bad-border/40 pb-3">
              <span className="inline-flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider text-bad-fg">
                <Icon name="XOctagon" size={16} aria-hidden />
                Standard LLM Generation
              </span>
              <span className="rounded-sm border border-bad-border bg-bad-bg px-2 py-0.5 text-sm font-semibold text-bad-fg">
                Unanchored Model Text
              </span>
            </div>

            <div className="mt-4">
              <p className="text-sm font-semibold text-text-muted">Prompt Inquiry</p>
              <p className="mt-1 text-sm italic text-text-muted">&ldquo;{activeCase.aiPrompt}&rdquo;</p>
            </div>

            {/* Simulated Generative Output with Warning Wireframe */}
            <div className="relative mt-4 rounded-lg border border-dashed border-bad-border bg-surface p-4">
              <div className="absolute top-2 right-2 flex items-center gap-1 text-sm font-mono text-bad-fg">
                <span className="h-1.5 w-1.5 rounded-full bg-bad-fg animate-ping" />
                <span>NO BYTE PROOF</span>
              </div>
              <p className="pr-16 text-sm font-medium leading-relaxed text-text">
                &ldquo;{activeCase.aiOutput}&rdquo;
              </p>
              <div className="mt-3 flex items-center gap-2 border-t border-border-hairline pt-2 text-sm text-text-muted">
                <span className="text-bad-fg font-semibold">Citation:</span>
                <span className="line-through">https://example-health-studies.org/...</span>
                <span className="text-bad-fg">(Untracked URL)</span>
              </div>
            </div>
          </div>

          <div className="mt-5 rounded-md border border-bad-border/60 bg-surface/80 p-3 text-sm leading-relaxed text-bad-fg">
            <span className="font-bold">Failure mode: </span>
            {activeCase.aiIssue}
          </div>
        </div>

        {/* RIGHT: Sarvam Quote Guard with Substring Match */}
        <div className="flex flex-col justify-between rounded-xl border border-border-hairline bg-surface p-5 sm:p-6 shadow-xs transition-all">
          <div>
            <div className="flex items-center justify-between border-b border-border-hairline pb-3">
              <span className="inline-flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider text-brand">
                <Icon name="ShieldCheck" size={16} aria-hidden />
                Sarvam Verbatim Quote Guard
              </span>
              <span className="rounded-sm border border-ok-border bg-ok-bg px-2 py-0.5 text-sm font-semibold text-ok-fg">
                Byte-Level Verifiable
              </span>
            </div>

            {/* Stored Passage Source */}
            <div className="mt-4">
              <div className="flex items-center justify-between text-sm">
                <span className="font-semibold text-text-muted">
                  Stored Passage <code className="rounded bg-surface-2 px-1.5 py-0.5 text-brand font-mono font-bold">{activeCase.passageId}</code>
                </span>
                <span className="text-sm font-mono text-text-muted">{activeCase.byteRange}</span>
              </div>
              <p className="mt-0.5 text-sm font-medium text-text-muted">{activeCase.passageSource}</p>
            </div>

            {/* Passage Text with Highlight */}
            <div className="relative mt-3 rounded-lg border border-border-hairline bg-surface-2/60 p-4 font-serif text-sm leading-relaxed text-text">
              <span>{activeCase.passageTextPrefix}</span>
              <mark className="rounded bg-brand/15 px-1 py-0.5 font-sans font-semibold text-text underline decoration-brand decoration-2 underline-offset-4">
                {activeCase.verbatimQuote}
              </mark>
              <span>{activeCase.passageTextSuffix}</span>
            </div>

            {/* Tether Vector Graphic Linking Passage to Verified Claim */}
            <div className="flex items-center justify-center py-2 text-brand">
              <svg className="h-6 w-full text-brand" viewBox="0 0 200 24" fill="none" preserveAspectRatio="none">
                <path
                  d="M100 0 V14 M100 14 L95 10 M100 14 L105 10"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
              </svg>
            </div>

            {/* Verified Defensible Claim */}
            <div className="rounded-lg border border-brand/40 bg-brand/5 p-4">
              <div className="flex items-center justify-between">
                <span className="text-sm font-bold uppercase tracking-wide text-brand">Defensible Claim</span>
                <span className="text-sm font-semibold text-ok-fg">
                  Supported by {activeCase.sourcesCount} independent sources
                </span>
              </div>
              <p className="mt-1 text-sm font-semibold text-text">
                &ldquo;{activeCase.verifiedClaim}&rdquo;
              </p>
            </div>
          </div>

          <div className="mt-5 flex items-center justify-between border-t border-border-hairline pt-3 text-sm text-text-muted">
            <span className="inline-flex items-center gap-1.5 font-medium text-ok-fg">
              <Icon name="Check" size={14} aria-hidden />
              Quote matched verbatim in stored cache
            </span>
            <span className="font-mono text-sm">SHA256: 7f3a9...b14</span>
          </div>
        </div>
      </div>
    </div>
  );
}
