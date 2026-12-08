import { useQuery } from '@tanstack/react-query';
import { Navigate } from 'react-router';
import { useCurrentUsername } from '../hooks/useCurrentUsername';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { projectPath } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import { readRecent } from '../services/preferences';
import { EmptyState, ErrorText, LoadingState } from '../components/ui';

/** "/" opens the most recently used project, or the first one. */
export function HomeRedirect() {
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const { username, ready } = useCurrentUsername();
  useDocumentTitle();

  if (projects.error) return <ErrorText>{errorMessage(projects.error)}</ErrorText>;
  if (!projects.data || !ready) return <LoadingState />;
  const ids = new Set(projects.data.map((p) => p.id));
  const target = readRecent(username).find((id) => ids.has(id)) ?? projects.data[0]?.id;
  if (!target) {
    return (
      <EmptyState
        title="Nenhum projeto"
        description="Crie um projeto vinculado a um repositório GitHub para começar."
      />
    );
  }
  return <Navigate replace to={projectPath(target)} />;
}
