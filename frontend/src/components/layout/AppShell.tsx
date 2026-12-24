import { Suspense, lazy, useEffect, useState, type ReactNode } from "react";
import { USE_MOCK } from "../../config/env";
import { onAnchorClick } from "../../lib/anchor";
import { buildHash, getRoutePage, parseRoute, type PageId } from "../../lib/route";
import { EvidenceProvider, useEvidence } from "../../state/EvidenceContext";
import { groupOf } from "../../lib/papers";
import { conflictBadge } from "../../state/selectors";
import { useSession } from "../../state/useRunSession";
import { ActivityTimeline, type DockFilter } from "../ActivityTimeline";
import type { MeterKind } from "../BudgetMeters";
import { Landing } from "../Landing";
import { MockControls } from "../MockControls";
import { RunDetails } from "../run/RunDetails";
import { RunHeader } from "../run/RunHeader";
import { AskPanel } from "../ask/AskPanel";
import { ChallengePanel } from "../panels/ChallengePanel";
import { ConflictsPanel } from "../panels/ConflictsPanel";
import { type EvidenceSection, EvidenceTab } from "../panels/EvidenceTab";
import { MatrixPanel } from "../panels/MatrixPanel";
import { ReportPanel } from "../panels/ReportPanel";
import { Banner } from "../ui/Banner";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { SkeletonLines } from "../ui/Skeleton";
import { StateChip } from "../ui/StateChip";
import { failureChip } from "../ui/chips";
import { AppHeader } from "./AppHeader";
import { BottomTabBar } from "./BottomTabBar";
import { CenterTabs, type TabId } from "./CenterTabs";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { CookieBanner } from "../ui/CookieBanner";
import { useAuth } from "../../state/useAuth";

// Pages off the run view load on first visit, so the run view's bundle stays small.
const SignInPage = lazy(() => import("../auth/SignInPage").then((m) => ({ default: m.SignInPage })));
const RegisterPage = lazy(() => import("../auth/RegisterPage").then((m) => ({ default: m.RegisterPage })));
const WorkspacePage = lazy(() => import("../workspace/WorkspacePage").then((m) => ({ default: m.WorkspacePage })));
const HistoryPage = lazy(() => import("../history/HistoryPage").then((m) => ({ default: m.HistoryPage })));
const AskPage = lazy(() => import("../ask/AskPage").then((m) => ({ default: m.AskPage })));
const AdminConsole = lazy(() => import("../admin-portal/AdminConsole").then((m) => ({ default: m.AdminConsole })));
const AccountPage = lazy(() => import("../account/AccountPage").then((m) => ({ default: m.AccountPage })));
const PrivacyPolicyPage = lazy(() => import("../legal/PrivacyPolicyPage").then((m) => ({ default: m.PrivacyPolicyPage })));
const TermsPage = lazy(() => import("../legal/TermsPage").then((m) => ({ default: m.TermsPage })));
const CookiePolicyPage = lazy(() => import("../legal/CookiePolicyPage").then((m) => ({ default: m.CookiePolicyPage })));

function PageFallback(): ReactNode {
  return <SkeletonLines rows={6} label="Loading page" />;
}

/** The landing page brings its own <main>; a page may have only one. */
function Main({ run, className, children }: { run: boolean; className: string; children: ReactNode }) {
  if (!run) return <div className={className}>{children}</div>;
  return (
    <main id="main-content" tabIndex={-1} className={className}>
      {children}
    </main>
  );
}

