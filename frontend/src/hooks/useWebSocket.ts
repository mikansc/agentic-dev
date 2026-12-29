import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { wsUrl } from '../services/api';
import type {
  AgentRun,
  ArchivedCardQuery,
  CloneConfirmation,
  CloneRequestStateEvent,
  Epic,
  IdeaQuery,
  MachineClone,
  NoteListParams,
  ProjectClones,
  ServerEvent,
  SlotQueue,
  TaskCard,
} from '../types/api';
import { epicLogKey, logStore, taskLogKey } from './logStore';
import { discoverLogStore } from './useDiscoverLog';

export const queryKeys = {
  me: ['me'] as const,
  appSettings: ['appSettings'] as const,
  harnesses: ['harnesses'] as const,
  agentActions: ['agentActions'] as const,
  models: ['models'] as const,
  providerProfiles: ['providerProfiles'] as const,
  modelUsage: (id: string) => ['modelUsage', id] as const,
  tokens: ['tokens'] as const,
  /** The user's personal GitHub token metadata (D2). */
  githubPat: ['githubPat'] as const,
  /** The current user's runner machines (/runner, D12). */
  myRunners: ['myRunners'] as const,
  /** Global repository template catalog (/templates, RF-01). */
  repoTemplates: ['repoTemplates'] as const,
  /** The global agent tag catalog (epic b88e5fc2, D1). */
  agentTags: ['agentTags'] as const,
  /** Unified GitHub owner selector (/templates, D3). */
  githubOwners: ['githubOwners'] as const,
  /** `.gitignore` templates and licenses for a new repository (/templates, D5). */
  githubRepoOptions: ['githubRepoOptions'] as const,
  /** Shell operating picture (feature 037): job counts, tokens today, recent activity. */
  operationsSummary: (projectId?: string) => ['operations', 'summary', projectId ?? 'all'] as const,
  users: ['users'] as const,
  auditEvents: (offset: number) => ['auditEvents', offset] as const,
  projects: ['projects'] as const,
  project: (id: string) => ['project', id] as const,
  projectRepositories: (projectId: string) => ['projectRepositories', projectId] as const,
  projectAllRepositories: (projectId: string) => ['projectRepositories', projectId, 'all'] as const,
  pipeline: (id: string) => ['pipeline', id] as const,
  /** Cards of one board of the project, optionally of one epic only (features 026 and 029). */
  board: (projectId: string, boardId: string, epicId?: string) => ['board', projectId, boardId, epicId ?? 'all'] as const,
  /** Finalized cards of the project, across boards and epics (UC041); filters narrow the key. */
  archivedCards: (projectId: string, filters?: ArchivedCardQuery) =>
    filters === undefined
      ? (['archivedCards', projectId] as const)
      : (['archivedCards', projectId, filters] as const),
  /** Options of the finalized-cards filters (epics, requesters, `has_unrequested`) (D4). */
  archivedCardFilters: (projectId: string) => ['archivedCardFilters', projectId] as const,
  /** Direct card lookup by readable key (`?card=<key>`, D11). */
  cardByKey: (projectId: string, key: string) => ['cardByKey', projectId, key] as const,
  boards: (projectId: string) => ['boards', projectId] as const,
  boardColumns: (boardId: string) => ['boardColumns', boardId] as const,
  boardPipeline: (boardId: string) => ['boardPipeline', boardId] as const,
  epics: (projectId: string) => ['epics', projectId] as const,
  archivedEpics: (projectId: string) => ['archivedEpics', projectId] as const,
  epic: (projectId: string, epicId: string) => ['epic', projectId, epicId] as const,
  epicProgress: (projectId: string, epicId: string) => ['epicProgress', projectId, epicId] as const,
  decisionVersions: (projectId: string, epicId: string, key: string) =>
    ['decisionVersions', projectId, epicId, key] as const,
  epicUsage: (projectId: string, epicId: string) => ['epicUsage', projectId, epicId] as const,
  epicReport: (projectId: string, epicId: string) => ['epicReport', projectId, epicId] as const,
  /** The epic's most recent card generation run, with its fallback metadata (epic 3d2a411e, D6). */
  epicCardGenerationRun: (projectId: string, epicId: string) =>
    ['epicCardGenerationRun', projectId, epicId] as const,
  /** Primary attempt logs of a card generation run, read on demand and immutable once finished. */
  epicRunFallbackLogs: (projectId: string, epicId: string, runId: string) =>
    ['epicRunFallbackLogs', projectId, epicId, runId] as const,
  cardLogs: (cardId: string) => ['cardLogs', cardId] as const,
  agents: (projectId: string) => ['agents', projectId] as const,
  agent: (projectId: string, agentId: string) => ['agents', projectId, agentId] as const,
  cardRuns: (cardId: string) => ['cardRuns', cardId] as const,
  cardRunFallbackLogs: (cardId: string, runId: string) => ['cardRunFallbackLogs', cardId, runId] as const,
  cardRunContext: (cardId: string, runId: string) => ['cardRunContext', cardId, runId] as const,
  cardChain: (cardId: string) => ['cardChain', cardId] as const,
  cardHandoffs: (cardId: string) => ['cardHandoffs', cardId] as const,
  /** Ideas of the project; filters narrow the key, and the prefix without them reaches every variant. */
  ideas: (projectId: string, filters?: IdeaQuery) =>
    filters === undefined ? (['ideas', projectId] as const) : (['ideas', projectId, filters] as const),
  idea: (ideaId: string) => ['idea', ideaId] as const,
  /** Compact fallback metadata for turns of a Discover/technical conversation (epic 3d2a411e, D6). */
  ideaTurnFallbacks: (ideaId: string) => ['ideaTurnFallbacks', ideaId] as const,
  /** Primary attempt logs of a Discover/technical turn, read on demand and immutable once finished. */
  ideaTurnFallbackLogs: (ideaId: string, turnId: string) => ['ideaTurnFallbackLogs', ideaId, turnId] as const,
  notes: ['notes'] as const,
  notesList: (filters: Omit<NoteListParams, 'offset'> = {}) => ['notes', filters] as const,
  githubIssues: (projectId: string, repositoryId: string, filters: object) =>
    ['githubIssues', projectId, repositoryId, filters] as const,
  githubLabels: (projectId: string, repositoryId: string) => ['githubLabels', projectId, repositoryId] as const,
  usageSummary: (query: object) => ['usage', 'summary', query] as const,
  handoffMetrics: (query: object) => ['usage', 'handoff-metrics', query] as const,
  agentCalls: (projectId: string, query: object) => ['usage', 'calls', projectId, query] as const,
  agentCall: (projectId: string, callId: string) => ['usage', 'call', projectId, callId] as const,
  agentCallGroups: (projectId: string, query: object) => ['usage', 'call-groups', projectId, query] as const,
  usageAgents: (projectId: string) => ['usage', 'agents', projectId] as const,
  slotQueue: (projectId: string) => ['slotQueue', projectId] as const,
  /** The project's clone on each of the user's machines (epic 3a00a718, D12). */
  projectClones: (projectId: string) => ['projectClones', projectId] as const,
  projectClonesGrouped: (projectId: string) => ['projectClones', projectId, 'grouped'] as const,
  /** The clone a card asked for, waiting for the current user's confirmation (D9, D12). */
  pendingClone: (projectId: string) => ['pendingClone', projectId] as const,
  /** Informational GitHub access of the project's repositories (FR-029); refreshed by `PROJECT_UPDATED`. */
  repositoryAccess: (projectId: string) => ['repositoryAccess', projectId] as const,
  /** The repositories the user's GitHub token can see, for the repository picker. */
  githubRepositories: ['githubRepositories'] as const,
  /** A file of an idea's context with its content, read by the viewer (epic a3d8de89, D3). */
  ideaFile: (ideaId: string, fileId: string) => ['ideaFile', ideaId, fileId] as const,
  /** What restarting a discover idea from a message would discard (RestartDialog). */
  restartPreview: (ideaId: string, messageId: string) => ['restartPreview', ideaId, messageId] as const,
};

