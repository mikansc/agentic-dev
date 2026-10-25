import { useCallback, useEffect, useMemo, useState } from 'react';
import { readRecent, RECENT_CHANGED_EVENT, recentProjectsKey, removeRecent, touchRecent } from '../services/preferences';
import type { Project } from '../types/api';
import { useCurrentUsername } from './useCurrentUsername';

/** Recently opened projects of the current user, most recent first, limited to projects that still exist. */
export function useRecentProjects(projects: Project[] | undefined): {
  recent: Project[];
  /** False until the current user is known; writes before that would land under the anonymous key. */
  ready: boolean;
  touch: (projectId: string) => void;
  remove: (projectId: string) => void;
} {
  const { username, ready } = useCurrentUsername();
  const [ids, setIds] = useState(() => readRecent(username));

  useEffect(() => {
    const reload = () => setIds(readRecent(username));
    reload();
    // Changes made elsewhere in this tab, and in other tabs of the same browser.
    const onStorage = (e: StorageEvent) => e.key === recentProjectsKey(username) && reload();
    window.addEventListener(RECENT_CHANGED_EVENT, reload);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(RECENT_CHANGED_EVENT, reload);
      window.removeEventListener('storage', onStorage);
    };
  }, [username]);

  const touch = useCallback((projectId: string) => touchRecent(username, projectId), [username]);
  const remove = useCallback((projectId: string) => removeRecent(username, projectId), [username]);

  const recent = useMemo(() => {
    const byId = new Map((projects ?? []).map((p) => [p.id, p]));
    return ids.flatMap((id) => byId.get(id) ?? []);
  }, [ids, projects]);

  return { recent, ready, touch, remove };
}
