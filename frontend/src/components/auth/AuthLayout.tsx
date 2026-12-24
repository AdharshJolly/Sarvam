import type { ReactNode } from "react";
import { AppHeader } from "../layout/AppHeader";

/** One narrow column under the shared header, for signing in, registering and pages that need an account. */
export function AuthLayout({ title, intro, children, footer }: { title: string; intro: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-bg text-text">
      <AppHeader />
      <main className="mx-auto w-full max-w-sm flex-1 px-4 py-12 sm:py-20">
        <h1 className="balance text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
        <p className="mt-2 text-text-muted">{intro}</p>
        <div className="mt-8">{children}</div>
        {footer ? <div className="mt-8 border-t border-border-hairline pt-6 text-sm text-text-muted">{footer}</div> : null}
      </main>
    </div>
  );
}
