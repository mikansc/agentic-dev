import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectSettingsPath } from '../../routes/paths';
import { api, errorCode } from '../../services/api';
import { Notice as UiNotice } from '../ui';
import { AGENT_MISSING } from './ideaState';

/** Shown when the project has no discover agent linked (409 discover_agent_missing or an empty pipeline step). */
export function AgentMissingNotice({ projectId }: { projectId: string }) {
  return (
    <UiNotice $tone="warning" role="status">
      {AGENT_MISSING}. <Link to={projectSettingsPath(projectId, 'pipelines', 'discover')}>Configurar em Propriedades → Pipelines → Discover</Link>
    </UiNotice>
  );
}

/**
 * Whether the loaded pipeline has no discover agent. An older payload without the `discover` field counts as
 * unknown (not missing): the API answers 409 discover_agent_missing then.
 */
export function useDiscoverAgentMissing(projectId: string): boolean {
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const discover = pipeline.data?.discover;
  return discover !== undefined && discover.length === 0;
}

export const isAgentMissing = (error: unknown) => errorCode(error) === 'discover_agent_missing';
