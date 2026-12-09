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

  return { active, selectedIds, count: selectedIds.size, start, stop, toggle, clear, isSelected };
}
