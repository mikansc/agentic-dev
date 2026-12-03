import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from '../services/api';
import type { RunnerMachine } from '../types/api';
import { queryKeys } from './useWebSocket';

/** A machine silent for longer than this is offline, as the backend's heartbeat timeout (D14). */
export const RUNNER_OFFLINE_AFTER_MS = 30_000;
/** How often the machines list refetches, keeping `last_seen_at` fresh between RUNNER_STATUS events. This is the
 * only polling of the screen: sizes and project details are refreshed on demand, after a rescan or a clone event
 * (epic 2866c246, D5). */
export const RUNNERS_REFETCH_MS = 10_000;
/** How often the 30 s rule is checked again locally. */
export const RUNNERS_TICK_MS = 5_000;

/**
 * Online by the server and heard from within 30 s. The second check turns the page offline even when
 * the event of the backend dropping the machine never arrives (the socket itself may be down, D14).
 */
export function isRunnerOnline(runner: RunnerMachine, now: number): boolean {
  if (!runner.online) return false;
  if (!runner.last_seen_at) return true;
  return now - new Date(runner.last_seen_at).getTime() <= RUNNER_OFFLINE_AFTER_MS;
}

function useNow(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

/** The current user's machines, each with its `online` already through the local 30 s rule. */
export function useMyRunners() {
  const query = useQuery({ queryKey: queryKeys.myRunners, queryFn: api.getMyRunners, refetchInterval: RUNNERS_REFETCH_MS });
  const now = useNow(RUNNERS_TICK_MS);
  const runners = query.data?.map((runner) => ({ ...runner, online: isRunnerOnline(runner, now) }));
  return { ...query, runners, anyOnline: runners?.some((r) => r.online) ?? false };
}
