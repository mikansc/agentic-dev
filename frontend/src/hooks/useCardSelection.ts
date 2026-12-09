import { useCallback, useEffect, useState } from 'react';

export interface CardSelection {
  active: boolean;
  selectedIds: Set<string>;
  count: number;
  start: () => void;
  stop: () => void;
  toggle: (id: string) => void;
  clear: () => void;
  isSelected: (id: string) => boolean;
  /** Select every visible card (feature 038, FR-017). */
  selectAll: (ids: string[]) => void;
  /** Select the range between `pivotId` and `id` within `ids` (shift-select). */
  selectRange: (pivotId: string, id: string, ids: string[]) => void;
}

/** Multi-select state for the board (feature 037, FR-016); resets whenever the board changes. */
export function useCardSelection(resetKey: string): CardSelection {
  const [active, setActive] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  useEffect(() => {
    setActive(false);
    setSelectedIds(new Set());
  }, [resetKey]);

  const toggle = useCallback((id: string) => {
    setSelectedIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);
  const clear = useCallback(() => setSelectedIds(new Set()), []);
  const start = useCallback(() => setActive(true), []);
  const stop = useCallback(() => {
    setActive(false);
    setSelectedIds(new Set());
  }, []);
  const isSelected = useCallback((id: string) => selectedIds.has(id), [selectedIds]);
  const selectAll = useCallback((ids: string[]) => setSelectedIds(new Set(ids)), []);
  const selectRange = useCallback((pivotId: string, id: string, ids: string[]) => {
    const start = ids.indexOf(pivotId);
    const end = ids.indexOf(id);
    if (start === -1 || end === -1) return;
    const [from, to] = start <= end ? [start, end] : [end, start];
    setSelectedIds((previous) => {
      const next = new Set(previous);
      for (let i = from; i <= to; i += 1) {
        const cardId = ids[i];
        if (cardId !== undefined) next.add(cardId);
      }
      return next;
    });
  }, []);

  return { active, selectedIds, count: selectedIds.size, start, stop, toggle, clear, isSelected, selectAll, selectRange };
}
