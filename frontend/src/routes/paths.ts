export type Section = 'board' | 'discover' | 'epics' | 'finished' | 'settings';
export type EpicsTab = 'active' | 'archive';
/** Tabs of one epic's page (feature 029). */
export type EpicTab = 'produto' | 'tecnico' | 'tarefas';
export type PipelinesTab = 'discover' | 'technical' | 'card_generation';
/** Pages of the project properties, each an item of their own sidebar (feature 026). */
export type PropertiesPage = 'general' | 'usage' | 'agents' | 'pipelines' | 'boards';

export const DEFAULT_SECTION: Section = 'board';

export const SECTION_LABELS: Record<Section, string> = {
  board: 'Kanban',
  discover: 'Discover',
  epics: 'Épicos',
  finished: 'Finalizados',
  settings: 'Propriedades',
};

/** Account settings area: its own sidebar, reached from the avatar menu. */
export const SETTINGS_PATH = '/settings';
export const SETTINGS_LABEL = 'Configurações';
export const BACK_TO_DASHBOARD_LABEL = 'Voltar ao dashboard';

export function isSettingsPath(pathname: string): boolean {
  return pathname === SETTINGS_PATH || pathname.startsWith(`${SETTINGS_PATH}/`);
}

/**
 * The user's own Local Runner machines (D12): an app-level page, not a project section. The old
 * /projects/:id/runner address is not redirected: like any unknown section, it opens the project's board.
 */
export const RUNNER_PATH = '/runner';
export const RUNNER_LABEL = 'Runner';

export function isRunnerPath(pathname: string): boolean {
  return pathname === RUNNER_PATH || pathname.startsWith(`${RUNNER_PATH}/`);
}

/** The repository template catalog (D6): an app-level page, like /runner, outside any project. */
export const TEMPLATES_PATH = '/templates';
export const TEMPLATES_LABEL = 'Templates';
/** The action that opens the catalog to create a project (D6): one label for every entry point. */
export const TEMPLATES_CREATE_LABEL = 'Criar a partir de um template';
/**
 * The user's personal notes (epic bc12fa44, D6): an app-level page, not a project section.
 */
export const NOTES_PATH = '/notes';
export const NOTES_LABEL = 'Notas';

export function isNotesPath(pathname: string): boolean {
  return pathname === NOTES_PATH || pathname.startsWith(`${NOTES_PATH}/`);
}

/** Instance-wide settings, in the settings area. */
export const GLOBAL_SETTINGS_PATH = '/settings/globals';
export const GLOBAL_SETTINGS_LABEL = 'Configurações globais';

/** The instance's model catalog, in the settings area: everyone reads it, `settings.manage` changes it. */
export const MODELS_PATH = '/settings/models';
export const MODELS_LABEL = 'Modelos';

/** Claude usage of the project (feature 020): a page of the project properties. */
export const USAGE_LABEL = 'Consumo';

export const PROPERTIES_LABELS: Record<PropertiesPage, string> = {
  general: 'Geral',
  usage: USAGE_LABEL,
  agents: 'Agentes',
  pipelines: 'Pipelines',
  boards: 'Quadros Kanban',
};

/**
 * A page of the project properties: /settings (Geral), /settings/usage, /settings/agents,
 * /settings/pipelines[/technical], /settings/boards[/PREFIX]. `sub` is the pipelines tab or a board prefix.
 */
export function projectSettingsPath(projectId: string, page: PropertiesPage = 'general', sub?: string | null): string {
  const base = projectPath(projectId, 'settings');
  if (page === 'general') return base;
  return sub && sub !== 'discover' ? `${base}/${page}/${sub}` : `${base}/${page}`;
}

