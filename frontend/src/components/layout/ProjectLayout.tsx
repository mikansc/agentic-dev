import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { useEffect, useState } from 'react';
import { Outlet, useLocation, useParams } from 'react-router';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { useProjectStatusSync } from '../../hooks/useProjectStatusSync';
import { queryKeys } from '../../hooks/useWebSocket';
import { parseProjectPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { ErrorText, LoadingState, Notice, Text, ToastProvider } from '../ui';
import type { TaskCard } from '../../types/api';
import { CloneConfirmationModal } from '../projects/CloneConfirmationModal';
import { ProjectNotFound } from '../projects/ProjectNotFound';
import { LogViewer } from '../terminal/LogViewer';
import { LocationBar } from './LocationBar';
import { ProjectContext } from './ProjectContext';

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

  const deniedLabels =
    repoAccess.data?.access === 'denied'
      ? repoAccess.data.repositories.filter((item) => item.access === 'denied').map((item) => item.label)
      : [];

  if (notFound) return <ProjectNotFound />;
  if (project.error) return <ErrorText>{errorMessage(project.error)}</ErrorText>;
  if (!loaded) return <LoadingState label="Carregando projeto…" />;

  return (
    <ProjectContext.Provider
      value={{ project: loaded, connected, openCard: setOpenCard, reviewClone: () => setCloneDismissed(null) }}
    >
      <ToastProvider>
        <header>
          <LocationBar project={loaded} section={parseProjectPath(pathname)?.section ?? 'board'} />
          {loaded.description?.trim() && (
            <Text
              as="p"
              $size="base"
              $tone="muted"
              $whiteSpace="pre-line"
              $overflowWrap="anywhere"
              data-testid="project-description"
            >
              {loaded.description}
            </Text>
          )}
        </header>
        {repoAccess.data?.access === 'denied' && (
          <Notice $tone="warning" role="status">
            {deniedLabels.length > 0
              ? `Você não tem acesso no GitHub a: ${deniedLabels.join(', ')}. Peça acesso a esses repositórios para disparar agentes neste projeto.`
              : 'Você não tem acesso no GitHub a um ou mais repositórios deste projeto. Peça acesso para disparar agentes neste projeto.'}
          </Notice>
        )}
        <Outlet />
        {openCard && <LogViewer key={openCard.id} card={openCard} onClose={() => setOpenCard(null)} />}
        <CloneConfirmationModal projectId={projectId} dismissed={cloneDismissed} onDismiss={setCloneDismissed} />
      </ToastProvider>
    </ProjectContext.Provider>
  );
}
