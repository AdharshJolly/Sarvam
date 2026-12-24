import type { Run } from "@contracts/types";
import { useEffect, useState } from "react";
import { runApi } from "../../api";
import { formatDate } from "../../lib/format";
import { runOutcome } from "../../lib/history";
import { useAuth } from "../../state/useAuth";
import { RunForm } from "../RunForm";
import { AuthLayout } from "../auth/AuthLayout";
import { AppHeader } from "../layout/AppHeader";
import { TONE_TEXT, finalStateChip, runStatusChip } from "../ui/chips";

/** How a run ended, or where it is, in one coloured phrase. */
export function RunResult({ run }: { run: Run }) {
  const outcome = runOutcome(run);
  const chip = outcome ? finalStateChip(outcome.state) : runStatusChip(run.status);
  return <span className={`font-medium ${TONE_TEXT[chip.tone]}`}>{chip.label}</span>;
}

export function WorkspacePage() {
  const { user } = useAuth();
  const [recent, setRecent] = useState<Run[]>([]);

  // The newest runs from the server. The list is a shortcut: if loading fails it stays hidden and
  // the history page shows the error.
  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    runApi
      .listRuns({ limit: 4 })
      .then((runs) => {
        if (!cancelled) setRecent(runs);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [user]);

  if (!user) {
    const remember = () => sessionStorage.setItem("sarvam_auth_redirect", "#/workspace");
    return (
      <AuthLayout title="Sign in to start research" intro="Runs, their evidence and their reports are kept with your account.">
        <div className="flex flex-col gap-3">
          <a
            href="#/signin"
            onClick={remember}
            className="flex h-11 items-center justify-center rounded-lg bg-brand font-semibold text-on-brand hover:bg-brand/90"
          >
            Sign in
          </a>
          <a
            href="#/register"
            onClick={remember}
            className="flex h-11 items-center justify-center rounded-lg border border-border-strong bg-surface font-semibold hover:bg-surface-2"
          >
            Create account
          </a>
        </div>
      </AuthLayout>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-bg text-text">
      <AppHeader current="workspace" />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pb-20 pt-10 sm:px-6 sm:pt-16">
        <h1 className="balance text-3xl font-bold tracking-tight sm:text-4xl">What do you need to know?</h1>
        <p className="mt-2 max-w-[60ch] text-text-muted">
          Sarvam searches, checks every quote against its page, argues against its own answer, and tells you what is still missing.
        </p>
        <div className="mt-8">
          <RunForm />
        </div>

        {recent.length > 0 ? (
          <section aria-labelledby="recent-h" className="mt-14">
            <div className="flex items-baseline justify-between">
              <h2 id="recent-h" className="text-lg font-semibold">
                Recent research
              </h2>
              <a href="#/history" className="text-sm text-text-muted underline hover:text-brand">
                All history
              </a>
            </div>
            <ul className="mt-3 divide-y divide-border-hairline border-y border-border-hairline">
              {recent.map((r) => (
                <li key={r.id}>
                  <a href={`#/run/${encodeURIComponent(r.id)}`} className="group block py-3.5 hover:bg-surface-2">
                    <span className="line-clamp-2 font-medium group-hover:underline group-hover:decoration-border-strong">{r.question}</span>
                    <span className="mt-0.5 block text-sm text-text-muted">
                      <RunResult run={r} />, {formatDate(r.started_at)}
                      {r.mode === "REPLAY" ? ", replay of a recording" : ""}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </main>
    </div>
  );
}