/**
 * Leading segments shared by every variant of a `queryKeys` factory, for partial-match `invalidateQueries` /
 * `getQueriesData` / `setQueriesData` calls (issue #448). Keyed by the factory they prefix; the contract test checks
 * that each one still prefixes the factory's key.
 */
export const queryKeyPrefixes = {
  /** Every board list of the project, whatever the board and epic filter (`queryKeys.board`). */
  board: (projectId: string) => ['board', projectId] as const,
  /** Every card looked up by key in the project (`queryKeys.cardByKey`). */
  cardByKey: (projectId: string) => ['cardByKey', projectId] as const,
  /** Every cached epic of the project (`queryKeys.epic`). */
  epic: (projectId: string) => ['epic', projectId] as const,
  /** Every usage triage list of the project, whatever the query (`queryKeys.agentCallGroups`). */
  agentCallGroups: (projectId: string) => ['usage', 'call-groups', projectId] as const,
  /** Every page of the audit trail (`queryKeys.auditEvents`). */
  auditEvents: ['auditEvents'] as const,
} satisfies Partial<Record<keyof typeof queryKeys, readonly unknown[] | ((...args: string[]) => readonly unknown[])>>;

/** What `applyServerEvent` does to a cached key on an event. */
export type CacheEffect = 'invalidate' | 'remove' | 'set';

