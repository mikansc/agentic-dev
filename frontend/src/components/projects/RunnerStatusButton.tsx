import { useQuery } from '@tanstack/react-query';
import { Bot } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectPath } from '../../routes/paths';
import { api } from '../../services/api';
import { NAVBAR_COMPACT_MAX } from '../layout/navbarLayout';

const StatusLink = styled(Link)<{ $on: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.warning)};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.textMuted)};
  font-size: 13px;
  text-decoration: none;
  white-space: nowrap;
  &:hover { background: ${({ theme }) => theme.colors.surface}; }
  @media (max-width: ${NAVBAR_COMPACT_MAX}px) { .label { display: none; } }
`;

const Dot = styled.span<{ $on: boolean }>`
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.warning)};
`;

/**
 * Runner status of the project, linking to its runner setup. Reads the project query that
 * RUNNER_STATUS events update, so it changes live.
 */
export function RunnerStatusButton({ projectId }: { projectId: string }) {
  const project = useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) });
  const online = project.data?.runner_online ?? false;
  const text = online ? 'Runner online' : 'Runner offline';
  return (
    <StatusLink to={projectPath(projectId, 'runner')} $on={online} data-testid="runner-status" title="Configurar runner" aria-label={text}>
      <Bot size={14} aria-hidden />
      <Dot $on={online} aria-hidden />
      <span className="label">{text}</span>
    </StatusLink>
  );
}
