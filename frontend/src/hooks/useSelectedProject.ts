import { useQuery } from '@tanstack/react-query';
import { useLocation } from 'react-router';
import { isNotesPath, isRunnerPath, isSettingsPath, parseProjectPath } from '../routes/paths';
import { api } from '../services/api';
import type { Project } from '../types/api';
import { useRecentProjects } from './useRecentProjects';
import { queryKeys } from './useWebSocket';

/**
 * The project the navbar shows: the one in the URL on project pages, the most recent one that
 * still exists in the settings area and on the runner page (no fallback to the first project), none elsewhere.
 */
export function useSelectedProject(): { projectId: string | undefined; project: Project | undefined } {
  const { pathname } = useLocation();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const { recent } = useRecentProjects(projects.data);

  const outsideProjects = isSettingsPath(pathname) || isRunnerPath(pathname) || isNotesPath(pathname);
  const projectId = parseProjectPath(pathname)?.projectId ?? (outsideProjects ? recent[0]?.id : undefined);
  return { projectId, project: projects.data?.find((p) => p.id === projectId) };
}
