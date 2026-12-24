import { useEffect, useRef, useState } from "react";
import { THEMES, type Theme, getTheme, setTheme } from "../../lib/theme";
import { useAuth } from "../../state/useAuth";
import { Icon } from "../ui/Icon";

const THEME_LABEL: Record<Theme, string> = { system: "Match device", light: "Light", dark: "Dark" };
const ITEM = "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm text-text hover:bg-surface-2";

/** Who is signed in, their account, the theme and sign out, behind one button. */
export function UserMenu() {
  const { user, logout } = useAuth();
  const [theme, setThemeState] = useState<Theme>(getTheme);
  const ref = useRef<HTMLDetailsElement>(null);

  // A native <details> does not close by itself on an outside click or Escape.
  useEffect(() => {
    const close = () => ref.current?.removeAttribute("open");
    const onPointer = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) close();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !ref.current?.open) return;
      close();
      ref.current.querySelector("summary")?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  if (!user) return null;
  return (
    <details ref={ref} className="relative">
      <summary
        aria-label={`Menu for ${user.display_name}`}
        className="flex h-9 w-9 cursor-pointer list-none items-center justify-center rounded-full bg-accent text-sm font-bold text-brand hover:bg-brand hover:text-on-brand pointer-coarse:h-11 pointer-coarse:w-11 [&::-webkit-details-marker]:hidden"
      >
        {user.display_name.charAt(0).toUpperCase()}
      </summary>
      <div className="absolute right-0 top-full z-40 mt-2 w-64 rounded-card border border-border-hairline bg-surface p-1.5 shadow-elevation">
        <div className="border-b border-border-hairline px-2.5 pb-2.5 pt-1.5">
          <p className="truncate text-sm font-semibold text-text">{user.display_name}</p>
          <p className="truncate text-sm text-text-muted">{user.email}</p>
        </div>
        <a href="#/account" className={`${ITEM} mt-1.5`} onClick={() => ref.current?.removeAttribute("open")}>
          <Icon name="User" size={16} className="text-text-muted" aria-hidden /> Account
        </a>
        {user.role === "admin" ? (
          <a href="#/admin" className={ITEM}>
            <Icon name="Shield" size={16} className="text-text-muted" aria-hidden /> Admin
          </a>
        ) : null}
        <fieldset className="my-1.5 border-y border-border-hairline px-2.5 py-2.5">
          <legend className="sr-only">Theme</legend>
          <div className="flex flex-col gap-1.5">
            {THEMES.map((t) => (
              <label key={t} className="flex cursor-pointer items-center gap-2.5 text-sm text-text">
                <input
                  type="radio"
                  name="theme"
                  checked={theme === t}
                  className="accent-brand"
                  onChange={() => {
                    setTheme(t);
                    setThemeState(t);
                  }}
                />
                {t === "system" ? `Theme: ${THEME_LABEL[t].toLowerCase()}` : THEME_LABEL[t]}
              </label>
            ))}
          </div>
        </fieldset>
        <button type="button" className={ITEM} onClick={() => void logout()}>
          <Icon name="LogOut" size={16} className="text-text-muted" aria-hidden /> Sign out
        </button>
      </div>
    </details>
  );
}
