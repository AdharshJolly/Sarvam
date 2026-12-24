import { countNumber } from "../../lib/layout";
import { Icon, type IconName } from "../ui/Icon";
import { TABS, type TabId } from "./CenterTabs";

const TAB_ICON: Record<TabId, IconName> = {
  matrix: "Grid",
  evidence: "Search",
  conflicts: "Zap",
  challenge: "Swords",
  report: "FileText",
};

/**
 * Phone navigation (below md): the five research views as a bottom bar, the thumb-reach pattern for
 * five or fewer destinations. It controls the same tab state as the top tab list, which is hidden at
 * this width. Touch targets are at least 56px tall and the bar respects the device safe area.
 */
export function BottomTabBar({
  active,
  onChange,
  counts,
}: {
  active: TabId;
  onChange: (t: TabId) => void;
  counts: Partial<Record<TabId, string>>;
}) {
  return (
    <nav
      aria-label="Research views"
      className="no-print fixed inset-x-0 bottom-0 z-30 border-t border-border-strong bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      <ul className="grid grid-cols-5">
        {TABS.map((tab) => {
          const selected = active === tab.id;
          // Only open disagreements ask for attention; plain totals are on the views themselves.
          const open = counts[tab.id]?.endsWith("open") ? countNumber(counts[tab.id]) : null;
          return (
            <li key={tab.id}>
              <button
                type="button"
                aria-current={selected ? "page" : undefined}
                onClick={() => onChange(tab.id)}
                className={`flex min-h-14 w-full flex-col items-center justify-center gap-0.5 px-1 text-sm ${
                  selected ? "font-semibold text-brand" : "text-text-muted"
                }`}
              >
                <span className="relative">
                  <Icon name={TAB_ICON[tab.id]} size={20} aria-hidden />
                  {open ? (
                    <span className="tabular absolute -right-4 -top-2 rounded-full bg-bad-bg px-1.5 text-sm font-semibold leading-5 text-bad-fg">{open}</span>
                  ) : null}
                </span>
                {tab.label}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
