import type { ResearchAnswer, SearchHit, SearchResults } from "@contracts/types";
import { type FormEvent, type KeyboardEvent, useEffect, useMemo, useState } from "react";
import { runApi } from "../../api";
import { useAddPapers } from "../AddPapers";
import { buildHash } from "../../lib/route";
import { COVERED, HIT_GROUPS, askBlocked, excerpt, markTerms } from "../../lib/ask";
import { saveDraft } from "../../lib/digDeeper";
import { safeHref } from "../../lib/format";
import { errorText, useSession } from "../../state/useRunSession";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { Icon } from "../ui/Icon";
import { Segmented } from "../ui/Segmented";
import { StateChip } from "../ui/StateChip";

const LINK = "underline decoration-border-strong hover:text-brand";
const FIELD = "w-full rounded-lg border border-border-strong bg-surface text-base text-text placeholder:text-text-muted";

function SourceLink({ url, label, title }: { url: string; label: string; title?: string }) {
  const href = safeHref(url);
  const text = (
    <>
      <span className="font-semibold">{label}</span>
      {title ? `. ${title}` : ""}
    </>
  );
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer" className={LINK}>
      {text}
    </a>
  ) : (
    <span>{text}</span>
  );
}

/** Where questions and searches go: one run, or all of a person's finished research. */
export interface AskSource {
  key: string;
  about: string; // "this research" or "your research", as the texts below name it
  search: (q: string) => Promise<SearchResults>;
  list: () => Promise<ResearchAnswer[]>;
  ask: (question: string) => Promise<ResearchAnswer>;
  blocked: string | null;
}

/** The research a result comes from, when there is more than one it could be. */
function FromRun({ runId, question }: { runId: string | undefined; question?: string }) {
  if (!runId) return null;
  return (
    <p className="text-sm">
      <a href={buildHash(runId)} className={LINK}>
        {question ? `From: ${question}` : "Open the research it comes from"}
      </a>
    </p>
  );
}

