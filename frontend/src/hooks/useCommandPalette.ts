import { useEffect, useState } from 'react';

function isEditable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable;
}

/**
 * Global keyboard layer of the shell (feature 037, FR-015). Cmd/Ctrl-K toggles the command palette;
 * Escape closes it. Bare-key accelerators stay inert while a text field or contenteditable has focus.
 */
export function useCommandPalette(): { open: boolean; setOpen: (value: boolean) => void } {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setOpen((value) => !value);
        return;
      }
      if (event.key === 'Escape') {
        setOpen(false);
        return;
      }
      // Bare keys: ignore while editing text so the palette never steals typing.
      if (isEditable(event.target)) return;
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  return { open, setOpen };
}