export interface QueryKeyInvalidation {
  /** Backend entities the key's data derives from. */
  sources: readonly string[];
  /** Every event that changes the key, and its effect; reconnection (`onOpen`) is out of the matrix. */
  events: Partial<Record<ServerEvent['type'], CacheEffect>>;
  /** Why no event changes the key; required when `events` is empty. */
  reason?: string;
}

const OWN_MUTATIONS = 'changes only through mutations of the current user, which update the cache themselves';

/**
 * Entities and WebSocket events behind each `queryKeys` factory (issue #431, `.agents/rules/frontend-hooks.md`).
 * `useWebSocket.contract.test.ts` checks it against `applyServerEvent` in both directions.
 */
export const queryKeyInvalidationMatrix = {
  me: { sources: ['user'], events: {}, reason: OWN_MUTATIONS },
  appSettings: { sources: ['settings'], events: {}, reason: OWN_MUTATIONS },
  harnesses: { sources: ['harness'], events: {}, reason: 'instance catalog, no WebSocket event' },
  agentActions: { sources: ['agentAction'], events: {}, reason: 'static catalog of the MCP server, no WebSocket event' },
  models: { sources: ['model'], events: {}, reason: OWN_MUTATIONS },
  providerProfiles: { sources: ['providerProfile'], events: {}, reason: OWN_MUTATIONS },
  modelUsage: { sources: ['model', 'agent'], events: {}, reason: 'read on demand before a model change' },
  tokens: { sources: ['apiToken'], events: {}, reason: OWN_MUTATIONS },
  githubPat: { sources: ['githubPat'], events: {}, reason: OWN_MUTATIONS },
  myRunners: { sources: ['runner', 'clone'], events: { RUNNER_STATUS: 'invalidate', CLONE_STATE: 'invalidate' } },
  repoTemplates: { sources: ['repoTemplate'], events: {}, reason: OWN_MUTATIONS },
  agentTags: {
    sources: ['agentTag', 'agent'],
    events: { AGENT_TAGS_CHANGED: 'invalidate', AGENTS_CHANGED: 'invalidate' },
  },
  githubOwners: { sources: ['github'], events: {}, reason: 'external GitHub data, no WebSocket event' },
  githubRepoOptions: { sources: ['github'], events: {}, reason: 'external GitHub data, no WebSocket event' },
  operationsSummary: {
    sources: ['card', 'epic', 'agentCall'],
    events: {},
    reason: 'polled with refetchInterval (useOperationsSummary)',
  },
  users: { sources: ['user'], events: {}, reason: OWN_MUTATIONS },
  auditEvents: { sources: ['auditEvent'], events: {}, reason: 'append-only log read on demand' },
  projects: { sources: ['project'], events: { PROJECT_UPDATED: 'invalidate' } },
  project: { sources: ['project'], events: { PROJECT_UPDATED: 'invalidate' } },
  projectRepositories: { sources: ['project', 'projectRepository'], events: { PROJECT_UPDATED: 'invalidate' } },
  projectAllRepositories: { sources: ['project', 'projectRepository'], events: { PROJECT_UPDATED: 'invalidate' } },
  pipeline: { sources: ['project', 'agent'], events: { AGENTS_CHANGED: 'invalidate' } },
  board: {
    sources: ['card', 'epic'],
    events: { CARD_UPDATED: 'set', CARD_DELETED: 'set', EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'invalidate' },
  },
  archivedCards: {
    sources: ['card', 'epic'],
    // CARD_UPDATED only when the card got archived.
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'invalidate', EPIC_DELETED: 'invalidate' },
  },
  archivedCardFilters: {
    sources: ['card', 'epic', 'user'],
    // CARD_UPDATED only when the card got archived.
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'invalidate', EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'invalidate' },
  },
  cardByKey: { sources: ['card'], events: { CARD_UPDATED: 'set', CARD_DELETED: 'remove' } },
  boards: { sources: ['board'], events: { BOARDS_UPDATED: 'invalidate' } },
  boardColumns: { sources: ['board'], events: { BOARDS_UPDATED: 'invalidate' } },
  boardPipeline: { sources: ['board', 'agent'], events: { BOARDS_UPDATED: 'invalidate', AGENTS_CHANGED: 'invalidate' } },
  epics: {
    sources: ['epic', 'card'],
    // Card events refresh it through the card's epic, and the cached epic a relinked card left.
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'invalidate', EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'invalidate' },
  },
  archivedEpics: { sources: ['epic'], events: { EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'invalidate' } },
  epic: {
    sources: ['epic', 'card', 'project', 'projectRepository'],
    events: {
      CARD_UPDATED: 'set',
      CARD_DELETED: 'set',
      EPIC_UPDATED: 'invalidate',
      EPIC_DELETED: 'remove',
      PROJECT_UPDATED: 'invalidate',
    },
  },
  epicProgress: {
    sources: ['epic', 'card'],
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'invalidate', EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'remove' },
  },
  decisionVersions: { sources: ['epicDecision'], events: {}, reason: OWN_MUTATIONS },
  epicUsage: {
    sources: ['epic', 'card', 'agentCall'],
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'invalidate', EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'remove' },
  },
  epicReport: {
    sources: ['epic', 'card'],
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'invalidate', EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'remove' },
  },
  epicCardGenerationRun: {
    sources: ['epic', 'agentRun'],
    events: { EPIC_UPDATED: 'invalidate', EPIC_DELETED: 'remove', AGENT_RUN_UPDATED: 'invalidate' },
  },
  epicRunFallbackLogs: { sources: ['epic', 'agentRun'], events: { EPIC_DELETED: 'remove' } },
  cardLogs: { sources: ['card', 'agentRun'], events: { CARD_DELETED: 'remove' } },
  agents: { sources: ['agent', 'agentTag'], events: { AGENTS_CHANGED: 'invalidate', AGENT_TAGS_CHANGED: 'invalidate' } },
  agent: { sources: ['agent', 'agentTag'], events: { AGENTS_CHANGED: 'invalidate', AGENT_TAGS_CHANGED: 'invalidate' } },
  cardRuns: { sources: ['card', 'agentRun'], events: { CARD_DELETED: 'remove', AGENT_RUN_UPDATED: 'invalidate' } },
  cardRunFallbackLogs: { sources: ['card', 'agentRun'], events: { CARD_DELETED: 'remove' } },
  cardRunContext: { sources: ['card', 'agentRun'], events: { CARD_DELETED: 'remove' }, reason: 'immutable registry of what the run received' },
  cardChain: {
    sources: ['card', 'agentRun', 'agent'],
    events: { CARD_UPDATED: 'invalidate', CARD_DELETED: 'remove', AGENT_RUN_UPDATED: 'invalidate', AGENTS_CHANGED: 'invalidate' },
  },
  cardHandoffs: { sources: ['card', 'handoff'], events: { CARD_DELETED: 'remove', CARD_HANDOFF: 'invalidate' } },
  ideas: { sources: ['idea'], events: { DISCOVER_UPDATED: 'invalidate' } },
  idea: { sources: ['idea'], events: { DISCOVER_UPDATED: 'invalidate' } },
  ideaTurnFallbacks: { sources: ['idea'], events: { DISCOVER_UPDATED: 'invalidate' } },
  ideaTurnFallbackLogs: { sources: ['idea'], events: {}, reason: 'immutable primary-attempt logs per turn_id' },
  notes: { sources: ['note'], events: {}, reason: OWN_MUTATIONS },
  notesList: { sources: ['note'], events: {}, reason: OWN_MUTATIONS },
  githubIssues: { sources: ['github'], events: {}, reason: 'external GitHub data, no WebSocket event' },
  githubLabels: { sources: ['github'], events: {}, reason: 'external GitHub data, no WebSocket event' },
  usageSummary: { sources: ['agentCall'], events: {}, reason: 'usage report read on demand, no WebSocket event' },
  handoffMetrics: { sources: ['agentRun', 'handoff'], events: {}, reason: 'metrics report read on demand, no WebSocket event' },
  agentCalls: { sources: ['agentCall'], events: {}, reason: 'usage report read on demand, no WebSocket event' },
  agentCall: { sources: ['agentCall'], events: {}, reason: 'immutable call record' },
  agentCallGroups: { sources: ['agentCall'], events: {}, reason: 'usage report read on demand, no WebSocket event' },
  usageAgents: { sources: ['agentCall'], events: {}, reason: 'usage report read on demand, no WebSocket event' },
  slotQueue: { sources: ['slotQueue'], events: { SLOT_QUEUE: 'set' } },
  projectClones: { sources: ['runner', 'clone'], events: { RUNNER_STATUS: 'invalidate', CLONE_STATE: 'set' } },
  projectClonesGrouped: {
    sources: ['runner', 'clone', 'projectRepository'],
    events: { RUNNER_STATUS: 'invalidate', CLONE_STATE: 'set' },
  },
  pendingClone: { sources: ['cloneRequest', 'runner'], events: { RUNNER_STATUS: 'invalidate', CLONE_REQUEST_STATE: 'set' } },
  repositoryAccess: { sources: ['project', 'projectRepository', 'github'], events: { PROJECT_UPDATED: 'invalidate' } },
  githubRepositories: { sources: ['github'], events: {}, reason: 'external GitHub data, no WebSocket event' },
  restartPreview: { sources: ['idea'], events: { DISCOVER_UPDATED: 'invalidate' } },
  ideaFile: { sources: ['idea'], events: { DISCOVER_UPDATED: 'invalidate' } },
} satisfies Record<keyof typeof queryKeys, QueryKeyInvalidation>;

