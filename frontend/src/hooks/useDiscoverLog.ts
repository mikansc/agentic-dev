import { useSyncExternalStore } from 'react';

export interface DiscoverLogLine {
  turn_id: string;
  chunk: string;
}

export const MAX_DISCOVER_LOG_LINES = 200;
const EMPTY: DiscoverLogLine[] = [];

/** Live activity of the discover agent (DISCOVER_LOG), the last lines of each idea. */
class DiscoverLogStore {
  private lines = new Map<string, DiscoverLogLine[]>();
  private listeners = new Map<string, Set<() => void>>();

  append(ideaId: string, line: DiscoverLogLine): void {
    const next = [...(this.lines.get(ideaId) ?? EMPTY), line];
    this.lines.set(ideaId, next.length > MAX_DISCOVER_LOG_LINES ? next.slice(-MAX_DISCOVER_LOG_LINES) : next);
    this.listeners.get(ideaId)?.forEach((fn) => fn());
  }

  clear(ideaId: string): void {
    this.lines.delete(ideaId);
    this.listeners.get(ideaId)?.forEach((fn) => fn());
  }

  get(ideaId: string): DiscoverLogLine[] {
    return this.lines.get(ideaId) ?? EMPTY;
  }

  subscribe(ideaId: string, fn: () => void): () => void {
    const set = this.listeners.get(ideaId) ?? new Set();
    set.add(fn);
    this.listeners.set(ideaId, set);
    return () => set.delete(fn);
  }
}

export const discoverLogStore = new DiscoverLogStore();

/** Activity lines received for the idea; with `turnId`, only that turn's. */
export function useDiscoverLog(ideaId: string, turnId?: string | null): DiscoverLogLine[] {
  const lines = useSyncExternalStore(
    (fn) => discoverLogStore.subscribe(ideaId, fn),
    () => discoverLogStore.get(ideaId),
  );
  return turnId ? lines.filter((l) => l.turn_id === turnId) : lines;
}
