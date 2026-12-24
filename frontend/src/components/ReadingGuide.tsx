import { READING_GUIDE } from "@contracts/glossary";

/** How to read the results, in plain sentences (contracts/glossary.py). */
export function ReadingGuide() {
  return (
    <details className="disclosure">
      <summary className="text-sm font-semibold text-text">How to read these results</summary>
      <ul className="mt-2 list-disc space-y-1.5 pl-4 text-sm text-text-muted">
        {READING_GUIDE.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </details>
  );
}
