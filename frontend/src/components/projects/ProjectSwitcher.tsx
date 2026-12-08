import { useQuery } from '@tanstack/react-query';
import { ChevronDown, FolderGit2, List } from 'lucide-react';
import { useRef, useState } from 'react';
import styled from 'styled-components';
import { useOpenProject } from '../../hooks/useOpenProject';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { DropdownItem, DropdownMenu, DropdownSeparator } from '../ui';
import { NAVBAR_NARROW_MAX, PROJECT_SWITCHER_WIDTH } from '../layout/navbarLayout';

const Wrapper = styled.div`
  position: relative;
  min-width: 0;
  @media (max-width: ${NAVBAR_NARROW_MAX}px) { flex: 0 1 ${PROJECT_SWITCHER_WIDTH}px; }
`;

// Fixed width so switching projects never shifts the centered navbar group; it only shrinks when
// the narrow layout runs out of room (specs/017 R4/R5).
const Trigger = styled.button`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  width: ${PROJECT_SWITCHER_WIDTH}px;
  padding: 6px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  cursor: pointer;
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
  svg { flex-shrink: 0; }
  @media (max-width: ${NAVBAR_NARROW_MAX}px) { width: 100%; }
`;

const Name = styled.span`
  flex: 1;
  min-width: 0;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
`;

const MenuWidth = { width: 280, maxWidth: 'calc(100vw - 32px)' } as const;

/** Navbar project selector: the five most recently opened projects plus "Visualizar todos". */
export function ProjectSwitcher({ onViewAll }: { onViewAll: () => void }) {
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const openProject = useOpenProject();
  const { recent } = useRecentProjects(projects.data);
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const { projectId: currentId, project: current } = useSelectedProject();
  // Recents can be empty when storage is unavailable; the current project is then the only entry.
  const listed = recent.length > 0 ? recent : current ? [current] : [];

  const select = (projectId: string) => {
    setOpen(false);
    openProject(projectId);
  };

  const viewAll = () => {
    // The item leaves with the menu: the modal must remember the trigger as the one that opened it.
    setOpen(false);
    triggerRef.current?.focus();
    onViewAll();
  };

  const label = current?.name ?? 'Nenhum projeto';
  return (
    <Wrapper>
      <Trigger
        ref={triggerRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Projeto atual: ${label}`}
        title={label}
        onClick={() => setOpen((value) => !value)}
      >
        <FolderGit2 size={15} />
        <Name>{label}</Name>
        <ChevronDown size={14} />
      </Trigger>
      <DropdownMenu
        open={open}
        onDismiss={() => setOpen(false)}
        triggerRef={triggerRef}
        label="Projetos recentes"
        style={MenuWidth}
      >
        {listed.map((project) => (
          <DropdownItem
            key={project.id}
            aria-current={project.id === currentId ? 'true' : undefined}
            title={project.name}
            onClick={() => select(project.id)}
          >
            <Name style={{ fontWeight: 400 }}>{project.name}</Name>
          </DropdownItem>
        ))}
        {listed.length > 0 && <DropdownSeparator />}
        <DropdownItem onClick={viewAll}>
          <List size={14} /> Visualizar todos
        </DropdownItem>
      </DropdownMenu>
    </Wrapper>
  );
}