/** One question with its answer: the short answer, then each result with the sentence behind it. */
export function AnswerCard({
  answer,
  onResearch,
  onRead,
}: {
  answer: ResearchAnswer;
  onResearch?: (question: string) => void;
  /** Has a paper named here read by this review. */
  onRead?: (paperId: string) => void;
}) {
  const across = (answer.across ?? 0) > 0;
  const points = answer.points ?? [];
  const unread = answer.unread ?? [];
  const removed = answer.removed ?? 0;
  return (
    <article className="flex flex-col gap-3 py-5" aria-label={answer.question}>
      <h3 className="text-lg font-semibold leading-snug">{answer.question}</h3>
      <StateChip spec={COVERED[answer.covered]} />
      {answer.short ? <p className="font-display text-lg leading-relaxed">{answer.short}</p> : null}
      {answer.covered === "no" ? (
        <p className="text-text-muted">
          {answer.missing || "Nothing this research read answers the question."}
        </p>
      ) : null}
      {points.length > 0 ? (
        <ul className="flex flex-col gap-4">
          {points.map((p, i) => (
            <li key={i} className="flex flex-col gap-1.5">
              <p>{p.text}</p>
              <blockquote className="font-display rounded-lg bg-surface-2 p-3 leading-relaxed">"{p.quote}"</blockquote>
              <p className="text-sm text-text-muted">
                <SourceLink url={p.url} label={p.label} title={p.title} />
              </p>
              {p.secondhand ? (
                <p className="text-sm font-semibold text-warn-fg">This paper is repeating earlier research here, not its own result.</p>
              ) : null}
              {across ? <FromRun runId={p.run_id} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {answer.covered === "partly" && answer.missing ? (
        <p>
          <span className="font-semibold">Not covered:</span> {answer.missing}
        </p>
      ) : null}
      {removed > 0 ? (
        <p className="text-sm text-text-muted">
          {removed === 1 ? "1 point was" : `${removed} points were`} left out because the text did not back {removed === 1 ? "it" : "them"} up.
        </p>
      ) : null}
      {unread.length > 0 ? (
        <div className="text-sm">
          <p className="font-semibold">Found by this research but not read. These may help:</p>
          <ul className="mt-1.5 flex flex-col gap-1.5">
            {unread.map((u) => (
              <li key={u.paper_id}>
                <SourceLink url={u.url} label={u.label} title={u.title} />
                {across ? <FromRun runId={u.run_id} /> : null}
                {onRead ? (
                  <button type="button" className={`mt-0.5 block font-semibold ${LINK}`} onClick={() => onRead(u.paper_id)}>
                    Read this paper and update the review
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {answer.covered !== "yes" && onResearch ? (
        <div>
          <Button size="sm" onClick={() => onResearch(answer.question)}>
            Research this question
          </Button>
          <p className="mt-1.5 text-sm text-text-muted">Opens the form with this question. Nothing runs until you press Start.</p>
        </div>
      ) : null}
    </article>
  );
}

function Marked({ text, terms }: { text: string; terms: readonly string[] }) {
  return (
    <>
      {markTerms(text, terms).map((s, i) =>
        s.mark ? (
          <mark key={i} className="bg-warn-bg px-0.5 text-text">
            {s.text}
          </mark>
        ) : (
          <span key={i}>{s.text}</span>
        ),
      )}
    </>
  );
}

function Hit({ hit, terms, from, onOpenClaim }: { hit: SearchHit; terms: readonly string[]; from?: string; onOpenClaim?: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const claimId = hit.claim_id;
  const short = excerpt(hit.text, terms);
  return (
    <li className="flex flex-col gap-1 py-3">
      {hit.kind === "statement" && claimId && !onOpenClaim ? (
        <p>
          <Marked text={hit.text} terms={terms} />
        </p>
      ) : hit.kind === "statement" && claimId ? (
        <button type="button" className={`text-left ${LINK}`} onClick={() => onOpenClaim?.(claimId)}>
          <Marked text={hit.text} terms={terms} />
        </button>
      ) : hit.kind === "passage" ? (
        <>
          <p className="font-display leading-relaxed">
            <Marked text={open ? hit.text : short} terms={terms} />
          </p>
          {short !== hit.text ? (
            <button type="button" aria-expanded={open} className={`w-fit text-sm ${LINK}`} onClick={() => setOpen(!open)}>
              {open ? "Show less" : "Show the whole passage"}
            </button>
          ) : null}
        </>
      ) : null}
      <p className="text-sm text-text-muted">
        <SourceLink url={hit.url ?? ""} label={hit.label} title={hit.kind === "paper" ? hit.text : hit.title} />
        {hit.section && hit.section !== "other" ? ` (${hit.section})` : ""}
      </p>
      {hit.note && hit.kind !== "paper" ? <p className="text-sm font-semibold text-bad-fg">{hit.note}</p> : null}
      {from ? <FromRun runId={hit.run_id} question={from} /> : null}
    </li>
  );
}

/** Search results in three groups: checked statements, the text itself, and papers nobody read. */
export function HitList({ results, onOpenClaim }: { results: SearchResults; onOpenClaim?: (id: string) => void }) {
  const hits = results.hits ?? [];
  if (hits.length === 0) {
    return (
      <EmptyState
        title="Nothing found"
        why="No stored text has these words. Try fewer or other words, or ask it as a question."
        icon="Search"
      />
    );
  }
  const total = results.total ?? hits.length;
  return (
    <div className="flex flex-col gap-6">
      <p className="tabular text-sm text-text-muted" role="status">
        {total > hits.length ? `Best ${hits.length} of ${total} matches` : `${total} ${total === 1 ? "match" : "matches"}`}
      </p>
      {HIT_GROUPS.map(({ kind, title }) => {
        const mine = hits.filter((h) => h.kind === kind);
        if (mine.length === 0) return null;
        return (
          <section key={kind} aria-label={title}>
            <h3 className="font-semibold">{title}</h3>
            <ul className="divide-y divide-border-hairline">
              {mine.map((h, i) => (
                <Hit key={h.claim_id ?? h.passage_id ?? i} hit={h} terms={results.terms ?? []}
                  {...(results.runs?.[h.run_id ?? ""] ? { from: results.runs[h.run_id ?? ""] } : {})}
                  {...(onOpenClaim ? { onOpenClaim } : {})}
                />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function Search({ source, onOpenClaim }: { source: AskSource; onOpenClaim?: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  const q = query.trim();

  useEffect(() => {
    setError(null);
    if (q.length < 2) {
      setResults(null);
      return;
    }
    let cancelled = false;
    const t = setTimeout(() => {
      source
        .search(q)
        .then((r) => {
          if (!cancelled) setResults(r);
        })
        .catch((e: unknown) => {
          if (!cancelled) setError(errorText(e));
        });
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [source, q]);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <label htmlFor="evidence-search" className="mb-1.5 block text-sm font-semibold">
          Words to find
        </label>
        <input
          id="evidence-search"
          type="search"
          maxLength={300}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className={`${FIELD} h-11 px-3`}
        />
        <p className="mt-1.5 text-sm text-text-muted">Searches everything {source.about} stored. Put a phrase in "quotes" to match it exactly.</p>
      </div>
      {error ? <Banner tone="bad">The search failed: {error}</Banner> : results ? <HitList results={results} {...(onOpenClaim ? { onOpenClaim } : {})} /> : null}
    </div>
  );
}

function Ask({ source, onResearch, onRead }: { source: AskSource; onResearch: (q: string) => void; onRead?: (paperId: string) => void }) {
  const blocked = source.blocked;
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answers, setAnswers] = useState<ResearchAnswer[]>([]);

  useEffect(() => {
    let cancelled = false;
    source
      .list()
      .then((a) => {
        if (!cancelled) setAnswers(a);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(`Earlier questions could not be loaded: ${errorText(e)}`);
      });
    return () => {
      cancelled = true;
    };
  }, [source]);

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    const text = question.trim();
    if (text.length < 3 || busy || blocked) return;
    setBusy(true);
    setError(null);
    try {
      const got = await source.ask(text);
      setAnswers((old) => [got, ...old]);
      setQuestion("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    }
  };
  return (
    <div className="flex flex-col gap-4">
      {blocked ? (
        <p className="text-text-muted">{blocked}</p>
      ) : (
        <form onSubmit={(e) => void submit(e)}>
          <label htmlFor="follow-up" className="mb-1.5 block text-sm font-semibold">
            Your question
          </label>
          <textarea
            id="follow-up"
            rows={3}
            maxLength={1000}
            value={question}
            disabled={busy}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={onKeyDown}
            className={`${FIELD} resize-none px-3 py-2 leading-relaxed`}
          />
          <div className="mt-2 flex items-start justify-between gap-4">
            <p className="text-sm text-text-muted">
              Answered only from what {source.about} already read, with quotes. Uses a little model credit.
            </p>
            <Button type="submit" variant="primary" disabled={busy || question.trim().length < 3} className="shrink-0">
              {busy ? "Reading..." : "Ask"}
            </Button>
          </div>
        </form>
      )}
      <div role="status" aria-live="polite" className={busy ? "flex items-center gap-2 text-text-muted" : "sr-only"}>
        {busy ? (
          <>
            <Icon name="LoaderCircle" size={16} className="animate-spin motion-reduce:animate-none" aria-hidden /> Reading the stored passages and
            checking the quotes. This can take up to a minute.
          </>
        ) : null}
      </div>
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="divide-y divide-border-hairline">
        {answers.map((a) => (
          <AnswerCard key={a.id} answer={a} onResearch={onResearch} {...(onRead ? { onRead } : {})} />
        ))}
      </div>
    </div>
  );
}

/** A question or a word search over what is already stored. */
export function AskAndSearch({
  source,
  onOpenClaim,
  onResearch,
  onRead,
}: {
  source: AskSource;
  onOpenClaim?: (id: string) => void;
  onResearch: (q: string) => void;
  onRead?: (paperId: string) => void;
}) {
  const [mode, setMode] = useState<"ask" | "search">("ask");
  return (
    <div className="flex flex-col gap-5 pb-6">
      <div>
        <Segmented
          label="Ask or search"
          value={mode}
          onChange={setMode}
          options={[
            { id: "ask", label: "Ask a question" },
            { id: "search", label: "Search the evidence" },
          ]}
        />
      </div>
      {/* Both stay mounted, so switching loses neither the results nor a question being answered. */}
      <div hidden={mode !== "ask"}>
        <Ask source={source} onResearch={onResearch} {...(onRead ? { onRead } : {})} />
      </div>
      <div hidden={mode !== "search"}>
        <Search source={source} {...(onOpenClaim ? { onOpenClaim } : {})} />
      </div>
    </div>
  );
}

/** Ask or search one run, without starting new research. */
export function AskPanel({ onOpenClaim, onReading }: { onOpenClaim: (id: string) => void; onReading: () => void }) {
  const { runId, view, newRun } = useSession();
  const adding = useAddPapers();
  const run = view.run;
  const blocked = askBlocked(run?.mode, run?.status);
  const source = useMemo<AskSource | null>(
    () =>
      runId
        ? {
            key: runId,
            about: "this research",
            search: (q) => runApi.searchRun(runId, q),
            list: () => runApi.listQuestions(runId),
            ask: (q) => runApi.askQuestion(runId, q),
            blocked,
          }
        : null,
    [runId, blocked],
  );
  if (!runId || !source) return null;
  const research = (q: string) => {
    if (!run) return;
    saveDraft({
      question: q,
      scope: run.scope ?? {},
      fromRunId: runId,
      ...(run.research_type === "academic" ? { researchType: run.research_type } : {}),
    });
    newRun();
  };
  const read = async (paperId: string) => {
    if (!adding.busy && (await adding.papers([paperId]))) onReading();
  };
  return (
    <>
      {adding.error ? (
        <div className="mb-4">
          <Banner tone="bad">{adding.error}</Banner>
        </div>
      ) : null}
      <AskAndSearch
        source={source}
        onOpenClaim={onOpenClaim}
        onResearch={research}
        {...(adding.allowed ? { onRead: (id: string) => void read(id) } : {})}
      />
    </>
  );
}
