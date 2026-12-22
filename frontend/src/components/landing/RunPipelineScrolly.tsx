import { useEffect, useRef, useState } from "react";

export interface PipelineStep {
  id: string;
  num: number;
  title: string;
  body: string;
  detail: string;
  tag: string;
}

export const PIPELINE_STEPS: readonly PipelineStep[] = [
  {
    id: "plan",
    num: 1,
    title: "Plan",
    body: "Breaks your question into the sub-questions a defensible answer needs.",
    detail: "Deconstructs inquiry into falsifiable sub-hypotheses and geography constraints.",
    tag: "Decomposition",
  },
  {
    id: "sources",
    num: 2,
    title: "Find sources",
    body: "Searches the web and stores the pages it reads, so every later step points at the same text.",
    detail: "Freezes raw DOM snapshots into an immutable, hashed passage store.",
    tag: "Immutable Cache",
  },
  {
    id: "extract",
    num: 3,
    title: "Extract evidence",
    body: "Pulls candidate facts out of those stored passages, each with the quote it came from.",
    detail: "Extracts quantitative metrics tethered to character offset ranges.",
    tag: "Evidence Parser",
  },
  {
    id: "verify",
    num: 4,
    title: "Verify claims",
    body: "Rejects any claim whose quote is not word for word in the stored passage.",
    detail: "Algorithmic substring matching: zero tolerance for synthetic or paraphrased quotes.",
    tag: "Quote Guard",
  },
  {
    id: "independence",
    num: 5,
    title: "Check independence",
    body: "Groups sources that repeat each other, so ten copies of one report count as one. Surfaces numbers that conflict.",
    detail: "Syndicate collapsing: merges re-syndicated articles into single publisher origin nodes.",
    tag: "Origin Cluster",
  },
  {
    id: "challenge",
    num: 6,
    title: "Challenge",
    body: "Looks for evidence against its own findings and runs follow-up searches, for a bounded number of rounds.",
    detail: "Automated devil's advocate: queries explicitly for contradictory metrics.",
    tag: "Falsification",
  },
  {
    id: "stop",
    num: 7,
    title: "Decide to stop",
    body: "Code, not the model, checks coverage, open conflicts and challenge results. Then it writes the report or says what is missing.",
    detail: "Deterministic stop function: code checks completion criteria, not model self-assurance.",
    tag: "Stop Decision",
  },
];

