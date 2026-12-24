import type { Mode, ResearchType } from "@contracts/types";
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { USE_MOCK } from "../config/env";
import { clearDraft, peekDraft } from "../lib/digDeeper";
import { MAX_PINNED, parsePinned } from "../lib/pinned";
import { DEMO_QUESTION, type ServerModes, initialMode, isReplayMiss } from "../lib/runModes";
import { errorText, useSession } from "../state/useRunSession";
import { Banner } from "./ui/Banner";
import { Button } from "./ui/Button";
import { Icon } from "./ui/Icon";
import { Input } from "./ui/input";

const EXAMPLES = [
  { label: "E-scooter subscriptions in Bengaluru", q: DEMO_QUESTION },
  { label: "EV fleet market", q: "Should we enter the Indian EV fleet market in 2027?" },
  { label: "Solar rooftop pricing", q: "What do residential rooftop solar systems cost in Karnataka and is demand growing?" },
];

const PAPER_EXAMPLES = [
  { label: "School start times", q: "Do later school start times improve sleep and grades in teenagers?" },
  { label: "Spaced practice", q: "Does spaced practice improve long-term retention compared with massed practice?" },
  { label: "Retrieval in language models", q: "Does retrieval augmentation reduce factual errors in large language models?" },
];

const KINDS: Array<{ kind: ResearchType; title: string; text: string }> = [
  {
    kind: "academic",
    title: "Research papers",
    text: "Published studies, checked for retractions. Gives a literature review with an evidence table and references.",
  },
  { kind: "market", title: "The web", text: "News, reports, official pages and company sites. For markets, prices, rules and plans." },
];

const MODES: Array<{ mode: Mode; title: string; text: string }> = [
  {
    mode: "LIVE",
    title: "Live research",
    text: "Searches the web and calls the model now. Usually takes several minutes and uses search and model credits.",
  },
  {
    mode: "REPLAY",
    title: "Recorded demo",
    text: "Replays a recorded run of the e-scooter example: no network, no cost. Other questions cannot be replayed.",
  },
];

const LIVE_UNAVAILABLE = "Not available on this server: no search or model keys are configured.";

