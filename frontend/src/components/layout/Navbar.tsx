import { Bot, Plus } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { useAppSettings } from '../../hooks/useAppSettings';
import { Button } from '../../styles/ui';
import { UserMenu } from '../auth/UserMenu';
import { ProjectSwitcher } from '../projects/ProjectSwitcher';
import { RunnerStatusButton } from '../projects/RunnerStatusButton';
import { NAVBAR_COMPACT_MAX, NAVBAR_NARROW_MAX } from './navbarLayout';
import type { ProjectStatus } from './ShellContext';

// Equal side columns keep the center column exactly centered whatever the sides hold (specs/017 R1).
// Below NAVBAR_NARROW_MAX that no longer fits, so the group centers in the free space instead (R4).
const Bar = styled.header`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  gap: ${({ theme }) => theme.space(3)};
  min-height: 52px;
  padding: 0 ${({ theme }) => theme.space(4)};
  background: ${({ theme }) => theme.colors.surface};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  z-index: 30;
  min-width: 0;
  @media (max-width: ${NAVBAR_NARROW_MAX}px) {
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: ${({ theme }) => theme.space(2)};
    padding: 0 ${({ theme }) => theme.space(2)};
  }
`;

const Center = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(3)};
  min-width: 0;
  @media (max-width: ${NAVBAR_NARROW_MAX}px) {
    justify-self: center;
    gap: ${({ theme }) => theme.space(2)};
  }
`;

const End = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(3)};
  justify-self: end;
  min-width: 0;
`;

const Brand = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  justify-self: start;
  min-width: 0;
  max-width: 100%;
  font-weight: 700;
  font-size: 15px;
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  white-space: nowrap;
  svg { flex-shrink: 0; }
  span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  @media (max-width: ${NAVBAR_COMPACT_MAX}px) { span { display: none; } }
`;

const NewLabel = styled.span`
  @media (max-width: ${NAVBAR_COMPACT_MAX}px) { display: none; }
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
  @media (max-width: ${NAVBAR_COMPACT_MAX}px) { .label { display: none; } }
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
  return (
    <Bar>
      <Brand to="/">
        <Bot size={18} /> {instanceName && <span>{instanceName}</span>}
      </Brand>
      <Center data-testid="navbar-center">
        <ProjectSwitcher onViewAll={onViewAll} />
        <Button type="button" aria-label="Novo projeto" title="Novo projeto" onClick={onCreateProject}>
          <Plus size={14} /> <NewLabel>Novo projeto</NewLabel>
        </Button>
        {status && <RunnerStatusButton projectId={status.project.id} />}
      </Center>
      <End data-testid="navbar-end">
        {status && (
          <Pill $on={status.connected} title="Conexão em tempo real com o backend">
            <Dot $on={status.connected} /> <span className="label">{status.connected ? 'Tempo real' : 'Reconectando…'}</span>
          </Pill>
        )}
        <UserMenu />
      </End>
    </Bar>
  );
}
