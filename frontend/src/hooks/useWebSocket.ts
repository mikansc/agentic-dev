import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { wsUrl } from '../services/api';
import type { AgentRun, Delivery, DeliveryPhase, Project, ServerEvent, SlotQueue, TaskCard } from '../types/api';
import { logStore, stageLogKey, taskLogKey } from './logStore';
import { discoverLogStore } from './useDiscoverLog';

export const queryKeys = {
  me: ['me'] as const,
  appSettings: ['appSettings'] as const,
  tokens: ['tokens'] as const,
  users: ['users'] as const,
  auditEvents: (offset: number) => ['auditEvents', offset] as const,
  projects: ['projects'] as const,
  project: (id: string) => ['project', id] as const,
  pipeline: (id: string) => ['pipeline', id] as const,
  phases: (id: string) => ['phases', id] as const,
  /** Cards of one board of the project, optionally of one delivery only (feature 026). */
  board: (projectId: string, boardId: string, deliveryId?: string) =>
    ['board', projectId, boardId, deliveryId ?? 'all'] as const,
  boards: (projectId: string) => ['boards', projectId] as const,
  boardColumns: (boardId: string) => ['boardColumns', boardId] as const,
  boardPipeline: (boardId: string) => ['boardPipeline', boardId] as const,
  deliveries: (projectId: string) => ['deliveries', projectId] as const,
  archivedDeliveries: (projectId: string) => ['archivedDeliveries', projectId] as const,
  delivery: (projectId: string, deliveryId: string) => ['delivery', projectId, deliveryId] as const,
  deliveryReport: (projectId: string, deliveryId: string) => ['deliveryReport', projectId, deliveryId] as const,
  deliveryCards: (deliveryId: string) => ['deliveryCards', deliveryId] as const,
  cardLogs: (cardId: string) => ['cardLogs', cardId] as const,
  agents: (projectId: string) => ['agents', projectId] as const,
  agent: (projectId: string, agentId: string) => ['agents', projectId, agentId] as const,
  cardRuns: (cardId: string) => ['cardRuns', cardId] as const,
  cardChain: (cardId: string) => ['cardChain', cardId] as const,
  cardHandoffs: (cardId: string) => ['cardHandoffs', cardId] as const,
  stageRuns: (deliveryId: string, phase: DeliveryPhase) => ['stageRuns', deliveryId, phase] as const,
  ideas: (projectId: string) => ['ideas', projectId] as const,
  idea: (ideaId: string) => ['idea', ideaId] as const,
  usageSummary: (query: object) => ['usage', 'summary', query] as const,
  usageAgents: (projectId: string) => ['usage', 'agents', projectId] as const,
  slotQueue: (projectId: string) => ['slotQueue', projectId] as const,
};

/** Whether a cached board list (`queryKeys.board`) shows the card: same board, matching delivery, not archived. */
export function boardShowsCard(key: readonly unknown[], card: TaskCard): boolean {
  const [, , boardId, filter] = key;
  return !card.is_archived && boardId === card.board_id && (filter === 'all' || filter === card.delivery_id);
}

/** Replaces a run in place, or appends it (the list component orders runs itself). */
function upsertRun(runs: AgentRun[] | undefined, run: AgentRun): AgentRun[] | undefined {
  if (!runs) return runs;
  return runs.some((r) => r.id === run.id) ? runs.map((r) => (r.id === run.id ? run : r)) : [...runs, run];
}

function upsert(cards: TaskCard[] | undefined, card: TaskCard, keep: boolean): TaskCard[] | undefined {
  if (!cards) return cards;
  const rest = cards.filter((c) => c.id !== card.id);
  return keep ? [...rest, card] : rest;
}

