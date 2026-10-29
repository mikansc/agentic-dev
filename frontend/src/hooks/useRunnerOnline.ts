import { useQuery } from '@tanstack/react-query';
import { useContext } from 'react';
import { ProjectContext } from '../components/layout/ProjectLayout';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/**
 * Whether a runner is connected to the project. Reads the project that RUNNER_STATUS keeps up to date
 * (ProjectLayout's context inside a project page, the cached project otherwise).
 */
export function useRunnerOnline(projectId: string): boolean {
  const context = useContext(ProjectContext);
  const fromContext = context?.project.id === projectId ? context.project : undefined;
  const project = useQuery({
    queryKey: queryKeys.project(projectId),
    queryFn: () => api.getProject(projectId),
    enabled: !fromContext && Boolean(projectId),
  });
  return (fromContext ?? project.data)?.runner_online ?? false;
}
