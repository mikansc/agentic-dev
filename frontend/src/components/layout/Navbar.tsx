import { Bot, Plus, StickyNote } from 'lucide-react';
import { Link, useLocation } from 'react-router';
import styled from 'styled-components';
import { useAppSettings } from '../../hooks/useAppSettings';
import { NOTES_LABEL, NOTES_PATH } from '../../routes/paths';
import { down } from '../../styles/theme';
import { Button, ButtonLink, Row } from '../ui';
import { UserMenu } from '../auth/UserMenu';
import { ProjectSwitcher } from '../projects/ProjectSwitcher';
import { RunnerStatusButton } from '../projects/RunnerStatusButton';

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
  z-index: ${({ theme }) => theme.zIndex.navbar};
  min-width: 0;
  ${down('xs')} {
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: ${({ theme }) => theme.space(2)};
    padding: 0 ${({ theme }) => theme.space(2)};
  }
`;

const Center = styled(Row).attrs({ $gap: 3, $wrap: false })`
  min-width: 0;
  ${down('xs')} {
    justify-self: center;
    gap: ${({ theme }) => theme.space(2)};
  }
`;

const End = styled(Row).attrs({ $gap: 3, $wrap: false })`
  justify-self: end;
  min-width: 0;
`;

const Brand = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  justify-self: start;
  min-width: 0;
  max-width: 100%;
  font-weight: 700;
  font-size: ${({ theme }) => theme.fontSize.lg};
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  white-space: nowrap;
  svg { flex-shrink: 0; }
  span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  ${down('lg')} { span { display: none; } }
`;

/** The product's brand mark: a small cobalt-tinted tile around the bot glyph (feature 037, FR-023). */
const Mark = styled(Row).attrs({ as: 'span', $justify: 'center', $gap: 0, $wrap: false })`
  display: inline-flex;
  flex: none;
  width: 24px;
  height: 24px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.primaryMuted};
  color: ${({ theme }) => theme.colors.primary};
`;

const NewLabel = styled.span`
  ${down('lg')} { display: none; }
`;

const NotesButton = styled(ButtonLink)`
  ${down('lg')} {
    .label { display: none; }
  }
`;

interface Props {
  onCreateProject: () => void;
  onViewAll: () => void;
}

export function Navbar({ onCreateProject, onViewAll }: Props) {
  // No placeholder text while loading: the icon alone avoids flashing a name that then changes.
  const instanceName = useAppSettings().data?.instance_name;
  // The home owns its single primary action; the navbar's "Novo projeto" is hidden there (FR-002).
  const onHome = useLocation().pathname === '/';
  return (
    <Bar>
      <Brand to="/">
        <Mark aria-hidden>
          <Bot size={15} />
        </Mark>{' '}
        {instanceName && <span>{instanceName}</span>}
      </Brand>
      <Center data-testid="navbar-center">
        <ProjectSwitcher onViewAll={onViewAll} />
        {!onHome && (
          <Button type="button" aria-label="Novo projeto" title="Novo projeto" onClick={onCreateProject}>
            <Plus size={14} /> <NewLabel>Novo projeto</NewLabel>
          </Button>
        )}
        <RunnerStatusButton />
        <NotesButton
          to={NOTES_PATH}
          $size="sm"
          data-testid="navbar-notes"
          title={NOTES_LABEL}
          aria-label={NOTES_LABEL}
        >
          <StickyNote size={14} aria-hidden />
          <span className="label">{NOTES_LABEL}</span>
        </NotesButton>
      </Center>
      <End data-testid="navbar-end">
        <UserMenu />
      </End>
    </Bar>
  );
}
