import { useSyncExternalStore } from 'react';
import type { LogStream } from '../types/api';

export interface LogLine {
  stream: LogStream;
  chunk: string;
}

const MAX_LINES = 5000;
const EMPTY: LogLine[] = [];

/** Live log lines received over the WebSocket, keyed by card (`task:<id>`) or stage (`stage:<delivery>:<phase>`). */
class LogStore {
  private lines = new Map<string, LogLine[]>();
  private listeners = new Map<string, Set<() => void>>();

  append(key: string, line: LogLine): void {
    const next = [...(this.lines.get(key) ?? EMPTY), line];
    this.lines.set(key, next.length > MAX_LINES ? next.slice(-MAX_LINES) : next);
    this.listeners.get(key)?.forEach((fn) => fn());
  }

  clear(key: string): void {
    this.lines.delete(key);
    this.listeners.get(key)?.forEach((fn) => fn());
  }

  get(key: string): LogLine[] {
    return this.lines.get(key) ?? EMPTY;
  }

  subscribe(key: string, fn: () => void): () => void {
    const set = this.listeners.get(key) ?? new Set();
    set.add(fn);
    this.listeners.set(key, set);
    return () => set.delete(fn);
  }
}

export const logStore = new LogStore();

export const taskLogKey = (taskId: string) => `task:${taskId}`;
export const stageLogKey = (deliveryId: string, phase: string) => `stage:${deliveryId}:${phase}`;

export function useLiveLogs(key: string): LogLine[] {
  return useSyncExternalStore(
    (fn) => logStore.subscribe(key, fn),
    () => logStore.get(key),
  );
}