/** Detail of one agent call of the project, under Properties › Consumo (registro de chamadas, D7). */
export function usageCallPath(projectId: string, callId: string): string {
  return projectSettingsPath(projectId, 'usage', `calls/${callId}`);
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

/** Query parameter that opens one agent's edit modal in Properties › Agentes (epic 1a0d3650, D1). */
export const AGENT_EDIT_PARAM = 'agent';

/** Properties › Agentes with the edit modal of one agent open; `search` keeps the active filters (`?scope=…`). */
export function agentEditPath(projectId: string, agentId: string, search = ''): string {
  const params = new URLSearchParams(search);
  params.set(AGENT_EDIT_PARAM, agentId);
  return `${projectSettingsPath(projectId, 'agents')}?${params.toString()}`;
}

/** The Kanban of a board with one card open in the drawer (D5, D11): `?card=<key>` joins `?board=PREFIX`. */
export function boardCardPath(projectId: string, cardKey: string, prefix?: string | null): string {
  const base = boardPath(projectId, prefix);
  return `${base}${base.includes('?') ? '&' : '?'}card=${encodeURIComponent(cardKey)}`;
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
// Default tabs are left out of the URL so /epics and /settings stay canonical.
const DEFAULT_TABS = new Set(['active', 'general']);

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
  // Query and hash belong to the project being left (`?agent=`, `?card=`), so they never travel to the other one.
  const current = parseProjectPath(pathname.split(/[?#]/)[0] ?? '');
  if (!current) return projectPath(projectId);
  return projectPath(projectId, current.section, current.section === 'discover' ? null : current.tab);
}

/**
 * History state that carries the Discover view (`?status=…&q=…`) an idea was opened from, so the idea's back link
 * can return to it (D10). Anything but a non-empty query string starting with `?` is ignored.
 */
export interface DiscoverState {
  discoverSearch: string;
}

/** State to send when navigating from the Discover list; `undefined` when there is no filter to keep. */
export function discoverState(search: string): DiscoverState | undefined {
  return search.startsWith('?') && search.length > 1 ? { discoverSearch: search } : undefined;
}

/** Discover with the view of the history `state`; a missing or invalid state leads to all the ideas. */
export function discoverBackPath(projectId: string, state: unknown): string {
  const base = projectPath(projectId, 'discover');
  if (typeof state !== 'object' || state === null) return base;
  const search = (state as { discoverSearch?: unknown }).discoverSearch;
  return typeof search === 'string' && search.startsWith('?') && search.length > 1 ? `${base}${search}` : base;
}

/** Chat of one Discover idea. */
export function ideaPath(projectId: string, ideaId: string): string {
  return `${projectPath(projectId, 'discover')}/${ideaId}`;
}

/** PRD review of an idea, before it becomes an epic. */
export function ideaReviewPath(projectId: string, ideaId: string): string {
  return `${ideaPath(projectId, ideaId)}/review`;
}

export const EPIC_TAB_LABELS: Record<EpicTab, string> = {
  produto: 'Produto',
  tecnico: 'Técnico',
  tarefas: 'Tarefas',
};

/** Page of one epic, on one of its tabs; the Produto tab is the canonical address. */
export function epicPath(projectId: string, epicId: string, tab: EpicTab = 'produto'): string {
  const base = `${projectPath(projectId, 'epics')}/${epicId}`;
  return tab === 'produto' ? base : `${base}/${tab}`;
}

/** A technical decision of the epic, anchored on its row (`#D2`) in the Técnico tab. */
export function decisionPath(projectId: string, epicId: string, key: string): string {
  return `${epicPath(projectId, epicId, 'tecnico')}#${key}`;
}

export function parseEpicsTab(raw: string | undefined): EpicsTab {
  return raw === 'archive' ? 'archive' : 'active';
}

export function parseEpicTab(raw: string | undefined): EpicTab | null {
  return raw === undefined ? 'produto' : raw in EPIC_TAB_LABELS ? (raw as EpicTab) : null;
}

/** The Kanban of a board filtered by one epic's cards (feature 029). */
export function epicBoardPath(projectId: string, epicId: string, prefix?: string | null): string {
  const base = boardPath(projectId, prefix);
  return `${base}${base.includes('?') ? '&' : '?'}epic=${encodeURIComponent(epicId)}`;
}

export function parsePipelinesTab(raw: string | undefined): PipelinesTab {
  return raw === 'technical' || raw === 'card_generation' ? raw : 'discover';
}