/** Removes the card from the cached cards of every delivery but `keep`, refreshing their reports. */
function dropFromDeliveries(client: QueryClient, projectId: string, cardId: string, keep: string | null): void {
  for (const [key, cards] of client.getQueriesData<TaskCard[]>({ queryKey: ['deliveryCards'] })) {
    const deliveryId = key[1] as string;
    if (deliveryId === keep || !cards?.some((c) => c.id === cardId)) continue;
    client.setQueryData<TaskCard[]>(key, cards.filter((c) => c.id !== cardId));
    void client.invalidateQueries({ queryKey: queryKeys.deliveryReport(projectId, deliveryId) });
  }
  for (const [key, delivery] of client.getQueriesData<Delivery>({ queryKey: ['delivery', projectId] })) {
    const deliveryId = key[2] as string;
    if (deliveryId === keep || !delivery?.cards?.some((c) => c.id === cardId)) continue;
    client.setQueryData<Delivery>(key, { ...delivery, cards: delivery.cards.filter((c) => c.id !== cardId) });
    void client.invalidateQueries({ queryKey: queryKeys.deliveryReport(projectId, deliveryId) });
  }
}

/** Applies one server event to the React Query cache (and the live log store). */
export function applyServerEvent(client: QueryClient, projectId: string, event: ServerEvent): void {
  switch (event.type) {
    case 'CARD_UPDATED': {
      const { card } = event;
      for (const [key] of client.getQueriesData<TaskCard[]>({ queryKey: ['board', projectId] })) {
        client.setQueryData<TaskCard[]>(key, (old) => upsert(old, card, boardShowsCard(key, card)));
      }
      const deliveryId = card.delivery_id;
      // Relinking (feature 014) moves the card out of the delivery it belonged to.
      dropFromDeliveries(client, projectId, card.id, deliveryId);
      if (deliveryId) {
        client.setQueryData<TaskCard[]>(queryKeys.deliveryCards(deliveryId), (old) => upsert(old, card, true));
        client.setQueryData<Delivery>(queryKeys.delivery(projectId, deliveryId), (old) =>
          old ? { ...old, cards: upsert(old.cards, card, true) ?? [] } : old,
        );
      }
      // The chain view's statuses and allowed actions follow the card (feature 016).
      void client.invalidateQueries({ queryKey: queryKeys.cardChain(card.id) });
      break;
    }
    case 'CARD_DELETED':
      for (const [key] of client.getQueriesData<TaskCard[]>({ queryKey: ['board', projectId] })) {
        client.setQueryData<TaskCard[]>(key, (old) => old?.filter((c) => c.id !== event.card_id));
      }
      dropFromDeliveries(client, projectId, event.card_id, null);
      client.removeQueries({ queryKey: queryKeys.cardLogs(event.card_id) });
      client.removeQueries({ queryKey: queryKeys.cardRuns(event.card_id) });
      client.removeQueries({ queryKey: queryKeys.cardChain(event.card_id) });
      client.removeQueries({ queryKey: queryKeys.cardHandoffs(event.card_id) });
      break;
    case 'CARD_HANDOFF':
      // A new handoff version of the card (feature 027): its tab and the runs that consumed it refetch.
      void client.invalidateQueries({ queryKey: queryKeys.cardHandoffs(event.card_id) });
      break;
    case 'SLOT_QUEUE':
      // Positions of the items waiting for a runner slot (feature 028); statuses come with CARD/DELIVERY_UPDATED.
      client.setQueryData<SlotQueue>(queryKeys.slotQueue(projectId), { items: event.items });
      break;
    case 'LOG_STREAM':
      logStore.append(taskLogKey(event.task_id), { stream: event.stream, chunk: event.chunk });
      break;
    case 'STAGE_LOG':
      logStore.append(stageLogKey(event.delivery_id, event.phase), { stream: event.stream, chunk: event.chunk });
      break;
    case 'DELIVERY_UPDATED':
      void client.invalidateQueries({ queryKey: queryKeys.delivery(projectId, event.delivery_id) });
      void client.invalidateQueries({ queryKey: queryKeys.deliveryReport(projectId, event.delivery_id) });
      void client.invalidateQueries({ queryKey: queryKeys.deliveries(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.archivedDeliveries(projectId) });
      void client.invalidateQueries({ queryKey: ['board', projectId] });
      // Archiving the last active delivery unlocks phase editing (US2).
      void client.invalidateQueries({ queryKey: queryKeys.phases(projectId) });
      break;
    case 'DELIVERY_DELETED':
      client.removeQueries({ queryKey: queryKeys.delivery(projectId, event.delivery_id) });
      client.removeQueries({ queryKey: queryKeys.deliveryCards(event.delivery_id) });
      client.removeQueries({ queryKey: queryKeys.deliveryReport(projectId, event.delivery_id) });
      void client.invalidateQueries({ queryKey: queryKeys.deliveries(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.archivedDeliveries(projectId) });
      void client.invalidateQueries({ queryKey: ['board', projectId] });
      void client.invalidateQueries({ queryKey: queryKeys.phases(projectId) });
      break;
    case 'AGENT_RUN_UPDATED': {
      const { run } = event;
      if (run.card_id) {
        client.setQueryData<AgentRun[]>(queryKeys.cardRuns(run.card_id), (old) => upsertRun(old, run));
        void client.invalidateQueries({ queryKey: queryKeys.cardChain(run.card_id) });
      }
      if (run.delivery_id && run.scope === 'phase') {
        const key = queryKeys.stageRuns(run.delivery_id, run.target as DeliveryPhase);
        client.setQueryData<AgentRun[]>(key, (old) => upsertRun(old, run));
      }
      break;
    }
    case 'PHASES_UPDATED':
      // Renamed or removed phases change the phase pipelines and the agents' usages too.
      void client.invalidateQueries({ queryKey: queryKeys.phases(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.pipeline(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      break;
    case 'BOARDS_UPDATED':
      // A board was created, renamed, made default or deleted, or its columns changed (feature 026).
      void client.invalidateQueries({ queryKey: queryKeys.boards(projectId) });
      void client.invalidateQueries({ queryKey: ['boardColumns'] });
      void client.invalidateQueries({ queryKey: ['boardPipeline'] });
      break;
    case 'AGENTS_CHANGED':
      void client.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.pipeline(projectId) });
      void client.invalidateQueries({ queryKey: ['boardPipeline'] });
      // Agent versions and the column chains shown in an open card change too.
      void client.invalidateQueries({ queryKey: ['cardChain'] });
      break;
    case 'RUNNER_STATUS': {
      const patch = (p: Project): Project =>
        p.id === projectId ? { ...p, runner_online: event.online, runners: event.runners } : p;
      client.setQueryData<Project>(queryKeys.project(projectId), (old) => (old ? patch(old) : old));
      client.setQueryData<Project[]>(queryKeys.projects, (old) => old?.map(patch));
      break;
    }
    case 'DISCOVER_UPDATED':
      void client.invalidateQueries({ queryKey: queryKeys.ideas(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.idea(event.idea_id) });
      break;
    case 'DISCOVER_LOG':
      discoverLogStore.append(event.idea_id, { turn_id: event.turn_id, chunk: event.chunk });
      break;
    case 'PONG':
      break;
  }
}

/** Keeps a WebSocket open to /ws/clients for the project, reconnecting with backoff. */
export function useWebSocket(projectId: string | undefined): { connected: boolean } {
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!projectId) return undefined;
    let socket: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let ping: ReturnType<typeof setInterval> | undefined;
    let attempts = 0;
    let disposed = false;

    const open = () => {
      socket = new WebSocket(wsUrl(`/ws/clients?project_id=${projectId}`));
      socket.onopen = () => {
        attempts = 0;
        setConnected(true);
        // Resync anything missed while disconnected.
        void queryClient.invalidateQueries({ queryKey: ['board', projectId] });
        void queryClient.invalidateQueries({ queryKey: queryKeys.slotQueue(projectId) });
        ping = setInterval(() => socket?.readyState === WebSocket.OPEN && socket.send('ping'), 20_000);
      };
      socket.onmessage = (msg: MessageEvent<string>) => {
        try {
          applyServerEvent(queryClient, projectId, JSON.parse(msg.data) as ServerEvent);
        } catch {
          /* ignore malformed frames */
        }
      };
      socket.onclose = () => {
        setConnected(false);
        clearInterval(ping);
        if (disposed) return;
        attempts += 1;
        retry = setTimeout(open, Math.min(15_000, 500 * 2 ** attempts));
      };
    };
    open();

    return () => {
      disposed = true;
      clearTimeout(retry);
      clearInterval(ping);
      socket?.close();
    };
  }, [projectId, queryClient]);

  return { connected };
}
