import { type ChipSpec } from "./chips";
import { Icon } from "./Icon";
import { useReadingMode } from "../../lib/readingMode";

/** State = colour + icon + text, never colour alone. Chips are at least 14 px. */
export function StateChip({ spec, large = false }: { spec: ChipSpec; large?: boolean }) {
  const detailed = useReadingMode() === "detailed";
  const showRaw = detailed && spec.raw && spec.raw.toLowerCase() !== spec.label.toLowerCase();
  const isLucide = typeof spec.icon === 'string' && spec.icon.length > 2; // naive check

  // Generate tailwind classes based on tone
  let colorClasses = "";
  switch (spec.tone) {
    case "ok":
      colorClasses = "text-ok-fg bg-ok-bg";
      break;
    case "warn":
      colorClasses = "text-warn-fg bg-warn-bg";
      break;
    case "bad":
      colorClasses = "text-bad-fg bg-bad-bg";
      break;
    case "info":
      colorClasses = "text-info-fg bg-info-bg";
      break;
    case "brand":
      colorClasses = "text-brand bg-accent";
      break;
    case "muted":
    default:
      colorClasses = "text-text-muted bg-surface-2";
      break;
  }

  return (
    <span
      title={spec.hint || undefined}
      className={`inline-flex w-fit items-center gap-1.5 rounded font-sans font-semibold ${
        large ? "px-2.5 py-1.5 text-base" : "px-1.5 py-1 text-sm"
      } ${colorClasses}`}
    >
      {isLucide ? (
        <Icon name={spec.icon} size={large ? 18 : 14} aria-hidden />
      ) : (
        <span aria-hidden="true" className="font-mono font-bold leading-none">{spec.icon}</span>
      )}
      <span className="leading-none">{spec.label}</span>
      {showRaw ? <span className="font-mono text-sm font-normal opacity-70">({spec.raw})</span> : null}
    </span>
  );
}
