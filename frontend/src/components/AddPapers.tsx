import type { Paper } from "@contracts/types";
import { type FormEvent, useRef, useState } from "react";
import { MAX_ADDED, canGrow, fileProblem, growthMessage } from "../lib/grow";
import { parsePinned } from "../lib/pinned";
import { errorText, useSession } from "../state/useRunSession";
import { Banner } from "./ui/Banner";
import { Button } from "./ui/Button";
import { Icon } from "./ui/Icon";

/** Starts reading added papers and holds the reason when that is refused. */
export function useAddPapers() {
  const { view, addPapers, addPaperFile } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const attempt = async (work: () => Promise<void>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return {
    allowed: canGrow(view.run),
    busy,
    error,
    papers: (paperIds: string[], links: string[] = []) => attempt(() => addPapers({ paper_ids: paperIds, links })),
    file: (file: File, paperId?: string) => {
      const problem = fileProblem(file);
      if (problem) {
        setError(problem);
        return Promise.resolve(false);
      }
      return attempt(() => addPaperFile(file, paperId));
    },
  };
}

export type Adding = ReturnType<typeof useAddPapers>;

/** A button that opens the file picker and hands over one PDF. */
export function PdfButton({ label, disabled, onFile }: { label: string; disabled: boolean; onFile: (f: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) onFile(f);
        }}
      />
      <Button size="sm" disabled={disabled} icon={<Icon name="FileText" size={14} aria-hidden />} onClick={() => input.current?.click()}>
        {label}
      </Button>
    </>
  );
}

/** What came of the papers added last, with a way to finish them when the model failed. */
export function GrowthResult({ onRetry, busy }: { onRetry?: () => void; busy?: boolean }) {
  const { view } = useSession();
  const g = view.growth;
  if (!g || view.run?.status !== "completed") return null;
  const m = growthMessage(g);
  const notes = (g.papers ?? []).filter((p) => p.note);
  return (
    <Banner tone={m.tone}>
      <p className="font-semibold">{m.text}</p>
      {notes.length > 0 ? (
        <ul className="mt-1.5 flex flex-col gap-1 text-sm">
          {notes.map((p, i) => (
            <li key={i} className="wrap-break-word">
              {p.title}: {p.note}
            </li>
          ))}
        </ul>
      ) : null}
      {g.failure && onRetry ? (
        <div className="mt-2">
          <Button size="sm" disabled={busy} onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : null}
    </Banner>
  );
}

/** Papers chosen from the lists below, links, or a PDF: everything a reader can add to a review. */
export function AddPapers({ chosen, onClear, adding }: { chosen: Paper[]; onClear: () => void; adding: Adding }) {
  const [links, setLinks] = useState("");
  const [open, setOpen] = useState(false);
  const parsed = parsePinned(links);
  const total = chosen.length + parsed.urls.length;
  const tooMany = chosen.length > MAX_ADDED;
  if (!adding.allowed) return null;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (total === 0 || parsed.error || tooMany || adding.busy) return;
    if (await adding.papers(chosen.map((p) => p.id), parsed.urls)) {
      setLinks("");
      onClear();
    }
  };
  if (!open && chosen.length === 0 && !adding.error) {
    return (
      <div>
        <Button size="sm" aria-expanded={false} icon={<Icon name="Plus" size={14} aria-hidden />} onClick={() => setOpen(true)}>
          Add papers
        </Button>
      </div>
    );
  }
  return (
    <section aria-labelledby="add-papers" className="max-w-3xl rounded-card bg-surface-2 p-4 sm:p-5">
      <h2 id="add-papers" className="font-semibold">
        Add papers to this review
      </h2>
      <p className="mt-1 max-w-[70ch] text-sm text-text-muted">
        They are read and checked like the others, and the review is written again. This takes a few minutes and a little model credit. The text of the papers is
        sent to the model provider.
      </p>
      <form className="mt-4 flex flex-col gap-4" onSubmit={(e) => void submit(e)}>
        {chosen.length > 0 ? (
          <div className="text-sm">
            <p className="font-semibold">
              Chosen from the list: {chosen.length}
              <button type="button" className="ml-3 font-normal underline decoration-border-strong hover:text-brand" onClick={onClear}>
                Clear
              </button>
            </p>
            <ul className="mt-1 flex flex-col gap-1 text-text-muted">
              {chosen.map((p) => (
                <li key={p.id}>{p.title}</li>
              ))}
            </ul>
            {tooMany ? <p className="mt-1 font-semibold text-bad-fg">At most {MAX_ADDED} papers can be read at a time.</p> : null}
          </div>
        ) : null}
        <div>
          <label htmlFor="paper-links" className="mb-1.5 block text-sm font-semibold">
            Links to papers (DOI, arXiv or web address, one per line)
          </label>
          <textarea
            id="paper-links"
            rows={2}
            value={links}
            disabled={adding.busy}
            onChange={(e) => setLinks(e.target.value)}
            placeholder="https://doi.org/..."
            aria-invalid={parsed.error ? true : undefined}
            aria-describedby={parsed.error ? "paper-links-error" : undefined}
            className="w-full resize-y rounded-lg border border-border-strong bg-surface px-3 py-2 text-base text-text placeholder:text-text-muted"
          />
          {parsed.error ? (
            <p id="paper-links-error" className="mt-1 text-sm font-semibold text-bad-fg">
              {parsed.error}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" variant="primary" disabled={total === 0 || !!parsed.error || tooMany || adding.busy}>
            {adding.busy ? "Starting..." : total > 0 ? `Read ${total} ${total === 1 ? "paper" : "papers"}` : "Read papers"}
          </Button>
          <PdfButton label="Upload a PDF" disabled={adding.busy} onFile={(f) => void adding.file(f)} />
          {open && chosen.length === 0 && !adding.error ? (
            <Button size="sm" variant="ghost" disabled={adding.busy} onClick={() => setOpen(false)}>
              Close
            </Button>
          ) : null}
        </div>
      </form>
      {adding.error ? (
        <div className="mt-3">
          <Banner tone="bad">{adding.error}</Banner>
        </div>
      ) : null}
    </section>
  );
}