/** Whether a cached board list (`queryKeys.board`) shows the card: same board, matching epic, not archived. */
export function boardShowsCard(key: readonly unknown[], card: TaskCard): boolean {
  const [, , boardId, filter] = key;
  return !card.is_archived && boardId === card.board_id && (filter === 'all' || filter === card.epic_id);
}

/** Replaces a run in place, or appends it (the list component orders runs itself). The broadcast never carries the
 * context registry (D13), so a run that already has one keeps it instead of losing the summary. */
function upsertRun(runs: AgentRun[] | undefined, run: AgentRun): AgentRun[] | undefined {
  if (!runs) return runs;
  const merge = (previous: AgentRun): AgentRun =>
    run.context == null && previous.context != null ? { ...run, context: previous.context } : run;
  return runs.some((r) => r.id === run.id) ? runs.map((r) => (r.id === run.id ? merge(r) : r)) : [...runs, run];
}

function upsert(cards: TaskCard[] | undefined, card: TaskCard, keep: boolean): TaskCard[] | undefined {
  if (!cards) return cards;
  const rest = cards.filter((c) => c.id !== card.id);
  return keep ? [...rest, card] : rest;
}

/** Removes the card from the cached epics other than `keep`, refreshing their progress and reports. */
function dropFromEpics(client: QueryClient, projectId: string, cardId: string, keep: string | null): void {
  for (const [key, epic] of client.getQueriesData<Epic>({ queryKey: ['epic', projectId] })) {
    const epicId = key[2] as string;
    if (epicId === keep || !epic?.cards?.some((c) => c.id === cardId)) continue;
    client.setQueryData<Epic>(key, { ...epic, cards: epic.cards.filter((c) => c.id !== cardId) });
    invalidateEpicDerived(client, projectId, epicId);
  }
}

