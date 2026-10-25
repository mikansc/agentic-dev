import { useCallback, useEffect, useState } from 'react';
import { readSidebarCollapsed, writeSidebarCollapsed } from '../services/preferences';
import { useCurrentUsername } from './useCurrentUsername';

const NARROW = '(max-width: 760px)';

function initial(username: string): boolean {
  // Without a saved choice, narrow screens start collapsed.
  return readSidebarCollapsed(username) ?? window.matchMedia?.(NARROW).matches ?? false;
}

/** Collapsed state of the project sidebar, remembered per user in this browser. */
export function useSidebarCollapsed(): [boolean, () => void] {
  const { username } = useCurrentUsername();
  const [collapsed, setCollapsed] = useState(() => initial(username));

  useEffect(() => setCollapsed(initial(username)), [username]);

  const toggle = useCallback(() => {
    setCollapsed((current) => {
      writeSidebarCollapsed(username, !current);
      return !current;
    });
  }, [username]);

  return [collapsed, toggle];
}