function StepIllustration({ stepIndex }: { stepIndex: number }) {
  switch (stepIndex) {
    case 0: // Plan
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Surveyor Grid Lines */}
          <g stroke="var(--color-border-hairline)" strokeWidth="1" strokeDasharray="3 3">
            <line x1="20" y1="70" x2="440" y2="70" />
            <line x1="20" y1="140" x2="440" y2="140" />
            <line x1="20" y1="210" x2="440" y2="210" />
            <line x1="150" y1="20" x2="150" y2="260" />
            <line x1="300" y1="20" x2="300" y2="260" />
          </g>

          {/* Root Question Card */}
          <rect x="24" y="105" width="130" height="70" rx="8" fill="var(--color-surface)" stroke="var(--color-brand)" strokeWidth="1.5" />
          <text x="36" y="128" fontSize="10" fontWeight="700" fill="var(--color-brand)" fontFamily="var(--font-sans)">ROOT INQUIRY</text>
          <text x="36" y="146" fontSize="11" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">Wait Time Pilot</text>
          <text x="36" y="162" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">Multi-site study</text>

          {/* Connector Branch Lines */}
          <path d="M154 140 C210 140, 210 65, 260 65" stroke="var(--color-brand)" strokeWidth="1.75" />
          <path d="M154 140 C210 140, 210 140, 260 140" stroke="var(--color-brand)" strokeWidth="1.75" />
          <path d="M154 140 C210 140, 210 215, 260 215" stroke="var(--color-brand)" strokeWidth="1.75" />

          {/* Sub-hypothesis Cards */}
          <g transform="translate(260, 35)">
            <rect width="170" height="58" rx="6" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.25" />
            <circle cx="16" cy="20" r="4" fill="var(--color-brand)" />
            <text x="28" y="23" fontSize="11" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">Q1: Patient wait duration</text>
            <text x="28" y="42" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">Triage-to-bed delta</text>
          </g>

          <g transform="translate(260, 110)">
            <rect width="170" height="58" rx="6" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.25" />
            <circle cx="16" cy="20" r="4" fill="var(--color-brand)" />
            <text x="28" y="23" fontSize="11" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">Q2: Cost per facility</text>
            <text x="28" y="42" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">Capital & operating spend</text>
          </g>

          <g transform="translate(260, 185)">
            <rect width="170" height="58" rx="6" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.25" />
            <circle cx="16" cy="20" r="4" fill="var(--color-brand)" />
            <text x="28" y="23" fontSize="11" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">Q3: Staffing ratios</text>
            <text x="28" y="42" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">Nurse-to-patient count</text>
          </g>
        </svg>
      );

    case 1: // Find sources
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Radar Scanner Arc */}
          <circle cx="120" cy="140" r="100" stroke="var(--color-border-hairline)" strokeWidth="1" strokeDasharray="4 4" />
          <circle cx="120" cy="140" r="60" stroke="var(--color-brand)" strokeWidth="1" opacity="0.4" />
          <circle cx="120" cy="140" r="20" fill="var(--color-brand)" opacity="0.15" />
          <circle cx="120" cy="140" r="4" fill="var(--color-brand)" />
          <line x1="120" y1="140" x2="200" y2="80" stroke="var(--color-brand)" strokeWidth="1.5" />

          <text x="40" y="255" fontSize="11" fontWeight="600" fill="var(--color-brand)" fontFamily="var(--font-mono)">
            WEB CRAWL RADAR · ACTIVE
          </text>

          {/* Stored Passage Repository Vault */}
          <g transform="translate(250, 40)">
            <rect width="190" height="200" rx="8" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.5" />
            <path d="M0 36 H190" stroke="var(--color-border-hairline)" strokeWidth="1" />
            <text x="14" y="24" fontSize="10" fontWeight="700" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">
              IMMUTABLE PASSAGE STORE
            </text>

            {/* Passage Items */}
            <g transform="translate(12, 48)">
              <rect width="166" height="40" rx="4" fill="var(--color-surface-2)" stroke="var(--color-brand)" strokeWidth="1" />
              <text x="10" y="18" fontSize="10" fontWeight="700" fill="var(--color-brand)" fontFamily="var(--font-mono)">P-014 · SHA-256</text>
              <text x="10" y="32" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">health-audit.gov/q1.pdf</text>
            </g>

            <g transform="translate(12, 96)">
              <rect width="166" height="40" rx="4" fill="var(--color-surface-2)" stroke="var(--color-border-hairline)" strokeWidth="1" />
              <text x="10" y="18" fontSize="10" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-mono)">P-022 · SHA-256</text>
              <text x="10" y="32" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">clinical-trials.org/742</text>
            </g>

            <g transform="translate(12, 144)">
              <rect width="166" height="40" rx="4" fill="var(--color-surface-2)" stroke="var(--color-border-hairline)" strokeWidth="1" />
              <text x="10" y="18" fontSize="10" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-mono)">P-089 · SHA-256</text>
              <text x="10" y="32" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">state-budget.gov/rep18</text>
            </g>
          </g>
        </svg>
      );

    case 2: // Extract evidence
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Raw Text Page */}
          <rect x="30" y="30" width="200" height="220" rx="8" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.5" />
          <text x="44" y="55" fontSize="11" fontWeight="700" fill="var(--color-text-muted)" fontFamily="var(--font-mono)">PASSAGE P-014</text>
          
          <line x1="44" y1="75" x2="210" y2="75" stroke="var(--color-border-hairline)" strokeWidth="4" strokeLinecap="round" />
          <line x1="44" y1="95" x2="190" y2="95" stroke="var(--color-border-hairline)" strokeWidth="4" strokeLinecap="round" />
          
          {/* Highlighted Extract Zone */}
          <rect x="42" y="112" width="176" height="32" rx="4" fill="var(--color-brand)" fillOpacity="0.15" stroke="var(--color-brand)" strokeWidth="1" />
          <text x="48" y="132" fontSize="11" fontWeight="600" fill="var(--color-brand)" fontFamily="var(--font-sans)">&ldquo;a reduction of 18%&rdquo;</text>
          
          <line x1="44" y1="165" x2="200" y2="165" stroke="var(--color-border-hairline)" strokeWidth="4" strokeLinecap="round" />
          <line x1="44" y1="185" x2="170" y2="185" stroke="var(--color-border-hairline)" strokeWidth="4" strokeLinecap="round" />
          <line x1="44" y1="205" x2="195" y2="205" stroke="var(--color-border-hairline)" strokeWidth="4" strokeLinecap="round" />

          {/* Caliper Extraction Needle */}
          <path d="M220 128 L270 128" stroke="var(--color-brand)" strokeWidth="2" strokeDasharray="4 2" />
          <polygon points="270,124 278,128 270,132" fill="var(--color-brand)" />

          {/* Extracted Token Cards */}
          <g transform="translate(280, 50)">
            <rect width="150" height="70" rx="6" fill="var(--color-surface)" stroke="var(--color-brand)" strokeWidth="1.5" />
            <text x="14" y="24" fontSize="10" fontWeight="700" fill="var(--color-brand)" fontFamily="var(--font-sans)">CANDIDATE METRIC</text>
            <text x="14" y="44" fontSize="15" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-sans)">18% decrease</text>
            <text x="14" y="60" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-mono)">byte_off: 1420-1438</text>
          </g>

          <g transform="translate(280, 140)">
            <rect width="150" height="70" rx="6" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.25" />
            <text x="14" y="24" fontSize="10" fontWeight="700" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">SAMPLE SIZE</text>
            <text x="14" y="44" fontSize="15" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-sans)">6 hospital sites</text>
            <text x="14" y="60" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-mono)">byte_off: 1490-1506</text>
          </g>
        </svg>
      );

    case 3: // Verify claims (Quote guard)
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Candidate Stream on Left */}
          <g transform="translate(30, 45)">
            <rect width="160" height="75" rx="6" fill="var(--color-surface)" stroke="var(--color-ok-border)" strokeWidth="1.25" />
            <text x="12" y="22" fontSize="9" fontWeight="700" fill="var(--color-ok-fg)" fontFamily="var(--font-mono)">CLAIM CANDIDATE A</text>
            <text x="12" y="42" fontSize="11" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">&ldquo;reduction of 18%&rdquo;</text>
            <text x="12" y="62" fontSize="9" fill="var(--color-ok-fg)" fontFamily="var(--font-sans)">Found in P-014 byte range</text>
          </g>

          <g transform="translate(30, 155)">
            <rect width="160" height="75" rx="6" fill="var(--color-surface)" stroke="var(--color-bad-border)" strokeWidth="1.25" />
            <text x="12" y="22" fontSize="9" fontWeight="700" fill="var(--color-bad-fg)" fontFamily="var(--font-mono)">CLAIM CANDIDATE B</text>
            <text x="12" y="42" fontSize="11" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">&ldquo;around 20% savings&rdquo;</text>
            <text x="12" y="62" fontSize="9" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">No verbatim passage match</text>
          </g>

          {/* Central Quote Guard Gate */}
          <line x1="230" y1="20" x2="230" y2="260" stroke="var(--color-border-strong)" strokeWidth="2" strokeDasharray="6 4" />
          <circle cx="230" cy="82" r="18" fill="var(--color-ok-bg)" stroke="var(--color-ok-fg)" strokeWidth="1.5" />
          <text x="224" y="87" fontSize="14" fontWeight="bold" fill="var(--color-ok-fg)">✓</text>

          <circle cx="230" cy="192" r="18" fill="var(--color-bad-bg)" stroke="var(--color-bad-fg)" strokeWidth="1.5" />
          <text x="225" y="197" fontSize="14" fontWeight="bold" fill="var(--color-bad-fg)">✕</text>

          {/* Right Destination Outcomes */}
          <g transform="translate(270, 55)">
            <rect width="160" height="55" rx="6" fill="var(--color-ok-bg)" stroke="var(--color-ok-border)" strokeWidth="1.5" />
            <text x="12" y="24" fontSize="10" fontWeight="700" fill="var(--color-ok-fg)" fontFamily="var(--font-sans)">VERIFIED CLAIM RETAINED</text>
            <text x="12" y="42" fontSize="9" fill="var(--color-ok-fg)" fontFamily="var(--font-sans)">Admitted to evidence ledger</text>
          </g>

          <g transform="translate(270, 165)">
            <rect width="160" height="55" rx="6" fill="var(--color-bad-bg)" stroke="var(--color-bad-border)" strokeWidth="1.5" />
            <text x="12" y="24" fontSize="10" fontWeight="700" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">REJECTED BY CODE</text>
            <text x="12" y="42" fontSize="9" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">Purged: Zero synthetic claims</text>
          </g>
        </svg>
      );

    case 4: // Check independence
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Multiple syndicated articles on left */}
          <g transform="translate(30, 30)">
            <rect width="160" height="34" rx="4" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1" />
            <text x="10" y="22" fontSize="9" fill="var(--color-text)" fontFamily="var(--font-sans)">News wire A: 18% wait drop</text>
          </g>
          <g transform="translate(30, 75)">
            <rect width="160" height="34" rx="4" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1" />
            <text x="10" y="22" fontSize="9" fill="var(--color-text)" fontFamily="var(--font-sans)">Republisher B: 18% wait drop</text>
          </g>
          <g transform="translate(30, 120)">
            <rect width="160" height="34" rx="4" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1" />
            <text x="10" y="22" fontSize="9" fill="var(--color-text)" fontFamily="var(--font-sans)">Health Blog C: 18% wait drop</text>
          </g>

          {/* Mathematical Collapse Bracket */}
          <path d="M198 47 H220 C230 47, 230 92, 240 92 C230 92, 230 137, 220 137 H198" stroke="var(--color-brand)" strokeWidth="1.5" fill="none" />
          <text x="246" y="96" fontSize="12" fontWeight="700" fill="var(--color-brand)" fontFamily="var(--font-sans)">→</text>

          {/* Single Collapsed Origin Node */}
          <g transform="translate(265, 55)">
            <rect width="165" height="75" rx="6" fill="var(--color-surface)" stroke="var(--color-brand)" strokeWidth="1.5" />
            <text x="12" y="22" fontSize="9" fontWeight="700" fill="var(--color-brand)" fontFamily="var(--font-mono)">INDEPENDENT ORIGIN 01</text>
            <text x="12" y="42" fontSize="11" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-sans)">Single Primary Audit</text>
            <text x="12" y="60" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">3 copies count as 1 source</text>
          </g>

          {/* Conflict Detector Indicator at Bottom */}
          <g transform="translate(30, 180)">
            <rect width="400" height="70" rx="8" fill="var(--color-surface-2)" stroke="var(--color-border-hairline)" strokeWidth="1.25" />
            <text x="16" y="26" fontSize="10" fontWeight="700" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">
              NUMERIC CONFLICT SURFACE DETECTOR
            </text>
            <text x="16" y="48" fontSize="12" fontWeight="600" fill="var(--color-text)" fontFamily="var(--font-sans)">
              Site count discrepancy: Source A states &ldquo;6 sites&rdquo; vs Source C states &ldquo;8 sites&rdquo;
            </text>
          </g>
        </svg>
      );

    case 5: // Challenge (Falsification)
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Working Hypothesis in Center */}
          <rect x="150" y="90" width="160" height="85" rx="8" fill="var(--color-surface)" stroke="var(--color-brand)" strokeWidth="2" />
          <text x="166" y="115" fontSize="10" fontWeight="700" fill="var(--color-brand)" fontFamily="var(--font-sans)">WORKING HYPOTHESIS</text>
          <text x="166" y="136" fontSize="12" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-sans)">Wait times fell 18%</text>
          <text x="166" y="156" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">Across 6 initial sites</text>

          {/* Adversarial Probe Vectors */}
          <g>
            <line x1="50" y1="50" x2="142" y2="105" stroke="var(--color-bad-fg)" strokeWidth="1.75" strokeDasharray="4 2" />
            <circle cx="50" cy="50" r="5" fill="var(--color-bad-fg)" />
            <text x="30" y="35" fontSize="9" fontWeight="600" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">Probe 1: Seasonality skew?</text>
          </g>

          <g>
            <line x1="50" y1="210" x2="142" y2="155" stroke="var(--color-bad-fg)" strokeWidth="1.75" strokeDasharray="4 2" />
            <circle cx="50" cy="210" r="5" fill="var(--color-bad-fg)" />
            <text x="30" y="235" fontSize="9" fontWeight="600" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">Probe 2: Measurement change?</text>
          </g>

          <g>
            <line x1="410" y1="132" x2="318" y2="132" stroke="var(--color-bad-fg)" strokeWidth="1.75" strokeDasharray="4 2" />
            <circle cx="410" cy="132" r="5" fill="var(--color-bad-fg)" />
            <text x="310" y="170" fontSize="9" fontWeight="600" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">Probe 3: Contradictory reports?</text>
          </g>
        </svg>
      );

    case 6: // Decide to stop
    default:
      return (
        <svg viewBox="0 0 460 280" className="w-full h-auto text-text" fill="none">
          {/* Logic Engine Header */}
          <rect x="25" y="25" width="410" height="230" rx="10" fill="var(--color-surface)" stroke="var(--color-border-hairline)" strokeWidth="1.5" />
          <path d="M25 65 H435" stroke="var(--color-border-hairline)" strokeWidth="1" />
          <text x="45" y="50" fontSize="11" fontWeight="700" fill="var(--color-text)" fontFamily="var(--font-mono)">
            DETERMINISTIC STOP POLICY FUNCTION · CODE-CONTROLLED
          </text>

          {/* Condition Matrix */}
          <g transform="translate(45, 80)">
            <rect width="160" height="36" rx="4" fill="var(--color-ok-bg)" stroke="var(--color-ok-border)" strokeWidth="1" />
            <text x="12" y="22" fontSize="10" fontWeight="600" fill="var(--color-ok-fg)" fontFamily="var(--font-sans)">✓ Coverage: Sufficient</text>
          </g>

          <g transform="translate(45, 125)">
            <rect width="160" height="36" rx="4" fill="var(--color-bad-bg)" stroke="var(--color-bad-border)" strokeWidth="1" />
            <text x="12" y="22" fontSize="10" fontWeight="600" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">✕ Conflict: 2 Divergent counts</text>
          </g>

          <g transform="translate(45, 170)">
            <rect width="160" height="36" rx="4" fill="var(--color-ok-bg)" stroke="var(--color-ok-border)" strokeWidth="1" />
            <text x="12" y="22" fontSize="10" fontWeight="600" fill="var(--color-ok-fg)" fontFamily="var(--font-sans)">✓ Challenge: 0 Unresolved</text>
          </g>

          {/* Logic Evaluation Arrow */}
          <path d="M215 143 H245" stroke="var(--color-bad-fg)" strokeWidth="2" markerEnd="url(#arrow)" />

          {/* Terminal Output Verdict */}
          <g transform="translate(255, 95)">
            <rect width="160" height="96" rx="6" fill="var(--color-bad-bg)" stroke="var(--color-bad-border)" strokeWidth="1.5" />
            <text x="14" y="26" fontSize="9" fontWeight="700" fill="var(--color-bad-fg)" fontFamily="var(--font-mono)">OUTPUT VERDICT</text>
            <text x="14" y="46" fontSize="12" fontWeight="700" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">STOP: INSUFFICIENT</text>
            <text x="14" y="66" fontSize="9" fill="var(--color-text)" fontFamily="var(--font-sans)">Refuses to hallucinate.</text>
            <text x="14" y="80" fontSize="9" fill="var(--color-text-muted)" fontFamily="var(--font-sans)">Names the exact gaps.</text>
          </g>
        </svg>
      );
  }
}

