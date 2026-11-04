import { useQuery } from '@tanstack/react-query';
import { ChevronDown, FolderGit2, List } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { useOpenProject } from '../../hooks/useOpenProject';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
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

const Menu = styled.div`
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 40;
  width: 280px;
  max-width: calc(100vw - 32px);
  padding: 4px;
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const Item = styled.button`
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border: none;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: transparent;
  text-align: left;
  cursor: pointer;
  &[aria-current='true'] { background: ${({ theme }) => theme.colors.primaryMuted}; }
  &:hover, &:focus-visible { background: ${({ theme }) => theme.colors.surfaceRaised}; outline: none; }
`;

const Separator = styled.hr`
  width: 100%;
  margin: 4px 0;
  border: none;
  border-top: 1px solid ${({ theme }) => theme.colors.border};
`;

const Dot = styled.span<{ $on: boolean }>`
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
  margin-left: auto;
  background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.border)};
`;

/** Navbar project selector: the five most recently opened projects plus "Visualizar todos". */
export function ProjectSwitcher({ onViewAll }: { onViewAll: () => void }) {
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const openProject = useOpenProject();
  const { recent } = useRecentProjects(projects.data);
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);

  const { projectId: currentId, project: current } = useSelectedProject();
  // Recents can be empty when storage is unavailable; the current project is then the only entry.
  const listed = recent.length > 0 ? recent : current ? [current] : [];

  useEffect(() => {
    if (!open) return undefined;
    items.current[0]?.focus();
    const onMouseDown = (e: MouseEvent) => {
      if (!wrapper.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onMouseDown);
    return () => document.removeEventListener('mousedown', onMouseDown);
  }, [open]);

  const close = (refocus: boolean) => {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  };

  const onMenuKeyDown = (e: KeyboardEvent) => {
    const all = items.current.filter((el): el is HTMLButtonElement => el !== null);
    const index = all.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      all[(index + step + all.length) % all.length]?.focus();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      close(true);
    } else if (e.key === 'Tab') {
      close(false);
    }
  };

  const select = (projectId: string) => {
    close(false);
    openProject(projectId);
  };

  const label = current?.name ?? 'Nenhum projeto';
  return (
    <Wrapper ref={wrapper}>
      <Trigger
        ref={trigger}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Projeto atual: ${label}`}
        title={label}
        onClick={() => setOpen((o) => !o)}
      >
        <FolderGit2 size={15} />
        <Name>{label}</Name>
        <ChevronDown size={14} />
      </Trigger>
      {open && (
        <Menu role="menu" aria-label="Projetos recentes" onKeyDown={onMenuKeyDown}>
          {listed.map((p, i) => (
            <Item
              key={p.id}
              ref={(el) => {
                items.current[i] = el;
              }}
              role="menuitem"
              aria-current={p.id === currentId ? 'true' : undefined}
              title={p.name}
              onClick={() => select(p.id)}
            >
              <Name style={{ fontWeight: 400 }}>{p.name}</Name>
              <Dot $on={p.runner_online} aria-hidden />
            </Item>
          ))}
          {listed.length > 0 && <Separator />}
          <Item
            ref={(el) => {
              items.current[listed.length] = el;
            }}
            role="menuitem"
            onClick={() => {
              // The item leaves with the menu: the modal must remember the trigger as the one that opened it.
              close(true);
              onViewAll();
            }}
          >
            <List size={14} /> Visualizar todos
          </Item>
        </Menu>
      )}
    </Wrapper>
  );
}
