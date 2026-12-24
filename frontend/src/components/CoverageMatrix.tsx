import type { CoverageCell, CoverageState, Dimension, DimensionRollup, EvidenceSlot } from "@contracts/types";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { coverageReasonText, rollupText, sourceCount } from "../lib/format";
import { type GridPos, firstCell, gridMove } from "../lib/grid";
import { Icon } from "./ui/Icon";
import { StateChip } from "./ui/StateChip";
import { useReadingMode } from "../lib/readingMode";
import { TONE_TEXT, coverageChip } from "./ui/chips";
import { term, termTitle } from "../lib/terms";

export interface SlotStats {
  sources: number;
  origins: number;
}

export type CellChange = "improved" | "worse" | "same" | "new";

export interface CoverageMatrixProps {
  dimensions: Dimension[];
  slots: EvidenceSlot[];
  cells: CoverageCell[];
  rollups: DimensionRollup[];
  stats: Record<string, SlotStats>;
  /** slot id -> change vs previous round (only when compare is on). */
  changes?: Record<string, CellChange>;
  selected: string | null;
  onSelect: (slotId: string | null) => void;
}

/**
 * Pages and independent sources behind a cell. The stored cell is what the verdict was decided on,
 * so it wins; the counts from this key point's own searches only fill in where no figure is stored.
 */
