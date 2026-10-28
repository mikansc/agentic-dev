export type Section = 'board' | 'deliveries' | 'pipelines' | 'agents' | 'runner' | 'settings';
export type DeliveriesTab = 'active' | 'archive';
export type PipelinesTab = 'phases' | 'columns';

export const DEFAULT_SECTION: Section = 'board';

export const SECTION_LABELS: Record<Section, string> = {
  board: 'Kanban',
  deliveries: 'Entregas',
  pipelines: 'Pipelines',
  agents: 'Agentes',
  runner: 'Runner',
  settings: 'Propriedades',
};

/** Account settings area: its own sidebar, reached from the avatar menu. */
export const SETTINGS_PATH = '/settings';
export const SETTINGS_LABEL = 'Configurações';
export const BACK_TO_DASHBOARD_LABEL = 'Voltar ao dashboard';

export function isSettingsPath(pathname: string): boolean {
  return pathname === SETTINGS_PATH || pathname.startsWith(`${SETTINGS_PATH}/`);
}

/** Instance-wide settings, in the settings area. */
export const GLOBAL_SETTINGS_PATH = '/settings/globals';
export const GLOBAL_SETTINGS_LABEL = 'Configurações globais';

/** Sign in with GitHub; outside the app shell. */
export const LOGIN_PATH = '/login';

/** User management and audit trail (admins with users.manage), in the settings area. */
export const USERS_PATH = '/settings/users';
export const USERS_LABEL = 'Usuários';

/** The current user's personal access tokens (MCP server), in the settings area. */
export const TOKENS_PATH = '/settings/tokens';
export const TOKENS_LABEL = 'Tokens de acesso';

const SECTIONS = Object.keys(SECTION_LABELS) as Section[];
// Default tabs are left out of the URL so /deliveries and /pipelines stay canonical.
const DEFAULT_TABS = new Set(['active', 'phases']);

export function projectPath(projectId: string, section: Section = DEFAULT_SECTION, tab?: string | null): string {
  const base = `/projects/${projectId}/${section}`;
  return tab && !DEFAULT_TABS.has(tab) ? `${base}/${tab}` : base;
}

export function parseProjectPath(pathname: string): { projectId: string; section: Section; tab: string | null } | null {
  const [first, projectId, rawSection, tab] = pathname.split('/').filter(Boolean);
  if (first !== 'projects' || !projectId) return null;
  const known = SECTIONS.includes(rawSection as Section);
  return {
    projectId,
    section: known ? (rawSection as Section) : DEFAULT_SECTION,
    tab: known ? (tab ?? null) : null,
  };
}

/** Same section and tab, other project. */
export function switchProjectPath(pathname: string, projectId: string): string {
  const current = parseProjectPath(pathname);
  return current ? projectPath(projectId, current.section, current.tab) : projectPath(projectId);
}

export function parseDeliveriesTab(raw: string | undefined): DeliveriesTab {
  return raw === 'archive' ? 'archive' : 'active';
}

export function parsePipelinesTab(raw: string | undefined): PipelinesTab {
  return raw === 'columns' ? 'columns' : 'phases';
}
