import { useEffect, useState } from "react";
import { jumpTo } from "../lib/anchor";
import { useAuth } from "../state/useAuth";
import { ThemeToggle } from "./layout/ThemeToggle";
import { Icon } from "./ui/Icon";
import { Agreement } from "./landing/Agreement";
import { QuoteCheck } from "./landing/QuoteCheck";
import { ReportExcerpt } from "./landing/ReportExcerpt";
import { Brand } from "./ui/Brand";

const PRIMARY =
  "inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-3 font-semibold text-on-brand hover:bg-brand/90";
const SECONDARY =
  "inline-flex items-center rounded-lg border border-border-strong bg-surface px-5 py-3 font-semibold text-text hover:bg-surface-2";
const H2 = "balance text-3xl font-bold leading-tight tracking-tight text-text sm:text-4xl";
const SECTION = "scroll-mt-16 grid gap-8 py-14 sm:py-24 lg:grid-cols-[1fr_1.4fr] lg:gap-16";

const STEPS = [
  { title: "Plan", body: "Breaks your question into the points a defensible answer needs." },
  { title: "Find sources", body: "Searches the web and stores the pages it reads, so every later step points at the same text." },
  { title: "Extract evidence", body: "Pulls facts out of those pages, each with the quote it came from." },
  { title: "Check quotes", body: "Rejects any claim whose quote is not word for word on the stored page." },
  { title: "Check independence", body: "Groups sources that repeat each other, so ten copies of one report count as one." },
  { title: "Challenge", body: "Looks for evidence against its own findings, for a fixed number of rounds." },
  { title: "Decide to stop", body: "Code, not the model, checks what is covered. Then it writes the report or says what is missing." },
] as const;

const LIMITS = [
  {
    term: "A real quote can come from a wrong source.",
    body: "The quote guard proves the words exist in the page. It cannot prove the page is right.",
  },
  {
    term: "It can only read what search finds.",
    body: "Paywalled and private material is out of reach, and coverage depends on the search provider.",
  },
  {
    term: "Sometimes the answer is “not enough evidence.”",
    body: "That is the product working, and the gaps are named so you know where to look next.",
  },
  {
    term: "A replay is not a live run.",
    body: "Recorded runs are labelled as replays everywhere they appear.",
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
        <span>Start research</span>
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
        <Brand />
        <nav aria-label="Page sections" className="hidden items-center gap-1 text-sm md:flex">
          {SECTIONS.map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              onClick={(e) => {
                e.preventDefault();
                jumpTo(s.id);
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
              <a href="#/register" className="rounded-lg bg-brand px-3.5 py-2 font-semibold text-on-brand hover:bg-brand/90">
                Create account
              </a>
            </>
          )}
        </nav>
      </header>

      <main id="main-content">
        <section className="grid items-center gap-12 py-12 sm:py-20 lg:grid-cols-[1fr_1.1fr] lg:gap-16">
          <div>
            <h1 className="balance text-4xl font-bold leading-[1.05] tracking-tight text-text sm:text-5xl lg:text-6xl">
              Research that knows when it isn&apos;t done.
            </h1>
            <p className="mt-6 max-w-[52ch] text-lg leading-relaxed text-text-muted">
              For analysts and consultants who have to defend an answer. Every claim links to a quote on a stored page. When the
              evidence falls short, Sarvam stops and says so.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Actions />
            </div>
          </div>
          <ReportExcerpt />
        </section>

        <section className={SECTION}>
          <div>
            <h2 className={H2}>No quote, no claim.</h2>
            <p className="mt-4 max-w-[48ch] leading-relaxed text-text-muted">
              A claim exists only if its quote appears word for word on a page Sarvam stored. A close paraphrase is not enough. Links
              come from stored records, never from an address a model typed.
            </p>
          </div>
          <QuoteCheck />
        </section>

        <section id="how" className="scroll-mt-16 py-14 sm:py-24">
          <h2 className={H2}>How a run works.</h2>
          <p className="mt-4 max-w-[60ch] leading-relaxed text-text-muted">
            You ask one question. Sarvam works through the same steps every time, and each step leaves a record you can open.
          </p>
          <ol className="mt-10 grid gap-x-16 border-t border-border-hairline lg:grid-cols-2">
            {STEPS.map((s, i) => (
              <li key={s.title} className="grid grid-cols-[2rem_minmax(0,1fr)] gap-x-2 border-b border-border-hairline py-5">
                <span className="tabular font-semibold text-brand">{i + 1}</span>
                <span>
                  <span className="block font-semibold">{s.title}</span>
                  <span className="mt-1 block max-w-[52ch] text-text-muted">{s.body}</span>
                </span>
              </li>
            ))}
          </ol>
        </section>

        <section id="stops" className={`${SECTION} items-center`}>
          <div>
            <h2 className={H2}>When sources don&apos;t cross, it stops.</h2>
            <p className="mt-4 max-w-[48ch] leading-relaxed text-text-muted">
              Whether to stop is decided by code, from what is covered, what conflicts and what survived a challenge. It is never the
              model&apos;s own confidence. Conflicting numbers are shown side by side, not averaged.
            </p>
            <p className="mt-6 font-semibold text-bad-fg">
              Insufficient evidence <span className="font-normal text-text-muted">is a result it can give you, with the gaps named.</span>
            </p>
          </div>
          <Agreement />
        </section>

        <section id="limits" className={SECTION}>
          <div>
            <h2 className={H2}>Limits, stated plainly.</h2>
            <p className="mt-4 max-w-[44ch] leading-relaxed text-text-muted">
              A tool you can defend is one that tells you where it stops being reliable.
            </p>
          </div>
          <dl className="divide-y divide-border-hairline border-y border-border-hairline">
            {LIMITS.map((l) => (
              <div key={l.term} className="py-5">
                <dt className="font-semibold">{l.term}</dt>
                <dd className="mt-1 max-w-[60ch] leading-relaxed text-text-muted">{l.body}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="faq" className={SECTION}>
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

        <section className="py-14 sm:py-24">
          <h2 className={H2}>Ask a question you have to defend.</h2>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Actions />
          </div>
        </section>
      </main>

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
