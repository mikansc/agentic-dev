export type Section = 'board' | 'discover' | 'deliveries' | 'agents' | 'runner' | 'settings';
export type DeliveriesTab = 'active' | 'archive';
export type PipelinesTab = 'phases' | 'discover';
/** Pages of the project properties, each an item of their own sidebar (feature 026). */
export type PropertiesPage = 'general' | 'usage' | 'pipelines' | 'boards';

export const DEFAULT_SECTION: Section = 'board';

export const SECTION_LABELS: Record<Section, string> = {
  board: 'Kanban',
  discover: 'Discover',
  deliveries: 'Entregas',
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

/** Claude usage of the project (feature 020): a page of the project properties. */
export const USAGE_LABEL = 'Consumo';

export const PROPERTIES_LABELS: Record<PropertiesPage, string> = {
  general: 'Geral',
  usage: USAGE_LABEL,
  pipelines: 'Pipelines',
  boards: 'Quadros Kanban',
};

/**
 * A page of the project properties: /settings (Geral), /settings/usage, /settings/pipelines[/discover],
 * /settings/boards[/PREFIX]. `sub` is the pipelines tab or a board prefix.
 */
export function projectSettingsPath(projectId: string, page: PropertiesPage = 'general', sub?: string | null): string {
  const base = projectPath(projectId, 'settings');
  if (page === 'general') return base;
  return sub && sub !== 'phases' ? `${base}/${page}/${sub}` : `${base}/${page}`;
}

/** Edit page of one board, identified by its prefix (feature 026). */
export function boardSettingsPath(projectId: string, prefix: string): string {
  return projectSettingsPath(projectId, 'boards', prefix);
}

/** The Kanban showing one board: `?board=PREFIX`, left out for the default board (feature 026, R13). */
export function boardPath(projectId: string, prefix?: string | null): string {
  const base = projectPath(projectId, 'board');
  return prefix ? `${base}?board=${encodeURIComponent(prefix)}` : base;
}

/** Address of the old global usage page: it only redirects to the usage tab of a project. */
export const LEGACY_USAGE_PATH = '/usage';

/** Sign in with GitHub; outside the app shell. */
export const LOGIN_PATH = '/login';

/** User management and audit trail (admins with users.manage), in the settings area. */
export const USERS_PATH = '/settings/users';
export const USERS_LABEL = 'Usuários';

/** The current user's personal access tokens (MCP server), in the settings area. */
export const TOKENS_PATH = '/settings/tokens';
export const TOKENS_LABEL = 'Tokens de acesso';

const SECTIONS = Object.keys(SECTION_LABELS) as Section[];
// Default tabs are left out of the URL so /deliveries and /settings stay canonical.
const DEFAULT_TABS = new Set(['active', 'phases', 'general']);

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

/** Same section and tab, other project. An idea belongs to its project, so Discover goes back to the idea list. */
export function switchProjectPath(pathname: string, projectId: string): string {
  const current = parseProjectPath(pathname);
  if (!current) return projectPath(projectId);
  return projectPath(projectId, current.section, current.section === 'discover' ? null : current.tab);
}

/** Chat of one Discover idea. */
export function ideaPath(projectId: string, ideaId: string): string {
  return `${projectPath(projectId, 'discover')}/${ideaId}`;
}

/** PRD review of an idea, before it becomes a delivery. */
export function ideaReviewPath(projectId: string, ideaId: string): string {
  return `${ideaPath(projectId, ideaId)}/review`;
}

/** The active deliveries list with one delivery selected. */
export function deliveryPath(projectId: string, deliveryId: string): string {
  return `${projectPath(projectId, 'deliveries')}?delivery=${encodeURIComponent(deliveryId)}`;
}

export function parseDeliveriesTab(raw: string | undefined): DeliveriesTab {
  return raw === 'archive' ? 'archive' : 'active';
}

export function parsePipelinesTab(raw: string | undefined): PipelinesTab {
  return raw === 'discover' ? raw : 'phases';
}
