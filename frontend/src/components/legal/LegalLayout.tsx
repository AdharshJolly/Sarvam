import { Children, isValidElement, useEffect, useState, type ReactNode } from "react";
import { ThemeToggle } from "../layout/ThemeToggle";

/** Last time the three legal pages were reviewed against the code. Update it when their content changes. */
export const LEGAL_UPDATED = "5 November 2026";

const DOCS = [
  { href: "#/privacy", label: "Privacy" },
  { href: "#/terms", label: "Terms" },
  { href: "#/cookies", label: "Cookies" },
] as const;

const slug = (title: string) => title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");

function sectionTitles(children: ReactNode): string[] {
  const titles: string[] = [];
  Children.forEach(children, (child) => {
    if (isValidElement<{ title?: string }>(child) && typeof child.props.title === "string") titles.push(child.props.title);
  });
  return titles;
}

/** Highlights the section nearest the top of the viewport. */
function useActiveSection(ids: string[]) {
  const [active, setActive] = useState(ids[0] ?? "");
  const key = ids.join("|");
  useEffect(() => {
    const els = ids.map((id) => document.getElementById(id)).filter((e): e is HTMLElement => e !== null);
    if (els.length === 0 || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        const hit = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (hit) setActive(hit.target.id);
      },
      { rootMargin: "-10% 0px -75% 0px" },
    );
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return active;
}

/** A document page: title block, a sticky contents column, and a readable text column. */
export function LegalLayout({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  const titles = sectionTitles(children);
  const ids = titles.map(slug);
  const active = useActiveSection(ids);
  const here = DOCS.find((d) => d.label === title || title.startsWith(d.label))?.href;

  return (
    <div className="min-h-screen bg-bg">
      <header className="border-b border-border-hairline">
        <div className="mx-auto flex w-full max-w-[72rem] flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-4 sm:px-6">
          <a href="#/" className="font-heading text-lg font-bold tracking-tight text-text">
            Sarvam
          </a>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
            <nav aria-label="Legal documents" className="flex items-center gap-1">
              {DOCS.map((d) => (
                <a
                  key={d.href}
                  href={d.href}
                  aria-current={d.href === here ? "page" : undefined}
                  className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                    d.href === here ? "bg-surface-2 text-text" : "text-text-muted hover:bg-surface hover:text-text"
                  }`}
                >
                  {d.label}
                </a>
              ))}
            </nav>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <div className="mx-auto grid w-full max-w-[72rem] gap-x-16 px-4 pb-20 pt-10 sm:px-6 sm:pt-14 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <aside className="lg:sticky lg:top-8 lg:self-start">
          <p className="text-sm text-text-muted">Last reviewed</p>
          <p className="text-sm font-semibold text-text">{LEGAL_UPDATED}</p>

          <nav aria-label="On this page" className="mt-6 hidden lg:block">
            <p className="text-sm font-semibold text-text">On this page</p>
            <ul className="mt-3 border-l border-border-hairline">
              {titles.map((t, i) => (
                <li key={t}>
                  <a
                    href={`#${ids[i]}`}
                    onClick={(e) => {
                      e.preventDefault();
                      document.getElementById(ids[i] ?? "")?.scrollIntoView({ behavior: "smooth", block: "start" });
                    }}
                    aria-current={active === ids[i] ? "location" : undefined}
                    className={`-ml-px block border-l-2 py-1.5 pl-4 text-sm transition-colors ${
                      active === ids[i]
                        ? "border-brand font-semibold text-text"
                        : "border-transparent text-text-muted hover:text-text"
                    }`}
                  >
                    {t}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </aside>

        <main className="min-w-0 max-lg:mt-8">
          <h1 className="font-heading text-4xl font-bold leading-[1.1] tracking-tight text-text sm:text-5xl">{title}</h1>
          <p className="mt-5 max-w-[60ch] text-lg leading-relaxed text-text-muted">{intro}</p>
          <div className="mt-12 max-w-[68ch] divide-y divide-border-hairline border-t border-border-hairline">{children}</div>
          <p className="mt-12 max-w-[68ch] text-sm text-text-muted">
            Questions about how your data is handled go to the operator of the deployment you use.{" "}
            <a href="#/" className="font-medium text-brand underline underline-offset-4">
              Back to Sarvam
            </a>
          </p>
        </main>
      </div>
    </div>
  );
}

export function LegalSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section id={slug(title)} className="scroll-mt-8 py-8">
      <h2 className="font-heading text-2xl font-bold tracking-tight text-text">{title}</h2>
      <div className="mt-4 space-y-4 text-base leading-[1.7] text-text-muted [&_a]:font-medium [&_a]:text-brand [&_a]:underline [&_a]:underline-offset-4 [&_li]:pl-1 [&_ul]:list-disc [&_ul]:space-y-3 [&_ul]:pl-5 [&_strong]:font-semibold [&_strong]:text-text">
        {children}
      </div>
    </section>
  );
}
