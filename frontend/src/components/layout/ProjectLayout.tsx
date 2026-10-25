import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { createContext, useContext, useEffect, useState } from 'react';
import { Outlet, useLocation, useParams } from 'react-router';
import styled from 'styled-components';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { queryKeys, useWebSocket } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { ErrorText, Muted } from '../../styles/ui';
import type { Project, TaskCard } from '../../types/api';
import { ProjectNotFound } from '../projects/ProjectNotFound';
import { LogViewer } from '../terminal/LogViewer';
import { useShell } from './ShellContext';

export interface ProjectContextValue {
  project: Project;
  connected: boolean;
  openCard: (card: TaskCard) => void;
}

const ProjectDescription = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  white-space: pre-line;
  overflow-wrap: anywhere;
`;

export const ProjectContext = createContext<ProjectContextValue | null>(null);

export function useProjectContext(): ProjectContextValue {
  const value = useContext(ProjectContext);
  if (!value) throw new Error('useProjectContext must be used inside ProjectLayout');
  return value;
}

/** Loads the project in the URL, keeps its WebSocket open and hosts the log viewer for every page. */
export function ProjectLayout() {
  const { projectId = '' } = useParams();
  const { pathname } = useLocation();
  const project = useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) });
  const { connected } = useWebSocket(projectId);
  const { ready, touch, remove } = useRecentProjects(undefined);
  const { setProjectStatus } = useShell();
  const [openCard, setOpenCard] = useState<TaskCard | null>(null);
  const notFound = isAxiosError(project.error) && project.error.response?.status === 404;
  const loaded = project.data;

  useEffect(() => setOpenCard(null), [pathname]);

  useEffect(() => {
    if (!ready) return;
    if (loaded) touch(projectId);
    else if (notFound) remove(projectId);
  }, [ready, loaded, notFound, projectId, touch, remove]);

  useEffect(() => {
    setProjectStatus(loaded ? { project: loaded, connected } : null);
  }, [loaded, connected, setProjectStatus]);
  useEffect(() => () => setProjectStatus(null), [setProjectStatus]);

  if (notFound) return <ProjectNotFound />;
  if (project.error) return <ErrorText>{errorMessage(project.error)}</ErrorText>;
  if (!loaded) return <Muted>Carregando projeto…</Muted>;

  return (
    <ProjectContext.Provider value={{ project: loaded, connected, openCard: setOpenCard }}>
      <header>
        <h1 style={{ margin: 0, fontSize: 20 }}>{loaded.name}</h1>
        {loaded.description?.trim() && (
          <ProjectDescription data-testid="project-description">{loaded.description}</ProjectDescription>
        )}
      </header>
      <Outlet />
      {openCard && <LogViewer key={openCard.id} card={openCard} onClose={() => setOpenCard(null)} />}
    </ProjectContext.Provider>
  );
}
