import { Bot, KeyRound, Plus, Settings } from 'lucide-react';
import { Link, useMatch } from 'react-router';
import styled from 'styled-components';
import { useAppSettings } from '../../hooks/useAppSettings';
import { GLOBAL_SETTINGS_LABEL, GLOBAL_SETTINGS_PATH, TOKENS_LABEL, TOKENS_PATH } from '../../routes/paths';
import { Button } from '../../styles/ui';
import { UserMenu } from '../auth/UserMenu';
import { ProjectSwitcher } from '../projects/ProjectSwitcher';
import { RunnerStatusButton } from '../projects/RunnerStatusButton';
import type { ProjectStatus } from './ShellContext';

const Bar = styled.header`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(3)};
  min-height: 52px;
  padding: 0 ${({ theme }) => theme.space(4)};
  background: ${({ theme }) => theme.colors.surface};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  z-index: 30;
  min-width: 0;
`;

const Brand = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  font-size: 15px;
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  white-space: nowrap;
  @media (max-width: 760px) { span { display: none; } }
`;

const NewLabel = styled.span`
  @media (max-width: 760px) { display: none; }
`;

const Spacer = styled.div`
  flex: 1;
`;

const IconLink = styled(Link)`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  &:hover { color: ${({ theme }) => theme.colors.text}; border-color: ${({ theme }) => theme.colors.border}; }
  &[aria-current='page'] { color: ${({ theme }) => theme.colors.primary}; border-color: ${({ theme }) => theme.colors.border}; }
`;

const Pill = styled.span<{ $on: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.textMuted)};
  @media (max-width: 760px) { .label { display: none; } }
`;

export const Dot = styled.span<{ $on: boolean }>`
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
  background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.border)};
`;

interface Props {
  status: ProjectStatus | null;
  onCreateProject: () => void;
  onViewAll: () => void;
}

export function Navbar({ status, onCreateProject, onViewAll }: Props) {
  // No placeholder text while loading: the icon alone avoids flashing a name that then changes.
  const instanceName = useAppSettings().data?.instance_name;
  const onGlobalSettings = useMatch(GLOBAL_SETTINGS_PATH) !== null;
  const onTokens = useMatch(TOKENS_PATH) !== null;
  return (
    <Bar>
      <Brand to="/">
        <Bot size={18} /> {instanceName && <span>{instanceName}</span>}
      </Brand>
      <ProjectSwitcher onViewAll={onViewAll} />
      <Button type="button" aria-label="Novo projeto" title="Novo projeto" onClick={onCreateProject}>
        <Plus size={14} /> <NewLabel>Novo projeto</NewLabel>
      </Button>
      {status && <RunnerStatusButton projectId={status.project.id} />}
      <Spacer />
      {status && (
        <Pill $on={status.connected} title="Conexão em tempo real com o backend">
          <Dot $on={status.connected} /> <span className="label">{status.connected ? 'Tempo real' : 'Reconectando…'}</span>
        </Pill>
      )}
      <IconLink to={TOKENS_PATH} aria-label={TOKENS_LABEL} title={TOKENS_LABEL} aria-current={onTokens ? 'page' : undefined}>
        <KeyRound size={16} aria-hidden />
      </IconLink>
      <IconLink
        to={GLOBAL_SETTINGS_PATH}
        aria-label={GLOBAL_SETTINGS_LABEL}
        title={GLOBAL_SETTINGS_LABEL}
        aria-current={onGlobalSettings ? 'page' : undefined}
      >
        <Settings size={16} aria-hidden />
      </IconLink>
      <UserMenu />
    </Bar>
  );
}
