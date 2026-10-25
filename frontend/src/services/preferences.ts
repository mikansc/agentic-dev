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
