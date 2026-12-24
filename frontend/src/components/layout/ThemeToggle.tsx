import { useState } from "react";
import { THEMES, type Theme, getTheme, setTheme } from "../../lib/theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";

const ICON = { light: "Sun", dark: "Moon", system: "Monitor" } as const;

/** Cycles system, light and dark. Signed-in pages offer the same choice in the account menu. */
export function ThemeToggle() {
  const [theme, setThemeState] = useState<Theme>(getTheme);
  const next = () => {
    const n = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length] ?? "system";
    setTheme(n);
    setThemeState(n);
  };
  return (
    <Button
      size="icon"
      variant="ghost"
      onClick={next}
      aria-label={`Theme: ${theme}. Activate to change.`}
      title={`Theme: ${theme}`}
      icon={<Icon name={ICON[theme]} size={18} aria-hidden />}
    />
  );
}
