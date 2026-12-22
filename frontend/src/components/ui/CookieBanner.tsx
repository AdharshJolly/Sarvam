import { useEffect, useState } from "react";
import { Button } from "./Button";

const STORAGE_KEY = "sarvam_cookie_consent";

/** One-time notice. Sarvam sets no cookies and has no optional storage, so there is nothing to opt into. */
export function CookieBanner() {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    try {
      if (!localStorage.getItem(STORAGE_KEY)) setVisible(true);
    } catch {
      // Storage is blocked; the notice stays hidden.
    }
  }, []);

  const dismiss = () => {
    try {
      localStorage.setItem(STORAGE_KEY, new Date().toISOString());
    } catch {
      // The notice may return next visit.
    }
    setVisible(false);
  };

  if (!visible) return null;

  return (
    <div
      role="region"
      aria-label="Browser storage notice"
      className="fixed bottom-4 left-1/2 z-50 w-[calc(100%-2rem)] max-w-3xl -translate-x-1/2 animate-enter sm:bottom-6"
    >
      <div className="flex flex-col gap-3 rounded-xl border border-border-hairline bg-surface p-4 text-sm shadow-elevation sm:flex-row sm:items-center sm:justify-between sm:gap-6">
        <p className="text-text">
          Sarvam sets no cookies. It keeps your sign-in and display settings in your browser, and nothing else.{" "}
          <a href="#/cookies" className="font-medium text-brand underline underline-offset-4">
            See what is stored
          </a>
        </p>
        <Button size="sm" onClick={dismiss} className="shrink-0 self-end sm:self-auto">
          Got it
        </Button>
      </div>
    </div>
  );
}
