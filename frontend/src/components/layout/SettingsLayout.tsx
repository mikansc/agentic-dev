import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { Outlet } from 'react-router';
import { useProjectStatusSync } from '../../hooks/useProjectStatusSync';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { useShell } from './ShellContext';

/** Live status of the selected project for the navbar; keyed by project so the WebSocket follows it. */
function SelectedProjectStatus({ projectId }: { projectId: string }) {
  const project = useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) });
  useProjectStatusSync(projectId, project.data);
  return null;
}

function NoProjectStatus() {
  const { setProjectStatus } = useShell();
  useEffect(() => setProjectStatus(null), [setProjectStatus]);
  return null;
}

/** Account settings pages; the shell shows their sidebar, the navbar keeps the selected project. */
export function SettingsLayout() {
  const { projectId } = useSelectedProject();
  return (
    <>
      {projectId ? <SelectedProjectStatus key={projectId} projectId={projectId} /> : <NoProjectStatus />}
      <Outlet />
    </>
  );
}
