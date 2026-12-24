/** The mark: three bearings crossing at one fix. Drawn from tokens, so it follows the theme. */
export function BrandMark({ size = 20 }: { size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" strokeLinecap="round" aria-hidden="true" className="shrink-0">
      <path stroke="var(--color-text)" strokeWidth="2" d="M3 4 14.5 11M3 20 14.5 11M21 21 14.5 11" />
      <circle cx="14.5" cy="11" r="4" strokeWidth="2.5" stroke="var(--color-brand)" fill="var(--color-surface)" />
    </svg>
  );
}

export function Brand() {
  return (
    <a href="#/" className="flex shrink-0 items-center gap-2 text-lg font-bold tracking-tight text-text">
      <BrandMark />
      Sarvam
    </a>
  );
}
