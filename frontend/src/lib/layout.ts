/** Width in CSS pixels from which side-by-side layouts fit. */
export const LG_MIN = 1024;

/** The first number in a count label such as "3" or "2 open", for compact badges. */
export function countNumber(label: string | undefined): number | null {
  const m = label ? /\d+/.exec(label) : null;
  return m ? Number(m[0]) : null;
}
