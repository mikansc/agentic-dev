import {
  ArrowLeft,
  BarChart3,
  BrainCircuit,
  Cpu,
  KanbanSquare,
  KeyRound,
  Layers,
  Lightbulb,
  PanelLeftClose,
  PanelLeftOpen,
  Server,
  Settings,
  Settings2,
  Users,
  type LucideIcon,
} from 'lucide-react';
import { NavLink } from 'react-router';
import styled from 'styled-components';
import { usePermissions } from '../../hooks/usePermissions';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import {
  BACK_TO_DASHBOARD_LABEL,
  GLOBAL_SETTINGS_LABEL,
  GLOBAL_SETTINGS_PATH,
  MODELS_LABEL,
  MODELS_PATH,
  projectPath,
  projectSettingsPath,
  PROPERTIES_LABELS,
  RUNNER_LABEL,
  RUNNER_PATH,
  SECTION_LABELS,
  TOKENS_LABEL,
  TOKENS_PATH,
  USERS_LABEL,
  USERS_PATH,
  type Section,
} from '../../routes/paths';

const PROJECT_ITEMS: { section: Section; icon: LucideIcon }[] = [
  { section: 'board', icon: KanbanSquare },
  { section: 'discover', icon: Lightbulb },
  { section: 'epics', icon: Layers },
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

export interface SidebarItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Active only on exactly `to`, not on the pages below it. */
  end?: boolean;
}

interface Props {
  items: SidebarItem[];
  ariaLabel: string;
  listId: string;
  collapsed: boolean;
  onToggle: () => void;
}

/** Collapsible navigation column: icons and names, or icons only with native tooltips. */
export function Sidebar({ items, ariaLabel, listId, collapsed, onToggle }: Props) {
  const toggleLabel = collapsed ? 'Expandir menu' : 'Recolher menu';
  return (
    <Aside $collapsed={collapsed}>
      <nav aria-label={ariaLabel} style={{ display: 'contents' }}>
        <List id={listId}>
          {items.map(({ to, label, icon: Icon, end }) => (
            <li key={label}>
              <Item
                to={to}
                end={end}
                // Collapsed items show only the icon: the native tooltip and aria-label carry the name.
                title={collapsed ? label : undefined}
                aria-label={collapsed ? label : undefined}
              >
                <Icon size={16} aria-hidden />
                {!collapsed && <span>{label}</span>}
              </Item>
            </li>
          ))}
        </List>
      </nav>
      <Toggle type="button" aria-label={toggleLabel} title={toggleLabel} aria-expanded={!collapsed} aria-controls={listId} onClick={onToggle}>
        {collapsed ? <PanelLeftOpen size={16} aria-hidden /> : <PanelLeftClose size={16} aria-hidden />}
        {!collapsed && <span>Recolher</span>}
      </Toggle>
    </Aside>
  );
}

interface CollapseProps {
  collapsed: boolean;
  onToggle: () => void;
}

/**
 * Project sections; usage is a tab of the properties. Before the properties, the user's runner page
 * (D12): app level, the same for every project, also reached from the navbar status.
 */
export function ProjectSidebar({ projectId, ...collapse }: CollapseProps & { projectId: string }) {
  const sections: SidebarItem[] = PROJECT_ITEMS.map(({ section, icon }) => ({
    to: projectPath(projectId, section),
    label: SECTION_LABELS[section],
    icon,
  }));
  const items = [...sections.slice(0, -1), { to: RUNNER_PATH, label: RUNNER_LABEL, icon: Server }, ...sections.slice(-1)];
  return <Sidebar items={items} ariaLabel="Seções do projeto" listId="project-sections" {...collapse} />;
}

/** Project properties pages (feature 026), led by the way back to the project's dashboard. */
export function ProjectSettingsSidebar({ projectId, ...collapse }: CollapseProps & { projectId: string }) {
  const items: SidebarItem[] = [
    { to: projectPath(projectId), label: BACK_TO_DASHBOARD_LABEL, icon: ArrowLeft },
    { to: projectSettingsPath(projectId), label: PROPERTIES_LABELS.general, icon: Settings, end: true },
    { to: projectSettingsPath(projectId, 'usage'), label: PROPERTIES_LABELS.usage, icon: BarChart3 },
    { to: projectSettingsPath(projectId, 'agents'), label: PROPERTIES_LABELS.agents, icon: BrainCircuit },
    { to: projectSettingsPath(projectId, 'pipelines'), label: PROPERTIES_LABELS.pipelines, icon: Settings2 },
    { to: projectSettingsPath(projectId, 'boards'), label: PROPERTIES_LABELS.boards, icon: KanbanSquare },
  ];
  return <Sidebar items={items} ariaLabel={SECTION_LABELS.settings} listId="properties-sections" {...collapse} />;
}

/** Account settings pages, led by the way back to the selected project. */
export function SettingsSidebar(collapse: CollapseProps) {
  const { projectId } = useSelectedProject();
  const { can } = usePermissions();
  const items: SidebarItem[] = [
    { to: projectId ? projectPath(projectId) : '/', label: BACK_TO_DASHBOARD_LABEL, icon: ArrowLeft },
    { to: GLOBAL_SETTINGS_PATH, label: GLOBAL_SETTINGS_LABEL, icon: Settings },
    { to: MODELS_PATH, label: MODELS_LABEL, icon: Cpu },
    { to: TOKENS_PATH, label: TOKENS_LABEL, icon: KeyRound },
    ...(can('users.manage') ? [{ to: USERS_PATH, label: USERS_LABEL, icon: Users }] : []),
  ];
  return <Sidebar items={items} ariaLabel="Configurações" listId="settings-sections" {...collapse} />;
}
