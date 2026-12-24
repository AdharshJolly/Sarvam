import type { Run } from "@contracts/types";
import { Icon } from "./ui/Icon";

/**
 * Whether a run searched the web or replays a recording. Shown on every run. Only a live run that is
 * still going pulses; a replay is never worded or coloured like a live one.
 */
export function ModeBadge({ mode, pulsing = false, iconOnly = false }: { mode: Run["mode"] | null; pulsing?: boolean; iconOnly?: boolean }) {
  const label = mode === "REPLAY" ? "REPLAY (recorded)" : (mode ?? "NO RUN");
  const text = mode === "REPLAY" ? "Replay of a recorded run" : mode === "LIVE" ? "Live run" : "No run";
  const running = mode === "LIVE" && pulsing;
  return (
    <span
      role="status"
      aria-label={`Run mode: ${label}`}
      className={`inline-flex w-fit items-center gap-1.5 text-sm font-semibold ${
        mode === "REPLAY" ? "rounded bg-warn-bg px-1.5 py-0.5 text-warn-fg" : running ? "text-ok-fg" : "text-text"
      }`}
    >
      {running ? (
        <span className="pulse-dot" aria-hidden="true" />
      ) : (
        <Icon name={mode === "REPLAY" ? "RotateCcw" : mode === "LIVE" ? "Globe" : "Circle"} size={14} aria-hidden />
      )}
      {iconOnly ? null : text}
    </span>
  );
}