function invalidateEpicDerived(client: QueryClient, projectId: string, epicId: string): void {
  void client.invalidateQueries({ queryKey: queryKeys.epicProgress(projectId, epicId) });
  void client.invalidateQueries({ queryKey: queryKeys.epicReport(projectId, epicId) });
  void client.invalidateQueries({ queryKey: queryKeys.epicUsage(projectId, epicId) });
  void client.invalidateQueries({ queryKey: queryKeys.epics(projectId) });
}

/** Replaces the machine's row of the project's clones (D11); refetches when the row is not cached. */
export function applyCloneState(
  client: QueryClient,
  projectId: string,
  machine: MachineClone,
  repositoryId?: string | null,
): void {
  const key = queryKeys.projectClones(projectId);
  const rows = client.getQueryData<MachineClone[]>(key);
  if (rows !== undefined) {
    if (!rows.some((m) => m.runner_id === machine.runner_id)) {
      void client.invalidateQueries({ queryKey: key });
    } else {
      client.setQueryData<MachineClone[]>(key, rows.map((m) => (m.runner_id === machine.runner_id ? machine : m)));
    }
  }

  const groupedKey = queryKeys.projectClonesGrouped(projectId);
  const grouped = client.getQueryData<ProjectClones>(groupedKey);
  if (grouped !== undefined) {
    // Without the repository, a row cannot be told apart among several repositories: refetch instead of
    // overwriting every repository's row of the machine (R8).
    if (!repositoryId && (grouped.repositories?.length ?? 0) > 1) {
      void client.invalidateQueries({ queryKey: groupedKey });
      return;
    }
    const repoMatches = (grouped.repositories ?? []).filter((r) => !repositoryId || r.repository_id === repositoryId);
    const hasMachine =
      grouped.machines.some((m) => m.runner_id === machine.runner_id) ||
      repoMatches.some((r) => r.machines.some((m) => m.runner_id === machine.runner_id));
    if (!hasMachine) {
      void client.invalidateQueries({ queryKey: groupedKey });
      return;
    }
    client.setQueryData<ProjectClones>(groupedKey, {
      machines: grouped.machines.map((m) => (m.runner_id === machine.runner_id ? machine : m)),
      repositories: grouped.repositories?.map((repo) =>
        !repositoryId || repo.repository_id === repositoryId
          ? {
              ...repo,
              machines: repo.machines.map((m) => (m.runner_id === machine.runner_id ? machine : m)),
            }
          : repo,
      ),
    });
  } else if (rows === undefined) {
    void client.invalidateQueries({ queryKey: key });
  }
}

/**
 * Cache updates shared by the project socket and the socket without a project (epic 2866c246, D5, D6):
 * RUNNER_STATUS refreshes the machines, and CLONE_STATE refreshes them too, since deletion, rescan and an
 * external removal change the projects, sizes and last activity each machine shows.
 */
