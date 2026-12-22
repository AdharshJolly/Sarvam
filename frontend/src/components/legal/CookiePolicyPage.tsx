import { useState } from "react";
import { Button } from "../ui/Button";
import { LegalLayout, LegalSection } from "./LegalLayout";

interface StoredItem {
  key: string;
  where: "localStorage" | "sessionStorage";
  purpose: string;
  lasts: string;
  /** Preference keys can be cleared here; the sign-in token is cleared by signing out. */
  clearable: boolean;
}

const ITEMS: readonly StoredItem[] = [
  { key: "sarvam_token", where: "localStorage", purpose: "Keeps you signed in.", lasts: "Until you sign out or the session expires after 7 days", clearable: false },
  { key: "theme", where: "localStorage", purpose: "Remembers light or dark mode.", lasts: "Until cleared", clearable: true },
  { key: "sarvam-rail", where: "localStorage", purpose: "Remembers whether the side panel is open.", lasts: "Until cleared", clearable: true },
  { key: "sarvam.readingMode", where: "localStorage", purpose: "Remembers Simple or Detailed wording.", lasts: "Until cleared", clearable: true },
  { key: "sarvam_cookie_consent", where: "localStorage", purpose: "Remembers that you dismissed the storage notice.", lasts: "Until cleared", clearable: true },
  { key: "sarvam_auth_redirect", where: "sessionStorage", purpose: "Returns you to the right page after signing in.", lasts: "Until you close the tab", clearable: false },
  { key: "sarvam.digDeeperDraft", where: "sessionStorage", purpose: "Keeps an unsent follow-up question if you navigate away.", lasts: "Until you close the tab", clearable: false },
];

export function CookiePolicyPage() {
  const [cleared, setCleared] = useState(false);

  const clearPreferences = () => {
    try {
      for (const item of ITEMS) if (item.clearable) localStorage.removeItem(item.key);
      setCleared(true);
    } catch {
      setCleared(false);
    }
  };

  return (
    <LegalLayout
      title="Cookies and browser storage"
      intro="Sarvam sets no cookies. It uses your browser's storage for sign-in and display settings, listed below."
    >
      <LegalSection title="What is stored">
        <p>This is every key the app writes. Nothing here is shared with a third party or used for tracking.</p>
        <ul className="!list-none !pl-0 divide-y divide-border-hairline border-y border-border-hairline">
          {ITEMS.map((item) => (
            <li key={item.key} className="!pl-0 py-3">
              <p className="font-mono text-sm text-text">
                {item.key} <span className="font-sans text-text-muted">· {item.where}</span>
              </p>
              <p className="mt-1">{item.purpose}</p>
              <p className="text-sm">Lasts: {item.lasts.charAt(0).toLowerCase() + item.lasts.slice(1)}.</p>
            </li>
          ))}
        </ul>
        <p>
          The sign-in token is stored in local storage, not in a cookie. Any script running on this page could read it,
          which is why Sarvam adds no analytics or advertising scripts.
        </p>
      </LegalSection>

      <LegalSection title="Why there is no consent form">
        <p>
          Everything above is needed to sign you in or to remember a setting you chose. None of it tracks you, so the
          notice you saw at the bottom of the screen only informs you. It has no tracking option to switch off.
        </p>
      </LegalSection>

      <LegalSection title="Clear your settings">
        <p>
          This removes the display settings and the notice flag from this browser. It does not sign you out, and the
          notice may appear again.
        </p>
        <div className="flex flex-wrap items-center gap-4">
          <Button variant="secondary" onClick={clearPreferences}>
            Clear display settings
          </Button>
          <p role="status" className="text-sm font-medium text-ok-fg">
            {cleared ? "Display settings cleared." : ""}
          </p>
        </div>
        <p>
          To remove the sign-in token, sign out. To remove your account, use the <a href="#/account">Account page</a>. How
          your data is handled is on the <a href="#/privacy">Privacy page</a>.
        </p>
      </LegalSection>
    </LegalLayout>
  );
}
