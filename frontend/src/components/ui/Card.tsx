import type { HTMLAttributes } from "react";

export type CardPad = "none" | "xs" | "sm" | "md" | "lg";

const PAD: Record<CardPad, string> = {
  none: "",
  xs: "p-2",
  sm: "p-3",
  md: "p-4",
  lg: "p-6",
};

export interface CardProps extends HTMLAttributes<HTMLElement> {
  /** The element to render. A "button" card is a whole-card click target. */
  as?: "div" | "section" | "article" | "li" | "button";
  pad?: CardPad;
  /** Adds a hover border and fill; use for clickable cards. */
  interactive?: boolean;
}

/** The single surface used for grouped content: hairline border, 10px radius, surface fill.
 * State is never a coloured edge; put a StateChip inside instead. */
export function Card({
  as = "div",
  pad = "none",
  interactive = false,
  className = "",
  children,
  ...props
}: CardProps) {
  const classes = [
    "rounded-card border border-border-hairline bg-surface",
    interactive ? "transition-colors hover:border-border-strong hover:bg-surface-2" : "",
    PAD[pad],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  if (as === "button") {
    return (
      <button type="button" className={classes} {...props}>
        {children}
      </button>
    );
  }
  const Tag = as;
  return (
    <Tag className={classes} {...props}>
      {children}
    </Tag>
  );
}