export function RunPipelineScrolly() {
  const [activeStep, setActiveStep] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const currentStep = PIPELINE_STEPS[activeStep] ?? (PIPELINE_STEPS[0] as PipelineStep);

  // IntersectionObserver to advance step as user scrolls past step items
  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const idx = Number(entry.target.getAttribute("data-step-index"));
            if (!isNaN(idx)) {
              setActiveStep(idx);
            }
          }
        });
      },
      { threshold: 0.5, rootMargin: "-10% 0px -10% 0px" },
    );

    const stepElements = el.querySelectorAll("[data-step-index]");
    stepElements.forEach((s) => observer.observe(s));

    return () => observer.disconnect();
  }, []);

  return (
    <div ref={containerRef} className="w-full space-y-8">
      {/* Interactive Step Navigator Bar */}
      <div className="flex items-center justify-between border-b border-border-hairline pb-4 overflow-x-auto">
        <div className="flex items-center gap-1.5 sm:gap-2">
          {PIPELINE_STEPS.map((step, idx) => (
            <button
              key={step.id}
              type="button"
              onClick={() => setActiveStep(idx)}
              className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm font-semibold cursor-pointer transition-colors ${
                activeStep === idx
                  ? "bg-brand text-on-brand"
                  : "bg-surface-2 text-text-muted hover:text-text hover:bg-surface"
              }`}
              aria-label={`Jump to step ${idx + 1}: ${step.title}`}
            >
              <span>{idx + 1}.</span>
              <span className="hidden sm:inline">{step.title}</span>
            </button>
          ))}
        </div>
        <span className="text-sm font-mono font-semibold text-text-muted shrink-0 pl-2">
          Step {activeStep + 1} of 7
        </span>
      </div>

      {/* Main Split Layout: Technical Telemetry Illustration + Step Walkthrough */}
      <div className="grid gap-8 lg:grid-cols-[1.3fr_1fr] items-start">
        {/* Dynamic Telemetry Blueprint Canvas */}
        <div className="rounded-xl border border-border-hairline bg-surface p-4 sm:p-6 shadow-xs">
          <div className="flex items-center justify-between border-b border-border-hairline pb-3">
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-brand animate-pulse" />
              <span className="font-mono text-sm font-bold uppercase tracking-wider text-text">
                Phase {activeStep + 1} Telemetry · {currentStep.tag}
              </span>
            </div>
            <span className="rounded bg-surface-2 px-2 py-0.5 font-mono text-sm text-text-muted">
              SVG Schematic
            </span>
          </div>

          <div className="mt-4 flex items-center justify-center min-h-[290px] rounded-lg bg-surface-2/40 p-2">
            <StepIllustration stepIndex={activeStep} />
          </div>

          <p className="mt-3 text-center text-sm text-text-muted font-sans">
            Illustrative: {currentStep.detail}
          </p>
        </div>

        {/* Narrative Step List (Clickable & Scroll-Reactive) */}
        <div className="space-y-3">
          {PIPELINE_STEPS.map((step, idx) => {
            const isActive = activeStep === idx;
            return (
              <div
                key={step.id}
                data-step-index={idx}
                onClick={() => setActiveStep(idx)}
                className={`rounded-lg border p-4 transition-all cursor-pointer ${
                  isActive
                    ? "border-brand bg-brand/5 shadow-xs"
                    : "border-border-hairline bg-surface hover:bg-surface-2/60"
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <span
                      className={`flex h-6 w-6 items-center justify-center rounded-full text-sm font-bold ${
                        isActive
                          ? "bg-brand text-on-brand"
                          : "bg-surface-2 text-text-muted"
                      }`}
                    >
                      {step.num}
                    </span>
                    <h3
                      className={`font-heading text-base font-bold ${
                        isActive ? "text-brand" : "text-text"
                      }`}
                    >
                      {step.title}
                    </h3>
                  </div>
                  {isActive && (
                    <span className="rounded bg-brand/10 px-2 py-0.5 text-sm font-bold uppercase tracking-wide text-brand">
                      Active
                    </span>
                  )}
                </div>
                <p className="mt-2 text-sm leading-relaxed text-text-muted pl-9">
                  {step.body}
                </p>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
