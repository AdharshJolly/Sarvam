import { useState } from "react";
import { highlightRanges } from "../../lib/quote";
import { Icon } from "../ui/Icon";

const PASSAGE =
  "Across the six participating sites, average wait time fell from 50 to 41 minutes, a reduction of 18%, measured over the first quarter after the change.";

const TRIES = ["a reduction of 18%", "wait times fell by about a fifth", "fell from 50 to 41 minutes"];

const squash = (s: string) => s.replace(/\s+/g, " ").trim();

/** The rule itself, to try: a statement is kept only when its quote is in the stored passage word for word. */
export function QuoteCheck() {
  const [quote, setQuote] = useState(TRIES[0] ?? "");
  const q = squash(quote);
  const at = q ? PASSAGE.indexOf(q) : -1;
  const found = at >= 0;
  const hl = highlightRanges(PASSAGE, found ? at : null, found ? at + q.length : null, q);
  return (
    <div className="rounded-xl border border-border-hairline bg-surface p-5 sm:p-8">
      <p className="text-sm font-semibold">A stored passage</p>
      <p className="mt-2 font-display text-lg leading-relaxed sm:text-xl sm:leading-relaxed">
        {found
          ? hl.segments.map((s, i) =>
              s.mark ? (
                <mark key={i} className="bg-warn-bg px-0.5 text-text">
                  {s.text}
                </mark>
              ) : (
                <span key={i}>{s.text}</span>
              ),
            )
          : PASSAGE}
      </p>
      <label htmlFor="quote-try" className="mt-6 block text-sm font-semibold">
        The quote behind a claim
      </label>
      <input
        id="quote-try"
        value={quote}
        onChange={(e) => setQuote(e.target.value)}
        className="mt-1.5 h-11 w-full rounded-lg border border-border-strong bg-surface px-3 text-base focus-visible:border-brand focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-brand/20"
      />
      <p className="mt-2 text-sm text-text-muted">
        Edit it, or try:{" "}
        {TRIES.map((t, i) => (
          <span key={t}>
            {i > 0 ? ", " : ""}
            <button type="button" className="text-left text-text underline decoration-border-strong hover:text-brand" onClick={() => setQuote(t)}>
              {t}
            </button>
          </span>
        ))}
      </p>
      <p aria-live="polite" className={`mt-5 flex items-start gap-2 font-semibold ${found ? "text-ok-fg" : "text-bad-fg"}`}>
        <Icon name={found ? "CheckCircle" : "XOctagon"} size={20} className="mt-0.5 shrink-0" aria-hidden />
        {found ? "Kept. These exact words are on the page." : q ? "Rejected. These words are not on the page." : "Rejected. There is no quote."}
      </p>
    </div>
  );
}
