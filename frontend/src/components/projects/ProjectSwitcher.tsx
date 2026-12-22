import { useQuery } from '@tanstack/react-query';
import { ChevronDown, FolderGit2, List } from 'lucide-react';
import { useRef, useState } from 'react';
import styled from 'styled-components';
import { useOpenProject } from '../../hooks/useOpenProject';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { down } from '../../styles/theme';
import { Badge, DropdownItem, DropdownMenu, DropdownSeparator, MenuAnchor, MenuTrigger } from '../ui';
import { PROJECT_SWITCHER_WIDTH } from '../layout/navbarLayout';

/** Navbar chrome: the selector may shrink when the narrow layout runs out of room (specs/017 R4/R5). */
const Anchor = styled(MenuAnchor)`
  ${down('xs')} { flex: 0 1 ${PROJECT_SWITCHER_WIDTH}px; }
`;

// Shared trigger with the navbar's compact chrome; the fixed width keeps the centered group from
// shifting, and the narrow layout lets it fill the available room.
const NavbarTrigger = styled(MenuTrigger)`
  padding: ${({ theme }) => `${theme.space(1.5)} ${theme.space(2.5)}`};
  min-height: 0;
  ${down('xs')} { width: 100%; }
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

const ProjectItemName = styled(Name)`
  font-weight: 400;
`;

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
    <Anchor>
      <NavbarTrigger
        ref={triggerRef}
        type="button"
        $width={PROJECT_SWITCHER_WIDTH}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Projeto atual: ${label}`}
        title={label}
        onClick={() => setOpen((value) => !value)}
      >
        <FolderGit2 size={15} />
        <Name>{label}</Name>
        <ChevronDown size={14} />
      </NavbarTrigger>
      <DropdownMenu
        open={open}
        onDismiss={() => setOpen(false)}
        triggerRef={triggerRef}
        label="Projetos recentes"
        width={280}
      >
        {listed.map((project) => (
          <DropdownItem
            key={project.id}
            aria-current={project.id === currentId ? 'true' : undefined}
            title={project.name}
            onClick={() => select(project.id)}
          >
            <ProjectItemName>{project.name}</ProjectItemName>
            {project.repositories.length > 1 && (
              <Badge $tone="neutral" $size="sm">
                {project.repositories.length} repositórios
              </Badge>
            )}
          </DropdownItem>
        ))}
        {listed.length > 0 && <DropdownSeparator />}
        <DropdownItem onClick={viewAll}>
          <List size={14} /> Visualizar todos
        </DropdownItem>
      </DropdownMenu>
    </Anchor>
  );
}
