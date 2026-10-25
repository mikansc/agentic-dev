import { BrainCircuit, KanbanSquare, Layers, PanelLeftClose, PanelLeftOpen, Settings, Settings2, type LucideIcon } from 'lucide-react';
import { NavLink } from 'react-router';
import styled from 'styled-components';
import { projectPath, SECTION_LABELS, type Section } from '../../routes/paths';

const ITEMS: { section: Section; icon: LucideIcon }[] = [
  { section: 'board', icon: KanbanSquare },
  { section: 'deliveries', icon: Layers },
  { section: 'pipelines', icon: Settings2 },
  { section: 'agents', icon: BrainCircuit },
  { section: 'settings', icon: Settings },
];

const Aside = styled.aside<{ $collapsed: boolean }>`
  width: ${({ $collapsed }) => ($collapsed ? '56px' : '220px')};
  /* overflow: hidden would otherwise let the grid squeeze the sidebar below its width. */
  min-width: ${({ $collapsed }) => ($collapsed ? '56px' : '220px')};
  border-right: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surface};
  padding: ${({ theme }) => theme.space(2)};
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  overflow: hidden;
  transition: width 150ms ease;
  @media (prefers-reduced-motion: reduce) { transition: none; }
`;

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
`;

const Item = styled(NavLink)`
  display: flex;
  align-items: center;
  gap: 10px;
  height: 36px;
  padding: 0 11px;
  border-radius: ${({ theme }) => theme.radii.sm};
  color: ${({ theme }) => theme.colors.textMuted};
  text-decoration: none;
  white-space: nowrap;
  svg { flex-shrink: 0; }
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; color: ${({ theme }) => theme.colors.text}; }
  &[aria-current='page'] { background: ${({ theme }) => theme.colors.primaryMuted}; color: ${({ theme }) => theme.colors.text}; }
`;

const Toggle = styled.button`
  display: flex;
  align-items: center;
  gap: 10px;
  height: 36px;
  padding: 0 11px;
  border: none;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  cursor: pointer;
  white-space: nowrap;
  svg { flex-shrink: 0; }
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; color: ${({ theme }) => theme.colors.text}; }
`;

interface Props {
  projectId: string;
  collapsed: boolean;
  onToggle: () => void;
}

/** Project sections. The runner page is reached from the navbar instead. */
export function Sidebar({ projectId, collapsed, onToggle }: Props) {
  const toggleLabel = collapsed ? 'Expandir menu' : 'Recolher menu';
  return (
    <Aside $collapsed={collapsed}>
      <nav aria-label="Seções do projeto" style={{ display: 'contents' }}>
        <List id="project-sections">
          {ITEMS.map(({ section, icon: Icon }) => {
            const label = SECTION_LABELS[section];
            return (
              <li key={section}>
                <Item
                  to={projectPath(projectId, section)}
                  // Collapsed items show only the icon: the native tooltip and aria-label carry the name.
                  title={collapsed ? label : undefined}
                  aria-label={collapsed ? label : undefined}
                >
                  <Icon size={16} aria-hidden />
                  {!collapsed && <span>{label}</span>}
                </Item>
              </li>
            );
          })}
        </List>
      </nav>
      <Toggle type="button" aria-label={toggleLabel} title={toggleLabel} aria-expanded={!collapsed} aria-controls="project-sections" onClick={onToggle}>
        {collapsed ? <PanelLeftOpen size={16} aria-hidden /> : <PanelLeftClose size={16} aria-hidden />}
        {!collapsed && <span>Recolher</span>}
      </Toggle>
    </Aside>
  );
}