function Shell() {
  const { user, loading: authLoading } = useAuth();
  const { view, runId, error, stop, stopping, reattach, hydrating } = useSession();
  const ev = useEvidence();

  const [page, setPage] = useState<PageId>(() => getRoutePage(window.location.hash));
  const [tab, setTabState] = useState<TabId>(() => parseRoute(window.location.hash).tab);
  const [slotFilter, setSlotFilter] = useState<string | null>(null);
  const [evidenceSection, setEvidenceSection] = useState<EvidenceSection>("statements");
  const [activityFilter, setActivityFilter] = useState<DockFilter>("all");
  const [sheet, setSheet] = useState<"details" | "activity" | "ask" | null>(null);

  const run = view.run;
  const running = run?.status === "running" || run?.status === "queued";

  // Redirect logged-in users away from the landing page
  useEffect(() => {
    if (!authLoading && user && !runId && page === "landing") {
      window.location.hash = "#/workspace";
    }
  }, [user, authLoading, runId, page]);

  // The route & tab lives in the URL (#/run/<id>/<tab>, #/signin, #/register, #/admin, #/account, #/cookies)
  useEffect(() => {
    const onHash = () => {
      setPage(getRoutePage(window.location.hash));
      setTabState(parseRoute(window.location.hash).tab);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const offRunPage: Partial<Record<PageId, ReactNode>> = {
    signin: <SignInPage />,
    register: <RegisterPage />,
    workspace: <WorkspacePage />,
    history: <HistoryPage />,
    ask: <AskPage />,
    console: <AdminConsole />,
    account: <AccountPage />,
    privacy: <PrivacyPolicyPage />,
    terms: <TermsPage />,
    cookies: <CookiePolicyPage />,
  };
  const pageView = offRunPage[page];
  if (pageView) return <Suspense fallback={<PageFallback />}>{pageView}</Suspense>;

  const setTab = (t: TabId) => {
    if (runId) window.location.hash = buildHash(runId, t);
    else setTabState(t);
  };

  /** Show the events behind a number. */
  const openActivity = (filter: DockFilter) => {
    setActivityFilter(filter);
    setSheet("activity");
  };
  const goEvidenceForSlot = (slotId: string) => {
    setSlotFilter(slotId);
    setEvidenceSection("statements");
    setTab("evidence");
  };
  const goSources = () => {
    setEvidenceSection("sources");
    setTab("evidence");
  };
  const goSource = (sourceId: string) => {
    goSources();
    setTimeout(() => document.getElementById(`source-${sourceId}`)?.scrollIntoView({ block: "center" }), 60);
  };
  const goConflicts = () => setTab("conflicts");

  const counts: Partial<Record<TabId, string>> = {
    evidence: String(Object.keys(view.claims).length),
    conflicts: conflictBadge(view),
    challenge: String(Object.keys(view.challenges).length),
  };

  const nowText = view.nowReason || (running ? "Waiting for the first step..." : "No further steps.");

  return (
    <div className={`flex min-h-screen flex-col ${ev.isOpen ? "xl:pr-[32rem]" : ""}`}>
      <a href="#main-content" onClick={onAnchorClick("main-content")} className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-4 focus:text-brand">
        Skip to content
      </a>
      {/* The single polite announcement of what the run is doing; the visible "Now" text is not live. */}
      <div className="sr-only" role="status" aria-live="polite">
        {runId && run ? nowText : ""}
      </div>

      {USE_MOCK ? (
        <div className="mock-controls border-b border-warn-border bg-warn-bg px-4 py-2">
          <p className="font-bold text-warn-fg flex items-center gap-2" role="status">
            <Icon name="AlertTriangle" size={16} aria-hidden /> MOCK DATA: scripted fictional events in your browser, not a real research run.
          </p>
          <MockControls runId={runId} />
        </div>
      ) : null}

      {!runId && page === "landing" ? null : <AppHeader />}

      {view.failure || run?.status === "failed" ? (
        <div className="mx-auto w-full max-w-[1480px] px-4 pt-4 sm:px-6">
          <Banner tone="bad">
            {view.failure ? (
              <span className="mr-2">
                <StateChip spec={failureChip(view.failure.failure)} />
              </span>
            ) : null}
            Run failed:{" "}
            {view.failure ? view.failure.message : "no reason was recorded."} Stored
            data is still available below.
          </Banner>
        </div>
      ) : null}
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {runId && running && view.connection === "closed" && !error && !hydrating ? (
        <Banner tone="warn">
          The event stream is closed while the run is still running.{" "}
          <button type="button" className="underline font-semibold" onClick={reattach}>
            Reattach
          </button>
        </Banner>
      ) : null}
      {runId && view.connection === "connecting" && running ? (
        <Banner tone="warn" icon="RefreshCw">
          Reconnecting...
        </Banner>
      ) : null}

      <Main
        run={!!runId}
        className={runId ? "mx-auto w-full max-w-[90rem] flex-1 px-4 pb-28 outline-none sm:px-6 md:pb-16" : "flex-1 outline-none"}
      >
        {!runId ? (
          <Landing />
        ) : (
          <>
            <RunHeader
              run={run}
              usage={view.usage}
              sourceCount={
                view.review ? (view.review.papers ?? []).filter((p) => groupOf(p) === "read").length : Object.keys(view.sources).length
              }
              stopping={stopping}
              onStop={() => void stop()}
              onOpenDetails={() => setSheet("details")}
              onOpenActivity={() => openActivity("all")}
              onOpenSources={goSources}
              onAsk={() => setSheet("ask")}
            />
            <div className="mt-6 min-h-screen">
              <CenterTabs
                active={tab}
                onChange={setTab}
                counts={counts}
                renderPanel={(id) => {
                  if (hydrating) return <SkeletonLines rows={6} label="Loading run state..." />;
                  switch (id) {
                    case "report":
                      return <ReportPanel onOpenMeter={openActivity} onOpenSlot={goEvidenceForSlot} onOpenConflicts={goConflicts} />;
                    case "matrix":
                      return <MatrixPanel onOpenClaims={goEvidenceForSlot} onOpenConflicts={goConflicts} onOpenSource={goSource} />;
                    case "evidence":
                      return (
                        <EvidenceTab
                          section={evidenceSection}
                          onSection={setEvidenceSection}
                          slotFilter={slotFilter}
                          onSlotFilter={setSlotFilter}
                        />
                      );
                    case "conflicts":
                      return <ConflictsPanel />;
                    case "challenge":
                      return <ChallengePanel />;
                  }
                }}
              />
            </div>
          </>
        )}
      </Main>

      {runId ? (
        <>
          <BottomTabBar active={tab} onChange={setTab} counts={counts} />
          <Dialog isOpen={sheet === "details"} onClose={() => setSheet(null)} title="Run details" placement="right">
            <RunDetails onOpenMeter={(k: MeterKind) => openActivity(k)} />
          </Dialog>
          <Dialog isOpen={sheet === "ask"} onClose={() => setSheet(null)} title="Ask or search this research" placement="right">
            <AskPanel
              key={runId}
              onReading={() => {
                setSheet(null);
                setTab("report");
              }}
              onOpenClaim={(id) => {
                setSheet(null);
                ev.open([id]);
              }}
            />
          </Dialog>
          <Dialog isOpen={sheet === "activity"} onClose={() => setSheet(null)} title="Activity log" placement="right">
            <ActivityTimeline
              timeline={view.timeline}
              startedAt={run?.started_at}
              filter={activityFilter}
              onFilter={setActivityFilter}
              onOpenClaim={(id) => {
                setSheet(null);
                ev.open([id]);
              }}
              onOpenSource={(id) => {
                setSheet(null);
                goSource(id);
              }}
            />
          </Dialog>
        </>
      ) : null}
      <EvidenceDrawer />
      <CookieBanner />
    </div>
  );
}

/** Application shell: one header, the run with its five views, and the evidence, details and activity drawers. */
export function AppShell() {
  return (
    <EvidenceProvider>
      <Shell />
    </EvidenceProvider>
  );
}