/** What the server can run. The in-browser mock can always "run" LIVE. Null until known or if health fails. */
function useServerModes(): ServerModes | null {
  const [modes, setModes] = useState<ServerModes | null>(
    USE_MOCK ? { liveAvailable: true, defaultMode: "LIVE", academicAvailable: false } : null,
  );
  useEffect(() => {
    if (USE_MOCK) return;
    let active = true;
    api
      .health()
      .then((h) => {
        if (active) {
          setModes({ liveAvailable: h.live_available, defaultMode: h.default_mode, academicAvailable: h.academic_available ?? false });
        }
      })
      // Health failing leaves both modes enabled with REPLAY selected; starting a run then shows the real error.
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  return modes;
}

const MAX_QUESTION = 2000;

export function RunForm() {
  const { start } = useSession();
  // A "Dig deeper" click leaves a draft here; it is read without consuming so a double render keeps it.
  const [draft, setDraft] = useState(peekDraft);
  const [question, setQuestion] = useState(draft?.question ?? "");
  const [geography, setGeography] = useState(draft?.scope.geography ?? "");
  const [horizon, setHorizon] = useState(draft?.scope.time_horizon ?? "");
  const [constraints, setConstraints] = useState(draft?.scope.constraints ?? "");
  const [pinnedText, setPinnedText] = useState("");
  const [pinnedChecked, setPinnedChecked] = useState(false); // errors show after leaving the box or on submit
  const pinned = parsePinned(pinnedText);
  const pinnedError = pinnedChecked ? pinned.error : null;
  const server = useServerModes();
  const liveDisabled = server !== null && !server.liveAvailable;
  const academicDisabled = server !== null && !server.academicAvailable;
  const [kind, setKind] = useState<ResearchType>(draft?.researchType ?? "market");
  const [kindTouched, setKindTouched] = useState(false);
  const academic = kind === "academic";
  const [chosenMode, setMode] = useState<Mode>(() => initialMode(server, !!draft));
  const [modeTouched, setModeTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const questionRef = useRef<HTMLTextAreaElement>(null);

  // Once the server answers, start on its default unless the user already picked a mode.
  useEffect(() => {
    if (server && !modeTouched) setMode(initialMode(server, !!draft));
  }, [server, modeTouched, draft]);

  // Research papers are the usual choice, once the server is known to be able to read them. Until
  // then the form stays on the recorded web demo, which costs nothing.
  const papersReady = server?.academicAvailable ?? false;
  useEffect(() => {
    if (papersReady && !kindTouched && !draft) setKind("academic");
  }, [papersReady, kindTouched, draft]);

  // The recording matches the demo question with an empty scope; picking the demo fills it in.
  const chooseMode = (next: Mode) => {
    if (next === "LIVE" && liveDisabled) return;
    setModeTouched(true);
    setMode(next);
    if (next === "REPLAY") {
      setQuestion(DEMO_QUESTION);
      setGeography("");
      setHorizon("");
      setConstraints("");
      setFieldError(null);
    }
  };
  // No review has been recorded, so a review is always live.
  const mode: Mode = academic ? "LIVE" : chosenMode;
  const examples = academic ? PAPER_EXAMPLES : EXAMPLES;
  const chooseKind = (next: ResearchType) => {
    if (next === "academic" && academicDisabled) return;
    setKindTouched(true);
    setKind(next);
    // An example of the other kind is no longer a useful starting point; the person's own words are.
    const old = next === "academic" ? EXAMPLES : PAPER_EXAMPLES;
    if (old.some((x) => x.q === question)) setQuestion(next === "market" && chosenMode === "REPLAY" ? DEMO_QUESTION : "");
  };
  const replayMiss = isReplayMiss(mode, question, { geography, time_horizon: horizon, constraints });

  const submit = async (e?: FormEvent) => {
    if (e) e.preventDefault();
    if (!question.trim()) {
      // The error belongs to the field: say it there and put the cursor in it.
      setFieldError("Enter a research question before starting a run.");
      questionRef.current?.focus();
      return;
    }
    if (mode === "LIVE" && pinned.error) {
      setPinnedChecked(true);
      document.getElementById("pinned")?.focus();
      return;
    }
    setBusy(true);
    setFieldError(null);
    setError(null);
    try {
      await start({
        question: question.trim(),
        mode,
        ...(academic ? { research_type: kind } : {}),
        scope: {
          geography: geography.trim() || null,
          time_horizon: horizon.trim() || null,
          constraints: constraints.trim() || null,
        },
        ...(mode === "LIVE" && pinned.urls.length ? { pinned_urls: pinned.urls } : {}),
      });
      clearDraft();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    }
  };

  const nearLimit = question.length > MAX_QUESTION * 0.8;
  const scoped = !!(geography || horizon || constraints || pinnedText);

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-6" aria-label="Start a research run">
      {draft ? (
        <Banner tone="info">
          <span>
            {draft.fromRunId ? (
              <>
                Prefilled from a gap in run <span className="mono">{draft.fromRunId}</span>.
              </>
            ) : (
              "Prefilled from your question."
            )}{" "}
            Nothing has started: review the question, then press
            Start run. A live run uses search and model credits.{" "}
            <button
              type="button"
              className="font-semibold underline"
              onClick={() => {
                clearDraft();
                setDraft(null);
                setQuestion("");
              }}
            >
              Discard
            </button>
          </span>
        </Banner>
      ) : null}

      <fieldset>
        <legend className="text-sm font-semibold">Where to look</legend>
        <div className="mt-2 grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {KINDS.map((k) => {
            const disabled = k.kind === "academic" && academicDisabled;
            return (
              <label key={k.kind} className={`flex items-start gap-2.5 ${disabled ? "cursor-not-allowed" : "cursor-pointer"}`}>
                <input
                  type="radio"
                  name="kind"
                  className="mt-1 h-4 w-4 shrink-0 accent-brand"
                  checked={kind === k.kind}
                  disabled={disabled}
                  onChange={() => chooseKind(k.kind)}
                />
                <span>
                  <span className={`block font-medium ${disabled ? "text-text-muted" : ""}`}>{k.title}</span>
                  <span className="block text-sm leading-relaxed text-text-muted">
                    {disabled ? "Not available on this server: no model key is configured." : k.text}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <div>
        <div
          className={`rounded-xl border bg-surface transition-shadow focus-within:border-brand focus-within:ring-3 focus-within:ring-brand/20 ${
            fieldError ? "border-bad-fg" : "border-border-strong"
          }`}
        >
          <label htmlFor="question" className="block px-4 pt-3 text-sm font-semibold text-text-muted">
            Research question
          </label>
          <textarea
            id="question"
            ref={questionRef}
            rows={3}
            maxLength={MAX_QUESTION}
            value={question}
            placeholder={
              academic
                ? "For example: does sleep loss impair memory in healthy adults?"
                : "For example: should we enter the Indian EV fleet market in 2027?"
            }
            onKeyDown={handleKeyDown}
            onChange={(e) => {
              setQuestion(e.target.value);
              if (fieldError) setFieldError(null);
            }}
            className="field-sizing-content block max-h-80 min-h-24 w-full resize-none bg-transparent px-4 py-1.5 text-lg leading-relaxed text-text outline-none placeholder:text-text-muted"
            aria-required="true"
            aria-invalid={fieldError ? true : undefined}
            aria-describedby={fieldError ? "question-error" : undefined}
          />
          <div className="flex items-center justify-end gap-4 px-3 pb-3">
            {nearLimit ? (
              <span className="tabular text-sm text-text-muted">
                {question.length} of {MAX_QUESTION} characters
              </span>
            ) : null}
            <Button type="submit" variant="primary" disabled={busy} icon={busy ? undefined : <Icon name="ArrowRight" size={16} aria-hidden />}>
              {busy ? "Starting..." : "Start run"}
            </Button>
          </div>
        </div>
        {fieldError ? (
          <p id="question-error" role="alert" className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-bad-fg">
            <Icon name="XOctagon" size={14} aria-hidden /> {fieldError}
          </p>
        ) : null}
        <p className="mt-3 text-sm leading-relaxed text-text-muted">
          Try:{" "}
          {examples.map((x, i) => (
            <span key={x.label}>
              {i > 0 ? ", " : ""}
              <button
                type="button"
                className="text-text underline decoration-border-strong hover:text-brand"
                onClick={() => {
                  setQuestion(x.q);
                  setFieldError(null);
                }}
              >
                {x.label}
              </button>
            </span>
          ))}
        </p>
      </div>

      {error ? <Banner tone="bad">{error}</Banner> : null}
      {replayMiss ? (
        <Banner tone="warn">
          The recorded demo only covers the e-scooter example with nothing narrowed, so this run would stop with an error.
          {liveDisabled ? " Use the e-scooter example." : " Use the e-scooter example, or switch to live research."}
        </Banner>
      ) : null}

      {academic ? (
        <p className="text-sm leading-relaxed text-text-muted">
          A review searches OpenAlex, Europe PMC and arXiv, reads up to about 40 papers and usually takes 10 to 25 minutes. It uses model
          credits. Papers behind a paywall are read as abstracts only.
        </p>
      ) : null}
      <fieldset hidden={academic}>
        <legend className="text-sm font-semibold">Run type</legend>
        <div className="mt-2 grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {MODES.map((m) => {
            const disabled = m.mode === "LIVE" && liveDisabled;
            return (
              <label key={m.mode} className={`flex items-start gap-2.5 ${disabled ? "cursor-not-allowed" : "cursor-pointer"}`}>
                <input
                  type="radio"
                  name="mode"
                  className="mt-1 h-4 w-4 shrink-0 accent-brand"
                  checked={mode === m.mode}
                  disabled={disabled}
                  onChange={() => chooseMode(m.mode)}
                />
                <span>
                  <span className={`block font-medium ${disabled ? "text-text-muted" : ""}`}>{m.title}</span>
                  <span className="block text-sm leading-relaxed text-text-muted">{disabled ? LIVE_UNAVAILABLE : m.text}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <details className="disclosure" open={scoped || undefined}>
        <summary className="text-sm font-semibold">Narrow the question or add pages (optional)</summary>
        <div className="mt-4 flex flex-col gap-5 pl-4">
          <div className="grid gap-4 sm:grid-cols-3">
            {(
              [
                ["geography", "Place", "Bengaluru", geography, setGeography],
                ["horizon", "Time period", "2027", horizon, setHorizon],
                ["constraints", "Constraints", "Under 50 lakh", constraints, setConstraints],
              ] as const
            ).map(([id, label, example, value, set]) => (
              <div key={id} className="flex flex-col gap-1.5">
                <label htmlFor={id} className="text-sm font-semibold">
                  {label}
                </label>
                <Input id={id} value={value} placeholder={example} onChange={(e) => set(e.target.value)} />
              </div>
            ))}
          </div>
          {mode === "LIVE" ? (
            <div className="flex flex-col gap-1.5">
              <label htmlFor="pinned" className="text-sm font-semibold">
                {academic ? "Papers" : "Pages"} to include, up to {MAX_PINNED}
              </label>
              <textarea
                id="pinned"
                rows={3}
                value={pinnedText}
                placeholder={academic ? "https://doi.org/10.1000/example" : "https://example.gov.in/ev-policy.pdf"}
                onChange={(e) => setPinnedText(e.target.value)}
                onBlur={() => setPinnedChecked(true)}
                aria-invalid={pinnedError ? true : undefined}
                aria-describedby="pinned-help"
                className={`w-full rounded-lg border bg-surface px-3 py-2 text-base text-text placeholder:text-text-muted focus-visible:border-brand focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-brand/20 ${
                  pinnedError ? "border-bad-fg" : "border-border-strong"
                }`}
              />
              {pinnedError ? (
                <p id="pinned-help" role="alert" className="flex items-center gap-1.5 text-sm font-semibold text-bad-fg">
                  <Icon name="XOctagon" size={14} aria-hidden /> {pinnedError}
                </p>
              ) : (
                <p id="pinned-help" className="text-sm text-text-muted">
                  One web address per line. These are always read and checked against every part of the question.{" "}
                  {academic
                    ? "A DOI or arXiv link works best."
                    : "Sites that block automated requests still show as unavailable."}
                </p>
              )}
            </div>
          ) : null}
        </div>
      </details>
    </form>
  );
}
