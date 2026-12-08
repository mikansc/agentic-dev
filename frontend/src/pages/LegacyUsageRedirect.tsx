import { useQuery } from '@tanstack/react-query';
import { Navigate, useSearchParams } from 'react-router';
import { useCurrentUsername } from '../hooks/useCurrentUsername';
import { queryKeys } from '../hooks/useWebSocket';
import { projectPath } from '../routes/paths';
import { api } from '../services/api';
import { readRecent } from '../services/preferences';
import { LoadingState } from '../components/ui';

const KEPT_FILTERS = ['period', 'from', 'to', 'agent', 'source', 'status'];

/**
 * The old global usage page (feature 020) became the usage tab of the project properties: sends its links to the tab of
 * the linked project, or of the most recent one, keeping the filters. The agent is kept only for the linked project,
 * since it belongs to it. Without a project, goes home.
 */
export function LegacyUsageRedirect() {
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const { username, ready } = useCurrentUsername();
  const [params] = useSearchParams();

  if (projects.error) return <Navigate replace to="/" />;
  if (!projects.data || !ready) return <LoadingState />;
  const ids = new Set(projects.data.map((p) => p.id));
  const linked = params.get('project');
  const fromLink = linked !== null && ids.has(linked);
  const target = fromLink ? linked : readRecent(username).find((id) => ids.has(id));
  if (!target) return <Navigate replace to="/" />;

  const out = new URLSearchParams();
  for (const key of KEPT_FILTERS) {
    const value = params.get(key);
    if (value !== null && (key !== 'agent' || fromLink)) out.set(key, value);
  }
  const qs = out.toString();
  return <Navigate replace to={`${projectPath(target, 'settings', 'usage')}${qs ? `?${qs}` : ''}`} />;
}
