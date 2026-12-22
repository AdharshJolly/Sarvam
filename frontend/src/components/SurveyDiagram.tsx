import { useEffect, useId, useRef, useState } from "react";

export type SurveyState = "fix" | "miss";

type Pt = readonly [number, number];

interface Bearing {
  id: string;
  label: string;
  from: Pt;
  labelAt: Pt;
  anchor: "start" | "end" | "middle";
  fixTo: Pt;
  missTo: Pt;
}

const BEARINGS: readonly Bearing[] = [
  { id: "a", label: "Source A", from: [36, 318], labelAt: [36, 346], anchor: "start", fixTo: [318, 168], missTo: [296, 196] },
  { id: "b", label: "Source B", from: [52, 56], labelAt: [52, 40], anchor: "start", fixTo: [318, 168], missTo: [338, 132] },
  { id: "c", label: "Source C", from: [372, 352], labelAt: [372, 376], anchor: "middle", fixTo: [318, 168], missTo: [330, 214] },
];

/** Illustrative survey diagram: independent bearings either cross at one fix or leave an error triangle. */
export function SurveyDiagram({
  state,
  className,
  deferred = false,
}: {
  state: SurveyState;
  className?: string;
  /** Hold the draw-in until the diagram scrolls into view. */
  deferred?: boolean;
}) {
  const uid = useId();
  const ref = useRef<SVGSVGElement>(null);
  const [started, setStarted] = useState(!deferred);
  useEffect(() => {
    if (started) return;
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setStarted(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setStarted(true);
          io.disconnect();
        }
      },
      { threshold: 0.4 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [started]);
  const titleId = `${uid}-t`;
  const fix = state === "fix";
  const bearings = fix ? BEARINGS : BEARINGS.slice(0, 2);
  const caption = fix
    ? "Illustrative: three independent sources agree on one point."
    : "Illustrative: two sources do not agree; no point is fixed.";

  return (
    <figure className={className}>
      <svg
        ref={ref}
        viewBox="0 0 440 400"
        role="img"
        aria-labelledby={titleId}
        className="survey-diagram h-auto w-full"
        data-state={state}
        data-started={started}
      >
        <title id={titleId}>{caption}</title>

        {/* field-sheet grid */}
        <g stroke="var(--color-border-hairline)" strokeWidth="1">
          {[80, 160, 240, 320].map((y) => (
            <line key={`h${y}`} x1="0" x2="440" y1={y} y2={y} />
          ))}
          {[80, 160, 240, 320, 400].map((x) => (
            <line key={`v${x}`} x1={x} x2={x} y1="0" y2="400" />
          ))}
        </g>

        {bearings.map((b, i) => {
          const to = fix ? b.fixTo : b.missTo;
          return (
            <g key={b.id}>
              <line
                className="survey-line"
                pathLength={1}
                style={{ animationDelay: `${i * 140}ms` }}
                x1={b.from[0]}
                y1={b.from[1]}
                x2={to[0]}
                y2={to[1]}
                stroke="var(--color-text)"
                strokeWidth="1.75"
                strokeLinecap="round"
              />
              <circle cx={b.from[0]} cy={b.from[1]} r="5" fill="var(--color-surface)" stroke="var(--color-text)" strokeWidth="1.75" />
              <text
                x={b.labelAt[0]}
                y={b.labelAt[1]}
                textAnchor={b.anchor}
                fontSize="13"
                fill="var(--color-text-muted)"
                fontFamily="var(--font-sans)"
              >
                {b.label}
              </text>
            </g>
          );
        })}

        {fix ? (
          <g className="survey-fix">
            <circle cx="318" cy="168" r="13" fill="none" stroke="var(--color-brand)" strokeWidth="2" />
            <circle cx="318" cy="168" r="4.5" fill="var(--color-brand)" />
            <text x="338" y="154" fontSize="14" fontWeight="600" fill="var(--color-brand)" fontFamily="var(--font-sans)">
              Fix
            </text>
          </g>
        ) : (
          <g className="survey-fix">
            <line
              x1="296"
              y1="196"
              x2="338"
              y2="132"
              fill="none"
              stroke="var(--color-bad-fg)"
              strokeWidth="1.75"
              strokeDasharray="5 4"
            />
            <text x="352" y="176" fontSize="14" fontWeight="600" fill="var(--color-bad-fg)" fontFamily="var(--font-sans)">
              No fix
            </text>
          </g>
        )}
      </svg>
      <figcaption className="mt-3 text-sm text-text-muted">{caption}</figcaption>
    </figure>
  );
}
