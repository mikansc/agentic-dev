import { useRef, type KeyboardEvent } from 'react';

/** Options of `useRovingTabIndex`. */
export interface RovingTabIndexOptions {
  /** Number of items in the group, in DOM order. */
  count: number;
  /** Selected item index; a negative or disabled index falls back to the first enabled item. */
  selectedIndex: number;
  /** Items that cannot receive focus nor be selected, such as disabled radios. */
  isDisabled?: (index: number) => boolean;
  /** Called after the arrows, `Home` or `End` move the focus (automatic activation). */
  onSelect: (index: number) => void;
}

/** Helpers returned by `useRovingTabIndex`. */
export interface RovingTabIndex {
  /** Ref callback for the item at `index`. */
  setItemRef: (index: number) => (element: HTMLElement | null) => void;
  /** `0` for the single tab stop, `-1` for every other item. */
  getTabIndex: (index: number) => number;
  /** Handles the WAI-ARIA keyboard navigation of a `radiogroup`/`listbox`. */
  handleKeyDown: (event: KeyboardEvent<HTMLElement>, index: number) => void;
}

/**
 * Roving `tabIndex` plus arrow/`Home`/`End` navigation shared by the
 * `radiogroup` and `listbox` selectors.
 *
 * Mirrors `SegmentedControl`: only the selected item (or the first enabled one
 * when nothing is selected) is in the Tab order, the arrows move circularly
 * and select the focused item, and disabled items are skipped. `Home` and
 * `End` jump to the first and last enabled items.
 */
export function useRovingTabIndex({
  count,
  selectedIndex,
  isDisabled,
  onSelect,
}: RovingTabIndexOptions): RovingTabIndex {
  const refs = useRef<Array<HTMLElement | null>>([]);
  const disabled = (index: number) => isDisabled?.(index) ?? false;
  const enabled = Array.from({ length: count }, (_, index) => index).filter((index) => !disabled(index));
  const activeIndex =
    selectedIndex >= 0 && selectedIndex < count && !disabled(selectedIndex) ? selectedIndex : (enabled[0] ?? -1);

  function getTabIndex(index: number) {
    return index === activeIndex ? 0 : -1;
  }

  function focusAndSelect(index: number | undefined) {
    if (index === undefined || disabled(index)) return;
    refs.current[index]?.focus();
    onSelect(index);
  }

  function move(from: number, step: 1 | -1) {
    if (enabled.length === 0) return;
    const position = enabled.indexOf(from);
    const base = position === -1 ? 0 : position;
    focusAndSelect(enabled[(base + step + enabled.length) % enabled.length]);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLElement>, index: number) {
    switch (event.key) {
      case 'ArrowRight':
      case 'ArrowDown':
        event.preventDefault();
        move(index, 1);
        break;
      case 'ArrowLeft':
      case 'ArrowUp':
        event.preventDefault();
        move(index, -1);
        break;
      case 'Home':
        event.preventDefault();
        focusAndSelect(enabled[0]);
        break;
      case 'End':
        event.preventDefault();
        focusAndSelect(enabled[enabled.length - 1]);
        break;
      default:
        break;
    }
  }

  return {
    setItemRef: (index) => (element) => {
      refs.current[index] = element;
    },
    getTabIndex,
    handleKeyDown,
  };
}
