import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { createContext, useContext, useEffect, useState } from 'react';
import { Outlet, useLocation, useParams } from 'react-router';
import styled from 'styled-components';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { useProjectStatusSync } from '../../hooks/useProjectStatusSync';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { ErrorText, Muted } from '../../styles/ui';
import type { Project, TaskCard } from '../../types/api';
import { ToastProvider } from '../common/Toast';
import { CloneConfirmationModal } from '../projects/CloneConfirmationModal';
import { ProjectNotFound } from '../projects/ProjectNotFound';
import { LogViewer } from '../terminal/LogViewer';

export interface ProjectContextValue {
  project: Project;
  connected: boolean;
  openCard: (card: TaskCard) => void;
  /** Opens again the clone confirmation this tab closed without answering (epic 3a00a718, D12). */
  reviewClone?: () => void;
}

const ProjectDescription = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  white-space: pre-line;
  overflow-wrap: anywhere;
`;

const AccessWarning = styled.p`
  margin: 0;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.warning};
  color: ${({ theme }) => theme.colors.warning};
  font-size: 13px;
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
  // Informational only (FR-029): "unknown" (GitHub down, no authorization) shows nothing.
  const repoAccess = useQuery({
    queryKey: ['repositoryAccess', projectId],
    queryFn: () => api.getRepositoryAccess(projectId),
    enabled: Boolean(project.data),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
  const { ready, touch, remove } = useRecentProjects(undefined);
  const [openCard, setOpenCard] = useState<TaskCard | null>(null);
  const [cloneDismissed, setCloneDismissed] = useState<string | null>(null);
  const notFound = isAxiosError(project.error) && project.error.response?.status === 404;
  const loaded = project.data;
  const { connected } = useProjectStatusSync(projectId, loaded);

  useEffect(() => setOpenCard(null), [pathname]);

  useEffect(() => {
    if (!ready) return;
    if (loaded) touch(projectId);
    else if (notFound) remove(projectId);
  }, [ready, loaded, notFound, projectId, touch, remove]);

  if (notFound) return <ProjectNotFound />;
  if (project.error) return <ErrorText>{errorMessage(project.error)}</ErrorText>;
  if (!loaded) return <Muted>Carregando projeto…</Muted>;

  return (
    <ProjectContext.Provider
      value={{ project: loaded, connected, openCard: setOpenCard, reviewClone: () => setCloneDismissed(null) }}
    >
      <ToastProvider>
        <header>
          <h1 style={{ margin: 0, fontSize: 20 }}>{loaded.name}</h1>
          {loaded.description?.trim() && (
            <ProjectDescription data-testid="project-description">{loaded.description}</ProjectDescription>
          )}
        </header>
        {repoAccess.data === 'denied' && (
          <AccessWarning role="status">Você não tem acesso a este repositório no GitHub.</AccessWarning>
        )}
        <Outlet />
        {openCard && <LogViewer key={openCard.id} card={openCard} onClose={() => setOpenCard(null)} />}
        <CloneConfirmationModal projectId={projectId} dismissed={cloneDismissed} onDismiss={setCloneDismissed} />
      </ToastProvider>
    </ProjectContext.Provider>
  );
}
