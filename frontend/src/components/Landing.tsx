import { useEffect, useState } from "react";
import { useAuth } from "../state/useAuth";
import { ThemeToggle } from "./layout/ThemeToggle";
import { Icon } from "./ui/Icon";
import { InteractiveReportMock } from "./landing/InteractiveReportMock";
import { QuoteGuardVisualizer } from "./landing/QuoteGuardVisualizer";
import { RunPipelineScrolly } from "./landing/RunPipelineScrolly";
import { TriangulationStation } from "./landing/TriangulationStation";

const PRIMARY =
  "inline-flex items-center gap-2 rounded-lg bg-brand px-6 py-3 text-sm font-semibold text-on-brand transition-opacity hover:opacity-90";
const SECONDARY =
  "inline-flex items-center rounded-lg border border-border-strong px-5 py-3 text-sm font-semibold text-text transition-colors hover:bg-surface-2";
const H2 = "font-heading text-3xl font-bold leading-tight tracking-tight text-text sm:text-4xl";
const SECTION = "grid gap-8 border-t border-border-hairline py-12 sm:py-16 lg:grid-cols-[1fr_1.4fr] lg:gap-16";

const LIMITS = [
  {
    term: "A real quote can come from a wrong source.",
    body: "The quote guard proves the words exist in the page. It cannot prove the page is right.",
    icon: "AlertTriangle" as const,
  },
  {
    term: "It can only read what search finds.",
    body: "Paywalled and private material is out of reach, and coverage depends on the search provider.",
    icon: "Search" as const,
  },
  {
    term: "Sometimes the answer is “not enough evidence.”",
    body: "That is the product working, and the gaps are named so you know where to look next.",
    icon: "ShieldCheck" as const,
  },
  {
    term: "A replay is not a live run.",
    body: "Recorded runs are labelled as replays everywhere they appear.",
    icon: "Clock" as const,
  },
] as const;

const FAQ = [
  {
    q: "Where does my question go?",
    a: "To a search provider and a language-model provider, so Sarvam can find and read sources. Your account details are not sent.",
    link: true,
  },
  {
    q: "Is a result live or a replay?",
    a: "Every run is labelled. A recorded run is marked as a replay wherever it appears and is never presented as live.",
    link: false,
  },
  {
    q: "What does a run cost?",
    a: "Each run records its own cost, token counts and duration in the run record, so you can see what it spent.",
    link: false,
  },
  {
    q: "What if sources disagree?",
    a: "Sarvam shows the conflicting figures side by side with where each came from. It does not average them or pick one.",
    link: false,
  },
  {
    q: "Can it be wrong?",
    a: "Yes. A quote can be real and still come from a wrong page. Check the cited passage for anything you will rely on.",
    link: false,
  },
] as const;

function Actions() {
  const { user } = useAuth();
  const remember = () => sessionStorage.setItem("sarvam_auth_redirect", "#/workspace");
  if (user) {
    return (
      <a href="#/workspace" className={PRIMARY}>
        <span>Enter Research Workspace</span>
        <Icon name="ArrowRight" size={16} aria-hidden />
      </a>
    );
  }
  return (
    <>
      <a href="#/signin" onClick={remember} className={PRIMARY}>
        <span>Start a research inquiry</span>
        <Icon name="ArrowRight" size={16} aria-hidden />
      </a>
      <a href="#/register" onClick={remember} className={SECONDARY}>
        Create account
      </a>
    </>
  );
}

const SECTIONS = [
  { id: "how", label: "How it works" },
  { id: "stops", label: "When it stops" },
  { id: "limits", label: "Limits" },
  { id: "faq", label: "Questions" },
] as const;

