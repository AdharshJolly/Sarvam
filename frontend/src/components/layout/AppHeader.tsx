import { useAuth } from "../../state/useAuth";
import { Brand } from "../ui/Brand";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

export type NavId = "workspace" | "history" | "ask";

const NAV: ReadonlyArray<{ id: NavId; href: string; label: string }> = [
  { id: "workspace", href: "#/workspace", label: "New research" },
  { id: "history", href: "#/history", label: "History" },
  { id: "ask", href: "#/ask", label: "Ask" },
];

/** The one top bar, the same on every page: brand, three destinations, and the account menu. */
export function AppHeader({ current }: { current?: NavId }) {
  const { user, token, loading } = useAuth();
  // A stored sign-in is still being checked: show neither set of links, so nothing flashes.
  const checking = loading && !!token;
  return (
    <header className="app-header no-print sticky top-0 z-30 border-b border-border-hairline bg-surface">
      <div className="mx-auto flex h-14 w-full max-w-[90rem] items-center gap-4 px-4 sm:gap-8 sm:px-6">
        <Brand />
        {user ? (
          <nav aria-label="Main" className="flex min-w-0 items-center gap-1 text-sm">
            {NAV.map((n) => (
              <a
                key={n.id}
                href={n.href}
                aria-current={current === n.id ? "page" : undefined}
                className={`whitespace-nowrap rounded-md px-2 py-2 font-medium transition-colors sm:px-3 ${
                  current === n.id ? "bg-surface-2 text-text" : "text-text-muted hover:bg-surface-2 hover:text-text"
                }`}
              >
                {n.label}
              </a>
            ))}
          </nav>
        ) : null}
        <div className="ml-auto flex items-center gap-2">
          {user ? (
            <UserMenu />
          ) : checking ? null : (
            <>
              <ThemeToggle />
              <a href="#/signin" className="rounded-md px-3 py-2 text-sm font-semibold text-text hover:bg-surface-2">
                Sign in
              </a>
              <a href="#/register" className="rounded-lg bg-brand px-3.5 py-2 text-sm font-semibold text-on-brand hover:bg-brand/90 max-sm:hidden">
                Create account
              </a>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
