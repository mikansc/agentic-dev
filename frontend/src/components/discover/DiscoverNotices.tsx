import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectSettingsPath } from '../../routes/paths';
import { api, errorCode } from '../../services/api';
import { AGENT_MISSING } from './ideaState';

export const Notice = styled.p<{ $tone?: 'warning' | 'muted' }>`
  margin: 0;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $tone = 'warning', theme }) => ($tone === 'warning' ? theme.colors.warning : theme.colors.border)};
  color: ${({ $tone = 'warning', theme }) => ($tone === 'warning' ? theme.colors.warning : theme.colors.textMuted)};
  font-size: 13px;
  a { color: inherit; font-weight: 600; }
`;

/** Shown when the project has no discover agent linked (409 discover_agent_missing or an empty pipeline step). */
export function AgentMissingNotice({ projectId }: { projectId: string }) {
  return (
    <Notice role="status">
      {AGENT_MISSING}. <Link to={projectSettingsPath(projectId, 'pipelines', 'discover')}>Configurar em Propriedades → Pipelines → Discover</Link>
    </Notice>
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