export function Landing() {
  const { user } = useAuth();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <div className="mx-auto w-full max-w-[1360px] px-4 sm:px-6 lg:px-10">
      <header
        className={`sticky top-0 z-40 flex items-center justify-between gap-6 bg-bg py-3 transition-colors ${
          scrolled ? "border-b border-border-hairline" : "border-b border-transparent"
        }`}
      >
        <a href="#/" className="font-heading text-lg font-bold tracking-tight text-text">
          Sarvam
        </a>
        <nav aria-label="Page sections" className="hidden items-center gap-1 text-sm md:flex">
          {SECTIONS.map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              onClick={(e) => {
                e.preventDefault();
                document.getElementById(s.id)?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
              className="rounded-md px-3 py-2 font-medium text-text-muted transition-colors hover:bg-surface-2 hover:text-text"
            >
              {s.label}
            </a>
          ))}
        </nav>
        <nav aria-label="Account" className="flex items-center gap-3 text-sm">
          {user ? (
            <a href="#/workspace" className="font-semibold text-brand hover:underline">
              Workspace
            </a>
          ) : (
            <>
              <a href="#/signin" className="font-semibold text-text hover:underline">
                Sign in
              </a>
              <a href="#/register" className="rounded-lg bg-brand px-4 py-2 font-semibold text-on-brand hover:opacity-90">
                Create account
              </a>
            </>
          )}
        </nav>
      </header>

      <div>
        {/* 1. HERO SECTION */}
        <section className="grid items-center gap-10 py-12 sm:py-16 lg:grid-cols-[1fr_1.1fr] lg:gap-16">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-border-hairline bg-surface-2 px-3 py-1 text-sm font-semibold text-text-muted mb-6">
              <span className="h-2 w-2 rounded-full bg-brand" />
              <span>Evidence-First Autonomous Research Agent</span>
            </div>
            <h1 className="font-heading text-4xl font-bold leading-[1.05] tracking-tight text-text sm:text-5xl lg:text-6xl">
              Research that knows when it isn&apos;t done.
            </h1>
            <p className="mt-6 max-w-[52ch] text-lg leading-relaxed text-text-muted">
              For analysts and consultants who have to defend an answer. Sarvam answers only where independent sources agree.
              Every claim links to a stored passage and a verbatim quote. When the evidence falls short, it stops and says so.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Actions />
            </div>
          </div>
          <InteractiveReportMock />
        </section>

        {/* 2. QUOTE GUARD OPTICAL COMPARATOR */}
        <section className="border-t border-border-hairline py-12 sm:py-16">
          <div className="max-w-[700px] mb-8">
            <h2 className={H2}>No quote, no claim.</h2>
            <p className="mt-4 leading-relaxed text-text-muted text-base">
              A claim exists only if its quote appears word for word in a passage Sarvam stored. Citations come from stored
              IDs, never from links a model typed.
            </p>
          </div>
          <QuoteGuardVisualizer />
        </section>

        {/* 3. SCROLL-TRIGGERED 7-STEP RUN PIPELINE */}
        <section id="how" className="scroll-mt-16 border-t border-border-hairline py-12 sm:py-16">
          <div className="max-w-[700px] mb-8">
            <h2 className={H2}>How a run works.</h2>
            <p className="mt-4 leading-relaxed text-text-muted text-base">
              You ask one question. Sarvam works through the same steps every time, and each step leaves a record you can
              open.
            </p>
          </div>
          <RunPipelineScrolly />
        </section>

        {/* 4. TRIANGULATION ENGINE SIMULATOR */}
        <section id="stops" className="grid scroll-mt-16 items-center gap-10 border-t border-border-hairline py-12 sm:py-16 lg:grid-cols-[1.1fr_1fr] lg:gap-16">
          <TriangulationStation />
          <div>
            <h2 className={H2}>When sources don&apos;t cross, it stops.</h2>
            <p className="mt-4 max-w-[52ch] leading-relaxed text-text-muted">
              Whether to stop is decided by code, from stored coverage, open conflicts and challenge results. It is never
              the model&apos;s own confidence. Conflicting numbers are shown side by side, not averaged.
            </p>
            <div className="mt-6">
              <p className="inline-block rounded-lg border border-bad-border bg-bad-bg px-4 py-3 text-sm font-semibold text-bad-fg">
                Insufficient evidence: sources do not cross
                <span className="ml-2 font-normal">(illustrative)</span>
              </p>
            </div>
          </div>
        </section>

        {/* 5. LIMITS STATED PLAINLY */}
        <section id="limits" className={`${SECTION} scroll-mt-16`}>
          <div>
            <h2 className={H2}>Limits, stated plainly.</h2>
            <p className="mt-4 max-w-[44ch] leading-relaxed text-text-muted">
              A tool you can defend is one that tells you where it stops being reliable.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {LIMITS.map((l) => (
              <div key={l.term} className="rounded-xl border border-border-hairline bg-surface p-5 shadow-xs">
                <div className="flex items-center gap-2.5 text-brand">
                  <Icon name={l.icon} size={16} aria-hidden />
                  <h3 className="font-semibold text-text text-sm">{l.term}</h3>
                </div>
                <p className="mt-2.5 text-sm text-text-muted leading-relaxed">{l.body}</p>
              </div>
            ))}
          </div>
        </section>

        {/* 6. FAQ QUESTIONS */}
        <section id="faq" className={`${SECTION} scroll-mt-16`}>
          <h2 className={H2}>Questions.</h2>
          <div className="divide-y divide-border-hairline border-y border-border-hairline">
            {FAQ.map((f) => (
              <details key={f.q} className="group py-4">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-semibold text-text">
                  {f.q}
                  <span aria-hidden className="text-text-muted transition-transform group-open:rotate-45">
                    +
                  </span>
                </summary>
                <p className="mt-2 max-w-[60ch] leading-relaxed text-text-muted">
                  {f.a}
                  {f.link && (
                    <>
                      {" "}
                      <a href="#/privacy" className="font-medium text-brand underline underline-offset-4">
                        Read the Privacy page
                      </a>
                      .
                    </>
                  )}
                </p>
              </details>
            ))}
          </div>
        </section>

        {/* 7. FINAL ACTION SECTION */}
        <section className="border-t border-border-hairline py-14 sm:py-20">
          <h2 className={H2}>Ask a question you have to defend.</h2>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Actions />
          </div>
        </section>
      </div>

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-border-hairline py-6 text-sm text-text-muted">
        <p>© 2026 Sarvam</p>
        <nav aria-label="Legal" className="flex items-center gap-5">
          <a href="#/privacy" className="hover:text-text hover:underline">
            Privacy
          </a>
          <a href="#/terms" className="hover:text-text hover:underline">
            Terms
          </a>
          <a href="#/cookies" className="hover:text-text hover:underline">
            Cookies
          </a>
          <ThemeToggle />
        </nav>
      </footer>
    </div>
  );
}
