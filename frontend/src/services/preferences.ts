/**
 * Interface preferences kept in this browser, per user. Storage may be unavailable
 * (private mode, blocked site data): reads then fall back to defaults and writes are dropped.
 */
export const RECENT_LIMIT = 5;

const key = (username: string, name: string) => `agentic:v1:${username}:${name}`;

function read(k: string): string | null {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
}

function write(k: string, value: string): void {
  try {
    localStorage.setItem(k, value);
  } catch {
    /* storage unavailable: keep working without persisting */
  }
}

export function recentProjectsKey(username: string): string {
  return key(username, 'recent-projects');
}

export function readRecent(username: string): string[] {
  const raw = read(recentProjectsKey(username));
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) && parsed.every((id) => typeof id === 'string') ? parsed.slice(0, RECENT_LIMIT) : [];
  } catch {
    return [];
  }
}

/** Fired on window after this tab changes the recent list (the `storage` event only reaches other tabs). */
export const RECENT_CHANGED_EVENT = 'agentic:recent-projects-changed';

function writeRecent(username: string, ids: string[]): void {
  write(recentProjectsKey(username), JSON.stringify(ids.slice(0, RECENT_LIMIT)));
  window.dispatchEvent(new Event(RECENT_CHANGED_EVENT));
}

export function touchRecent(username: string, projectId: string): void {
  writeRecent(username, [projectId, ...readRecent(username).filter((id) => id !== projectId)]);
}

export function removeRecent(username: string, projectId: string): void {
  writeRecent(username, readRecent(username).filter((id) => id !== projectId));
}

export function readSidebarCollapsed(username: string): boolean | null {
  const raw = read(key(username, 'sidebar-collapsed'));
  return raw === 'true' ? true : raw === 'false' ? false : null;
}

export function writeSidebarCollapsed(username: string, collapsed: boolean): void {
  write(key(username, 'sidebar-collapsed'), String(collapsed));
}

/** View mode of the agent catalog (feature 95bec8d8). */
export type AgentCatalogView = 'list' | 'grid';

/**
 * Every panel preference lives in one JSON object per user, so new settings do not
 * need another localStorage key. Unknown fields and invalid values are kept as read.
 */
export function panelSettingsKey(username: string): string {
  return key(username, 'panel-settings');
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function readPanelSettings(username: string): Record<string, unknown> {
  const raw = read(panelSettingsKey(username));
  if (!raw) return {};
  try {
    const parsed: unknown = JSON.parse(raw);
    return isRecord(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

/** Stores one panel setting while keeping the others already saved under the same key. */
export function writePanelSetting(username: string, name: string, value: unknown): void {
  write(panelSettingsKey(username), JSON.stringify({ ...readPanelSettings(username), [name]: value }));
}

export function readAgentCatalogView(username: string): AgentCatalogView | null {
  const value = readPanelSettings(username).agentCatalogView;
  return value === 'list' || value === 'grid' ? value : null;
}

export function writeAgentCatalogView(username: string, view: AgentCatalogView): void {
  writePanelSetting(username, 'agentCatalogView', view);
}

/** View mode of the notes list. */
export type NotesView = 'list' | 'grid';

export function readNotesView(username: string): NotesView | null {
  const value = readPanelSettings(username).notesView;
  return value === 'list' || value === 'grid' ? value : null;
}

export function writeNotesView(username: string, view: NotesView): void {
  writePanelSetting(username, 'notesView', view);
}

/** Last board viewed in the Kanban of a project, per user, stored by board id (feature 446bafea, D10). */
export function lastBoardKey(username: string, projectId: string): string {
  return key(username, `last-board:${projectId}`);
}

export function readLastBoardId(username: string, projectId: string): string | null {
  const raw = read(lastBoardKey(username, projectId));
  return raw ? raw : null;
}

export function writeLastBoardId(username: string, projectId: string, boardId: string | null): void {
  const k = lastBoardKey(username, projectId);
  if (!boardId) {
    try {
      localStorage.removeItem(k);
    } catch {
      /* storage unavailable: nothing to clear */
    }
    return;
  }
  write(k, boardId);
}

/** In-progress form drafts, scoped per form (feature 037, FR-021). Local work, not tied to the user key. */
export function draftKey(scope: string): string {
  return `agentic:v1:draft:${scope}`;
}

export function readDraft<T>(scope: string): T | null {
  const raw = read(draftKey(scope));
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return isRecord(parsed) ? (parsed as T) : null;
  } catch {
    return null;
  }
}

export function writeDraft(scope: string, value: unknown): void {
  write(draftKey(scope), JSON.stringify(value));
}

export function clearDraft(scope: string): void {
  try {
    localStorage.removeItem(draftKey(scope));
  } catch {
    /* storage unavailable: nothing to clear */
  }
}
