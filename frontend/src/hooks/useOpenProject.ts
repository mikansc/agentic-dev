import { useCallback } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { isSettingsPath, switchProjectPath } from '../routes/paths';
import { useRecentProjects } from './useRecentProjects';

/**
 * Opens a project picked in the navbar: in the settings area it only becomes the selected project
 * (top of the recents), elsewhere it navigates to the same section of that project.
 */
export function useOpenProject(): (projectId: string) => void {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { ready, touch } = useRecentProjects(undefined);

  return useCallback(
    (projectId: string) => {
      if (!isSettingsPath(pathname)) {
        void navigate(switchProjectPath(pathname, projectId));
        // Writes before the user is known would land under the anonymous key.
      } else if (ready) {
        touch(projectId);
      }
    },
    [pathname, navigate, ready, touch],
  );
}