export function cellCounts(cell: CoverageCell | undefined, stats: SlotStats | undefined): SlotStats {
  const sources = sourceCount(cell?.reason);
  return {
    sources: sources ?? stats?.sources ?? 0,
    origins: sources === null ? (stats?.origins ?? cell?.independent_origins ?? 0) : (cell?.independent_origins ?? 0),
  };
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Slots whose state changed since the previous render flash once (a live state change, not decoration). */
function useFlashing(cells: CoverageCell[]): Set<string> {
  const prev = useRef<Map<string, CoverageState>>(new Map());
  const [flash, setFlash] = useState<Set<string>>(new Set());
  useEffect(() => {
    const changed = new Set<string>();
    for (const c of cells) {
      const before = prev.current.get(c.slot_id);
      if (before !== undefined && before !== c.state) changed.add(c.slot_id);
      prev.current.set(c.slot_id, c.state);
    }
    if (changed.size === 0) return;
    setFlash(changed);
    const t = setTimeout(() => setFlash(new Set()), 1300);
    return () => clearTimeout(t);
  }, [cells]);
  return flash;
}

/**
 * The coverage matrix: one row per dimension, one cell per evidence slot. It is an
 * ARIA grid with a roving tabindex, so Tab enters it once and the arrow keys move between cells.
 * Every cell shows its state as an icon and a word, and how many sources collapse into how many
 * independent origins.
 */
export function CoverageMatrix(p: CoverageMatrixProps) {
  const cellBySlot = new Map(p.cells.map((c) => [c.slot_id, c]));
  const rollupByDim = new Map(p.rollups.map((r) => [r.dimension_id, r]));
  const flashing = useFlashing(p.cells);
  const detailed = useReadingMode() === "detailed";

  const rows = useMemo(
    () => p.dimensions.map((dim) => ({ dim, slots: p.slots.filter((s) => s.dimension_id === dim.id) })),
    [p.dimensions, p.slots],
  );
  const rowLengths = useMemo(() => rows.map((r) => r.slots.length), [rows]);
  const positionOf = (slotId: string | null): GridPos | null => {
    if (!slotId) return null;
    for (let row = 0; row < rows.length; row++) {
      const col = rows[row]?.slots.findIndex((s) => s.id === slotId) ?? -1;
      if (col >= 0) return { row, col };
    }
    return null;
  };

  const [active, setActive] = useState<GridPos | null>(null);
  useEffect(() => {
    const pos = positionOf(p.selected);
    if (pos) setActive(pos);
  }, [p.selected]); // eslint-disable-line react-hooks/exhaustive-deps

  // The tab stop: the last focused cell, else the selected one, else the first (also after the plan changes).
  const stop = (() => {
    if (active && (rowLengths[active.row] ?? 0) > active.col) return active;
    return positionOf(p.selected) ?? firstCell(rowLengths);
  })();

  const refs = useRef<Map<string, HTMLButtonElement | null>>(new Map());
  const onKeyDown = (e: KeyboardEvent, pos: GridPos) => {
    const next = gridMove(rowLengths, pos, e.key, e.ctrlKey);
    if (!next) return;
    e.preventDefault();
    setActive(next);
    const slot = rows[next.row]?.slots[next.col];
    if (slot) refs.current.get(slot.id)?.focus();
  };

  return (
    <div role="grid" aria-label="Coverage matrix" className="flex flex-col gap-10">
      {rows.map(({ dim, slots }, row) => {
        const roll = rollupByDim.get(dim.id);
        return (
          <div key={dim.id} role="row" aria-label={`Dimension ${dim.name}`} className="flex flex-col gap-3">
            <div role="rowheader">
              <h3 className="text-lg font-semibold text-text">{dim.name}</h3>
              {roll ? (
                <p className="mt-0.5 max-w-[70ch] text-sm text-text-muted">
                  <span className={`font-semibold ${TONE_TEXT[coverageChip(roll.state).tone]}`}>{coverageChip(roll.state).label}.</span>{" "}
                  {rollupText(roll.state, roll.reason)}
                </p>
              ) : null}
            </div>

            <div role="none" className="grid gap-3 @2xl:grid-cols-2">
              {slots.map((s, col) => {
                const cell = cellBySlot.get(s.id);
                const st = cellCounts(cell, p.stats[s.id]);
                const change = p.changes?.[s.id];
                const chip = cell ? coverageChip(cell.state) : null;
                const selected = p.selected === s.id;
                const isStop = stop?.row === row && stop.col === col;
                const conflicts = cell?.open_conflicts ?? 0;
                return (
                  <div key={s.id} role="gridcell" aria-selected={selected}>
                    <button
                      ref={(el) => {
                        refs.current.set(s.id, el);
                      }}
                      type="button"
                      tabIndex={isStop ? 0 : -1}
                      aria-pressed={selected}
                      aria-label={`${s.name}: ${chip ? chip.label : "no data yet"}. ${plural(st.sources, "source")}, ${plural(
                        st.origins,
                        "independent origin",
                      )}${conflicts > 0 ? `, ${plural(conflicts, "unexplained disagreement")}` : ""}. Open details.`}
                      onClick={() => p.onSelect(selected ? null : s.id)}
                      onFocus={() => setActive({ row, col })}
                      onKeyDown={(e) => onKeyDown(e, { row, col })}
                      className={`matrix-cell flex h-full min-h-11 w-full flex-col gap-2 rounded-card border bg-surface p-4 text-left hover:border-border-strong ${
                        selected ? "border-brand ring-1 ring-brand" : "border-border-hairline"
                      } ${flashing.has(s.id) ? "anim-flash" : ""}`}
                    >
                      <span className="flex-1 text-base font-semibold leading-snug text-text">{s.name}</span>
                      <span className={`flex flex-wrap items-center gap-1.5 text-sm font-semibold ${chip ? TONE_TEXT[chip.tone] : "text-text-muted"}`}>
                        <Icon name={chip ? chip.icon : "Circle"} size={16} aria-hidden />
                        {chip ? chip.label : "No data yet"}
                        {detailed && cell ? <span className="font-normal">({cell.state})</span> : null}
                        {change ? (
                          <span className="ml-auto flex items-center gap-1 font-medium text-text-muted">
                            {change === "improved" ? <Icon name="TrendingUp" size={14} aria-hidden /> : null}
                            {change === "worse" ? <Icon name="TrendingDown" size={14} aria-hidden /> : null}
                            {change === "new" ? "New this round" : change === "same" ? "Unchanged" : change === "improved" ? "Improved" : "Worse"}
                          </span>
                        ) : null}
                      </span>
                      <span className="tabular text-sm text-text-muted">
                        {cell ? (
                          <>
                            {plural(st.sources, "page")}, {st.origins} {term("origin", st.origins)}
                          </>
                        ) : (
                          "Awaiting coverage analysis."
                        )}
                        {conflicts > 0 ? (
                          <span className="block font-semibold text-bad-fg">{plural(conflicts, "unexplained disagreement")}</span>
                        ) : null}
                      </span>
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/**
 * The same data as a plain table: the accessible alternative to the colour-coded grid, and the easier
 * form for reading exact numbers or scanning reasons.
 */
export function MatrixTable(p: CoverageMatrixProps) {
  const cellBySlot = new Map(p.cells.map((c) => [c.slot_id, c]));
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="sr-only">Coverage by key point</caption>
        <thead>
          <tr className="border-b border-border-hairline text-text-muted">
            {["Dimension", termTitle("slot"), "State", "Sources", termTitle("origin", 2), "Disagreements", "Reason"].map((h) => (
              <th key={h} scope="col" className="label p-2.5">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {p.dimensions.flatMap((dim) =>
            p.slots
              .filter((s) => s.dimension_id === dim.id)
              .map((s) => {
                const cell = cellBySlot.get(s.id);
                const st = cellCounts(cell, p.stats[s.id]);
                const selected = p.selected === s.id;
                return (
                  <tr key={s.id} className={`border-b border-border-hairline align-top ${selected ? "bg-surface-2" : ""}`}>
                    <td className="p-2.5 font-semibold">{dim.name}</td>
                    <td className="p-2.5">
                      <button
                        type="button"
                        aria-pressed={selected}
                        className="text-left underline hover:text-brand"
                        onClick={() => p.onSelect(selected ? null : s.id)}
                      >
                        {s.name}
                      </button>
                    </td>
                    <td className="p-2.5">{cell ? <StateChip spec={coverageChip(cell.state)} /> : "No data"}</td>
                    <td className="tabular p-2.5">{st.sources}</td>
                    <td className="tabular p-2.5">{st.origins}</td>
                    <td className="tabular p-2.5">{cell?.open_conflicts ?? 0}</td>
                    <td className="p-2.5 text-text-muted">{cell ? coverageReasonText(cell.reason) : "Awaiting coverage analysis."}</td>
                  </tr>
                );
              }),
          )}
        </tbody>
      </table>
    </div>
  );
}