export function applyRunnerEvent(client: QueryClient, event: ServerEvent): void {
  if (event.type === 'RUNNER_STATUS' || event.type === 'CLONE_STATE') {
    void client.invalidateQueries({ queryKey: queryKeys.myRunners });
  }
}

/**
 * Opens or closes the clone confirmation of the event's project (D9): a request awaiting confirmation replaces the
 * cached one; any other status clears it, when it is the cached request. Every tab of the user gets the event.
 */
export function applyCloneRequestState(client: QueryClient, event: CloneRequestStateEvent): void {
  const key = queryKeys.pendingClone(event.project_id);
  if (event.confirmation) {
    client.setQueryData<CloneConfirmation | null>(key, event.confirmation);
    return;
  }
  const cached = client.getQueryData<CloneConfirmation | null>(key);
  if (
    cached &&
    (cached.request_id === event.request_id ||
      (event.batch_id && (cached.batch_id === event.batch_id || cached.request_id === event.batch_id)))
  ) {
    client.setQueryData<CloneConfirmation | null>(key, null);
  }
}

/** Applies one server event to the React Query cache (and the live log store). */
export function applyServerEvent(client: QueryClient, projectId: string, event: ServerEvent): void {
  switch (event.type) {
    case 'CARD_UPDATED': {
      const { card } = event;
      const boardQueries = client.getQueriesData<TaskCard[]>({ queryKey: ['board', projectId] });
      // D11: a card changing boards leaves one list and enters another. The event carries only the new
      // `board_id`, so the origin is the cached board list that held the card before this event.
      const originBoards = new Set<string>();
      for (const [key, cards] of boardQueries) {
        const boardId = key[2];
        if (typeof boardId === 'string' && boardId !== card.board_id && cards?.some((c) => c.id === card.id)) {
          originBoards.add(boardId);
        }
      }
      for (const [key] of boardQueries) {
        client.setQueryData<TaskCard[]>(key, (old) => upsert(old, card, boardShowsCard(key, card)));
      }
      if (originBoards.size > 0) {
        // Reconcile both lists against the server after the move; an update within the same board is
        // already applied above and needs no refetch (D10).
        void client.invalidateQueries({ queryKey: ['board', projectId, card.board_id] });
        for (const boardId of originBoards) {
          void client.invalidateQueries({ queryKey: ['board', projectId, boardId] });
        }
      }
      const epicId = card.epic_id;
      // Relinking (feature 014) moves the card out of the epic it belonged to.
      dropFromEpics(client, projectId, card.id, epicId);
      if (epicId) {
        client.setQueryData<Epic>(queryKeys.epic(projectId, epicId), (old) =>
          old ? { ...old, cards: upsert(old.cards, card, true) ?? [] } : old,
        );
        invalidateEpicDerived(client, projectId, epicId);
      }
      // The chain view's statuses and allowed actions follow the card (feature 016).
      void client.invalidateQueries({ queryKey: queryKeys.cardChain(card.id) });
      // The drawer opened by key (`?card=<key>`) shows the card as it is now.
      for (const [key, cached] of client.getQueriesData<TaskCard>({ queryKey: ['cardByKey', projectId] })) {
        if (cached?.id === card.id) client.setQueryData<TaskCard>(key, card);
      }
      // A card that just got archived leaves the boards and enters the finalized list (UC041).
      if (card.is_archived) {
        void client.invalidateQueries({ queryKey: queryKeys.archivedCards(projectId) });
        void client.invalidateQueries({ queryKey: queryKeys.archivedCardFilters(projectId) });
      }
      break;
    }
    case 'CARD_DELETED':
      for (const [key] of client.getQueriesData<TaskCard[]>({ queryKey: ['board', projectId] })) {
        client.setQueryData<TaskCard[]>(key, (old) => old?.filter((c) => c.id !== event.card_id));
      }
      dropFromEpics(client, projectId, event.card_id, null);
      // The epic's counts and progress change even when the epic itself is not cached.
      if (event.epic_id) invalidateEpicDerived(client, projectId, event.epic_id);
      void client.invalidateQueries({ queryKey: queryKeys.archivedCards(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.archivedCardFilters(projectId) });
      client.removeQueries({ queryKey: queryKeys.cardLogs(event.card_id) });
      client.removeQueries({ queryKey: queryKeys.cardRuns(event.card_id) });
      client.removeQueries({ queryKey: ['cardRunFallbackLogs', event.card_id] });
      client.removeQueries({ queryKey: ['cardRunContext', event.card_id] });
      client.removeQueries({ queryKey: queryKeys.cardChain(event.card_id) });
      client.removeQueries({ queryKey: queryKeys.cardHandoffs(event.card_id) });
      for (const [key, cached] of client.getQueriesData<TaskCard>({ queryKey: ['cardByKey', projectId] })) {
        if (cached?.id === event.card_id) client.removeQueries({ queryKey: key, exact: true });
      }
      break;
    case 'CARD_HANDOFF':
      // A new handoff version of the card (feature 027): its tab and the runs that consumed it refetch.
      void client.invalidateQueries({ queryKey: queryKeys.cardHandoffs(event.card_id) });
      break;
    case 'SLOT_QUEUE':
      // Positions of the items waiting for a runner slot (feature 028); statuses come with CARD/EPIC_UPDATED.
      client.setQueryData<SlotQueue>(queryKeys.slotQueue(projectId), { items: event.items });
      break;
    case 'LOG_STREAM':
      logStore.append(taskLogKey(event.task_id), { stream: event.stream, chunk: event.chunk });
      break;
    case 'EPIC_LOG':
      logStore.append(epicLogKey(event.epic_id), { stream: event.stream, chunk: event.chunk });
      break;
    case 'EPIC_UPDATED':
      void client.invalidateQueries({ queryKey: queryKeys.epic(projectId, event.epic_id) });
      void client.invalidateQueries({ queryKey: queryKeys.epicCardGenerationRun(projectId, event.epic_id) });
      invalidateEpicDerived(client, projectId, event.epic_id);
      void client.invalidateQueries({ queryKey: queryKeys.archivedEpics(projectId) });
      // Archiving hides the epic's cards from the boards and renames its option in the finalized filters.
      void client.invalidateQueries({ queryKey: ['board', projectId] });
      void client.invalidateQueries({ queryKey: queryKeys.archivedCardFilters(projectId) });
      break;
    case 'EPIC_DELETED':
      client.removeQueries({ queryKey: queryKeys.epic(projectId, event.epic_id) });
      client.removeQueries({ queryKey: queryKeys.epicProgress(projectId, event.epic_id) });
      client.removeQueries({ queryKey: queryKeys.epicReport(projectId, event.epic_id) });
      client.removeQueries({ queryKey: queryKeys.epicUsage(projectId, event.epic_id) });
      client.removeQueries({ queryKey: queryKeys.epicCardGenerationRun(projectId, event.epic_id) });
      client.removeQueries({ queryKey: ['epicRunFallbackLogs', projectId, event.epic_id] });
      void client.invalidateQueries({ queryKey: queryKeys.epics(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.archivedEpics(projectId) });
      void client.invalidateQueries({ queryKey: ['board', projectId] });
      // Deleting an epic removes its cards from the finalized list and its option from the filters.
      void client.invalidateQueries({ queryKey: queryKeys.archivedCards(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.archivedCardFilters(projectId) });
      break;
    case 'AGENT_RUN_UPDATED': {
      const { run } = event;
      if (run.card_id) {
        const cached = client.getQueryData<AgentRun[]>(queryKeys.cardRuns(run.card_id));
        client.setQueryData<AgentRun[]>(queryKeys.cardRuns(run.card_id), (old) => upsertRun(old, run));
        // The registry is written when the step is dispatched or finishes, after the broadcast row: refetch when the
        // cached run still has none, so the summary appears without a reload (D13).
        if (cached && run.context == null && !cached.some((r) => r.id === run.id && r.context != null)) {
          void client.invalidateQueries({ queryKey: queryKeys.cardRuns(run.card_id) });
        }
        void client.invalidateQueries({ queryKey: queryKeys.cardChain(run.card_id) });
      }
      if (run.epic_id && run.scope === 'card_generation') {
        // Refetched rather than rewritten: events may arrive out of order, and the endpoint holds the newest run.
        void client.invalidateQueries({ queryKey: queryKeys.epicCardGenerationRun(projectId, run.epic_id) });
      }
      break;
    }
    case 'BOARDS_UPDATED':
      // A board was created, renamed, made default or deleted, or its columns changed (feature 026).
      void client.invalidateQueries({ queryKey: queryKeys.boards(projectId) });
      void client.invalidateQueries({ queryKey: ['boardColumns'] });
      void client.invalidateQueries({ queryKey: ['boardPipeline'] });
      break;
    case 'AGENTS_CHANGED':
      void client.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.agentTags });
      void client.invalidateQueries({ queryKey: queryKeys.pipeline(projectId) });
      void client.invalidateQueries({ queryKey: ['boardPipeline'] });
      // Agent versions and the column chains shown in an open card change too.
      void client.invalidateQueries({ queryKey: ['cardChain'] });
      break;
    case 'AGENT_TAGS_CHANGED':
      // Tag catalog counts and agent tag badges change without affecting pipelines or card chains.
      void client.invalidateQueries({ queryKey: queryKeys.agentTags });
      void client.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      break;
    case 'DISCOVER_UPDATED':
      void client.invalidateQueries({ queryKey: queryKeys.ideas(projectId) });
      void client.invalidateQueries({ queryKey: queryKeys.idea(event.idea_id) });
      void client.invalidateQueries({ queryKey: queryKeys.ideaTurnFallbacks(event.idea_id) });
      // The idea changed: an open restart dialog refetches what the reset discards, whatever the message (`queryKeys.restartPreview`).
      void client.invalidateQueries({ queryKey: ['restartPreview', event.idea_id] });
      // The context changed: an open file viewer refetches (a file someone deleted answers 404 and says so; `queryKeys.ideaFile`).
      void client.invalidateQueries({ queryKey: ['ideaFile', event.idea_id] });
      break;
    case 'DISCOVER_LOG':
      discoverLogStore.append(event.idea_id, { turn_id: event.turn_id, chunk: event.chunk });
      break;
    case 'RUNNER_STATUS':
      // One of the user's own machines changed (D8): the runner page and the navbar status refetch.
      applyRunnerEvent(client, event);
      // A machine came online, went away or found a clone: the machine rows of the settings too.
      void client.invalidateQueries({ queryKey: ['projectClones'] });
      // The machines a pending clone may go to changed too.
      void client.invalidateQueries({ queryKey: ['pendingClone'] });
      break;
    case 'CLONE_STATE':
      // The row belongs to one repository: the event's, else the machine row's own (R8).
      applyCloneState(client, event.project_id, event.machine, event.repository_id ?? event.machine.repository_id);
      // The machine's total size, activity and project list follow the clone (D5, D6).
      applyRunnerEvent(client, event);
      break;
    case 'CLONE_REQUEST_STATE':
      applyCloneRequestState(client, event);
      break;
    case 'PROJECT_UPDATED':
      // The project or one of its repository links changed (epic 1e9a218d, D2).
      void client.invalidateQueries({ queryKey: queryKeys.project(event.project_id) });
      void client.invalidateQueries({ queryKey: queryKeys.projects });
      void client.invalidateQueries({ queryKey: queryKeys.projectRepositories(event.project_id) });
      void client.invalidateQueries({ queryKey: queryKeys.repositoryAccess(event.project_id) });
      void client.invalidateQueries({ queryKey: queryKeyPrefixes.epic(event.project_id) });
      break;
    case 'PONG':
      break;
  }
}

interface ClientSocketHandlers {
  onOpen: () => void;
  onEvent: (event: ServerEvent) => void;
  onConnected: (connected: boolean) => void;
}

/** Opens a /ws/clients socket at `path`, reconnecting with backoff; returns the function that closes it. */
function openClientSocket(path: string, { onOpen, onEvent, onConnected }: ClientSocketHandlers): () => void {
  let socket: WebSocket | null = null;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let ping: ReturnType<typeof setInterval> | undefined;
  let attempts = 0;
  let disposed = false;

  const open = () => {
    socket = new WebSocket(wsUrl(path));
    socket.onopen = () => {
      attempts = 0;
      onConnected(true);
      onOpen();
      ping = setInterval(() => socket?.readyState === WebSocket.OPEN && socket.send('ping'), 20_000);
    };
    socket.onmessage = (msg: MessageEvent<string>) => {
      try {
        onEvent(JSON.parse(msg.data) as ServerEvent);
      } catch {
        /* ignore malformed frames */
      }
    };
    socket.onclose = () => {
      onConnected(false);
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
}

/** Keeps a WebSocket open to /ws/clients for the project, reconnecting with backoff. */
export function useWebSocket(projectId: string | undefined): { connected: boolean } {
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!projectId) return undefined;
    return openClientSocket(`/ws/clients?project_id=${projectId}`, {
      onConnected: setConnected,
      onOpen: () => {
        // Resync anything missed while disconnected.
        void queryClient.invalidateQueries({ queryKey: ['board', projectId] });
        void queryClient.invalidateQueries({ queryKey: queryKeys.archivedCards(projectId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.archivedCardFilters(projectId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.slotQueue(projectId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.myRunners });
        void queryClient.invalidateQueries({ queryKey: queryKeys.agentTags });
        void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      },
      onEvent: (event) => applyServerEvent(queryClient, projectId, event),
    });
  }, [projectId, queryClient]);

  return { connected };
}

/**
 * Keeps a WebSocket open to /ws/clients without a project, outside the project pages (the runner page,
 * D12): it only carries RUNNER_STATUS of the user's own machines.
 */
export function useRunnerSocket(enabled = true): { connected: boolean } {
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled) return undefined;
    return openClientSocket('/ws/clients', {
      onConnected: setConnected,
      onOpen: () => void queryClient.invalidateQueries({ queryKey: queryKeys.myRunners }),
      // Without a project, the socket still carries RUNNER_STATUS and CLONE_STATE of the user's machines.
      onEvent: (event) => applyRunnerEvent(queryClient, event),
    });
  }, [enabled, queryClient]);

  return { connected };
}
