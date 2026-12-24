import type { Run } from "@contracts/types";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { formatDateTime } from "../../lib/format";
import { HISTORY_PAGE_SIZE, appendPage, filterRuns, hasMore, runOutcome } from "../../lib/history";
import { useAuth } from "../../state/useAuth";
import { AuthLayout } from "../auth/AuthLayout";
import { SignInForm } from "../auth/SignInForm";
import { AppHeader } from "../layout/AppHeader";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { SkeletonLines } from "../ui/Skeleton";
import { Input } from "../ui/input";
import { RunResult } from "../workspace/WorkspacePage";

/** The signed-in user's research runs, newest first, loaded from the server one page at a time. */
export function HistoryPage() {
  const { user } = useAuth();
  const [runs, setRuns] = useState<Run[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [more, setMore] = useState(false);
  const [stoppingId, setStoppingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  async function fetchRuns(isRefresh = false) {
    if (!user) return;
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const page = await api.listRuns({ limit: HISTORY_PAGE_SIZE, offset: 0 });
      setRuns(page);
      setMore(hasMore(page.length));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load runs");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }

  async function loadMore() {
    setLoadingMore(true);
    setError(null);
    try {
      const page = await api.listRuns({ limit: HISTORY_PAGE_SIZE, offset: runs.length });
      setRuns((prev) => appendPage(prev, page));
      setMore(hasMore(page.length));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load more runs");
    } finally {
      setLoadingMore(false);
    }
  }

  useEffect(() => {
    if (user) {
      fetchRuns();
    } else {
      setLoading(false);
    }
  }, [user]);

  async function handleStop(id: string) {
    setStoppingId(id);
    try {
      const summary = await api.stopRun(id);
      setRuns((prev) => prev.map((r) => (r.id === id ? summary.run : r)));
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to stop run ${id}`);
    } finally {
      setStoppingId(null);
    }
  }

  const filteredRuns = useMemo(() => filterRuns(runs, search), [runs, search]);

  if (!user) {
    return (
      <AuthLayout
        title="Run history"
        intro="Your past research and its results are kept with your account."
        footer={
          <>
            No account yet?{" "}
            <a
              href="#/register"
              onClick={() => sessionStorage.setItem("sarvam_auth_redirect", "#/history")}
              className="font-semibold text-brand underline"
            >
              Create one
            </a>
          </>
        }
      >
        <SignInForm idPrefix="history-login" submitLabel="Sign in to see your history" />
      </AuthLayout>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-bg text-text">
      <AppHeader current="history" />
      <main className="mx-auto w-full max-w-4xl flex-1 px-4 pb-20 pt-10 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h1 className="text-3xl font-bold tracking-tight">Run history</h1>
          <div className="flex w-full items-center gap-2 sm:w-auto">
            <label className="min-w-0 flex-1 sm:w-72">
              <span className="sr-only">Search runs</span>
              <Input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by question or id" />
            </label>
            <Button
              size="icon"
              aria-label="Refresh"
              title="Refresh"
              disabled={refreshing || loading}
              onClick={() => fetchRuns(true)}
              icon={<Icon name="RefreshCw" size={16} className={refreshing ? "animate-spin" : ""} aria-hidden />}
            />
          </div>
        </div>

        {error ? (
          <div className="mt-6">
            <Banner tone="bad">{error}</Banner>
          </div>
        ) : null}

        <div className="mt-6">
          {loading ? (
            <SkeletonLines rows={8} label="Loading your runs..." />
          ) : filteredRuns.length === 0 ? (
            <div className="rounded-card bg-surface-2 p-6">
              <p className="font-semibold">{runs.length === 0 ? "No runs yet" : "No matching runs"}</p>
              <p className="mt-1 text-text-muted">
                {runs.length === 0
                  ? "Ask a question and the run, its evidence and its answer are kept here."
                  : more
                    ? "Only loaded runs are searched. Load older runs or change the search."
                    : "Try a different search."}
              </p>
              {runs.length === 0 ? (
                <a href="#/workspace" className="mt-4 inline-flex h-10 items-center rounded-lg bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand/90">
                  Start a research run
                </a>
              ) : null}
            </div>
          ) : (
            <ul className="divide-y divide-border-hairline border-y border-border-hairline">
              {filteredRuns.map((r) => {
                const reason = runOutcome(r)?.reason;
                return (
                  <li key={r.id} className="flex items-center gap-4 hover:bg-surface-2">
                    <a href={`#/run/${encodeURIComponent(r.id)}`} className="group min-w-0 flex-1 py-4">
                      <span className="line-clamp-2 font-semibold leading-snug group-hover:underline group-hover:decoration-border-strong">{r.question}</span>
                      <span className="mt-1 flex flex-wrap gap-x-3 text-sm text-text-muted">
                        <span>
                          <RunResult run={r} />
                          {reason ? ` (${reason.charAt(0).toLowerCase()}${reason.slice(1)})` : ""}
                        </span>
                        <span>{formatDateTime(r.started_at)}</span>
                        {r.research_type === "academic" ? <span>Literature review</span> : null}
                        {r.mode === "REPLAY" ? <span>Replay of a recording</span> : null}
                        {r.user_id ? null : <span title="Not owned by any account; every signed-in user can open it">Shared</span>}
                        <span className="mono">{r.id}</span>
                      </span>
                    </a>
                    {r.status === "running" ? (
                      <Button size="sm" variant="danger" disabled={stoppingId === r.id} onClick={() => handleStop(r.id)}>
                        {stoppingId === r.id ? "Stopping..." : "Stop"}
                      </Button>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {!loading && more ? (
          <div className="mt-6">
            <Button onClick={loadMore} disabled={loadingMore}>
              {loadingMore ? "Loading..." : "Load older runs"}
            </Button>
          </div>
        ) : null}
      </main>
    </div>
  );
}
