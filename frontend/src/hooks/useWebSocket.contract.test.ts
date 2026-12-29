// Issue #431 guardrail: every queryKeys factory is mapped in queryKeyInvalidationMatrix to the WebSocket events that
// change it, and applyServerEvent matches the matrix in both directions (declared effects happen, nothing else does).
import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';
import hooksRule from '../../../.agents/rules/frontend-hooks.md?raw';
import { makeCard, makeEpic, makeRun } from '../test/factories';
import type { CloneConfirmation, MachineClone, ServerEvent } from '../types/api';
import { applyServerEvent, queryKeyInvalidationMatrix, queryKeyPrefixes, queryKeys, type CacheEffect } from './useWebSocket';

type Factories = typeof queryKeys;
type KeyName = keyof Factories;
type EventType = ServerEvent['type'];

const PROJECT = 'p1';
const EPIC = 'e1';
const BOARD = 'b1';
const REPOSITORY = 'repo1';
const card = makeCard({ project_id: PROJECT, epic_id: EPIC, board_id: BOARD });
const machine = { runner_id: 'r1', online: true } as MachineClone;
const confirmation = { request_id: 'rq1', project_id: PROJECT } as CloneConfirmation;

/** Arguments of each factory, pointing at the same project, board, epic, card, idea and agent. */
const keyArgs: { [K in KeyName]: Factories[K] extends (...args: infer A) => unknown ? A : null } = {
  me: null,
  appSettings: null,
  harnesses: null,
  agentActions: null,
  models: null,
  providerProfiles: null,
  modelUsage: ['m1'],
  tokens: null,
  githubPat: null,
  myRunners: null,
  repoTemplates: null,
  agentTags: null,
  githubOwners: null,
  githubRepoOptions: null,
  operationsSummary: [PROJECT],
  users: null,
  auditEvents: [0],
  projects: null,
  project: [PROJECT],
  projectRepositories: [PROJECT],
  projectAllRepositories: [PROJECT],
  pipeline: [PROJECT],
  board: [PROJECT, BOARD],
  archivedCards: [PROJECT],
  archivedCardFilters: [PROJECT],
  cardByKey: [PROJECT, card.key],
  boards: [PROJECT],
  boardColumns: [BOARD],
  boardPipeline: [BOARD],
  epics: [PROJECT],
  archivedEpics: [PROJECT],
  epic: [PROJECT, EPIC],
  epicProgress: [PROJECT, EPIC],
  decisionVersions: [PROJECT, EPIC, 'd1'],
  epicUsage: [PROJECT, EPIC],
  epicReport: [PROJECT, EPIC],
  epicCardGenerationRun: [PROJECT, EPIC],
  epicRunFallbackLogs: [PROJECT, EPIC, 'run-1'],
  cardLogs: [card.id],
  agents: [PROJECT],
  agent: [PROJECT, 'a1'],
  cardRuns: [card.id],
  cardRunFallbackLogs: [card.id, 'run-1'],
  cardRunContext: [card.id, 'run-1'],
  cardChain: [card.id],
  cardHandoffs: [card.id],
  ideas: [PROJECT, {}],
  idea: ['i1'],
  ideaTurnFallbacks: ['i1'],
  ideaTurnFallbackLogs: ['i1', 't1'],
  notes: null,
  notesList: [{}],
  githubIssues: [PROJECT, REPOSITORY, {}],
  githubLabels: [PROJECT, REPOSITORY],
  usageSummary: [{}],
  handoffMetrics: [{}],
  agentCalls: [PROJECT, {}],
  agentCall: [PROJECT, 'call1'],
  agentCallGroups: [PROJECT, {}],
  usageAgents: [PROJECT],
  slotQueue: [PROJECT],
  projectClones: [PROJECT],
  projectClonesGrouped: [PROJECT],
  pendingClone: [PROJECT],
  repositoryAccess: [PROJECT],
  githubRepositories: null,
  restartPreview: ['i1', 'm1'],
  ideaFile: ['i1', 'f1'],
};

/** Cached data some events rewrite in place (`set`); the other keys hold an opaque marker. */
const seedData: Partial<Record<KeyName, unknown>> = {
  board: [card],
  cardByKey: card,
  epic: makeEpic({ id: EPIC, project_id: PROJECT, cards: [card] }),
  cardRuns: [],
  // Differs from the event's items: setQueryData keeps the old reference of structurally equal data.
  slotQueue: { items: [{ card_id: 'queued' }] },
  projectClones: [machine],
  projectClonesGrouped: { machines: [machine], repositories: [] },
  pendingClone: confirmation,
};

/**
 * One event per type, about the cached entities. Conditional branches use the event that exercises them: the card
 * gets archived (finalized lists) and the clone request is closed (pending clone cleared).
 */
const sampleEvents: { [T in EventType]: Extract<ServerEvent, { type: T }> } = {
  CARD_UPDATED: { type: 'CARD_UPDATED', card: { ...card, is_archived: true } },
  CARD_DELETED: { type: 'CARD_DELETED', card_id: card.id, epic_id: EPIC },
  CARD_HANDOFF: { type: 'CARD_HANDOFF', card_id: card.id, column_key: 'doing', version: 2 },
  LOG_STREAM: { type: 'LOG_STREAM', task_id: card.id, job_id: null, stream: 'stdout', chunk: 'x' },
  EPIC_LOG: { type: 'EPIC_LOG', epic_id: EPIC, stream: 'stdout', chunk: 'x' },
  EPIC_UPDATED: { type: 'EPIC_UPDATED', epic_id: EPIC, status: 'planning', archived: true, product_in_review: false },
  EPIC_DELETED: { type: 'EPIC_DELETED', epic_id: EPIC },
  // Carries both a card and an epic scope so each branch of the handler (card runs, card generation run) runs.
  AGENT_RUN_UPDATED: {
    type: 'AGENT_RUN_UPDATED',
    run: makeRun({ card_id: card.id, epic_id: EPIC, scope: 'card_generation' }),
  },
  AGENTS_CHANGED: { type: 'AGENTS_CHANGED', project_id: PROJECT },
  AGENT_TAGS_CHANGED: { type: 'AGENT_TAGS_CHANGED', project_id: PROJECT },
  BOARDS_UPDATED: { type: 'BOARDS_UPDATED', project_id: PROJECT },
  SLOT_QUEUE: { type: 'SLOT_QUEUE', project_id: PROJECT, items: [] },
  RUNNER_STATUS: { type: 'RUNNER_STATUS', project_id: PROJECT, online: true, runners: ['r1'] },
  CLONE_STATE: { type: 'CLONE_STATE', project_id: PROJECT, runner_id: 'r1', machine: { ...machine, online: false } },
  CLONE_REQUEST_STATE: {
    type: 'CLONE_REQUEST_STATE',
    project_id: PROJECT,
    request_id: confirmation.request_id,
    status: 'cancelled',
    confirmation: null,
  },
  DISCOVER_UPDATED: { type: 'DISCOVER_UPDATED', idea_id: 'i1' },
  DISCOVER_LOG: { type: 'DISCOVER_LOG', idea_id: 'i1', turn_id: 't1', chunk: 'x' },
  PROJECT_UPDATED: { type: 'PROJECT_UPDATED', project_id: PROJECT },
  PONG: { type: 'PONG' },
};

const keyNames = Object.keys(queryKeys) as KeyName[];
const eventTypes = Object.keys(sampleEvents) as EventType[];

function keyOf(name: KeyName): readonly unknown[] {
  const factory = queryKeys[name] as readonly unknown[] | ((...args: unknown[]) => readonly unknown[]);
  return typeof factory === 'function' ? factory(...((keyArgs[name] ?? []) as unknown[])) : factory;
}

/** A client caching every key, so that cross-key branches (e.g. the cached epic holding a card) run as in the app. */
function seededClient(): { client: QueryClient; seeds: Map<KeyName, unknown> } {
  const client = new QueryClient();
  const seeds = new Map<KeyName, unknown>();
  for (const name of keyNames) {
    const data = name in seedData ? seedData[name] : { marker: name };
    client.setQueryData(keyOf(name), data);
    seeds.set(name, client.getQueryData(keyOf(name)));
  }
  return { client, seeds };
}

/** The effect the event had on the key, or null when it left the key untouched. */
function observedEffect(client: QueryClient, name: KeyName, seed: unknown): CacheEffect | null {
  const state = client.getQueryState(keyOf(name));
  if (!state) return 'remove';
  if (state.isInvalidated) return 'invalidate';
  if (state.data !== seed) return 'set';
  return null;
}

// Partial: a factory without an entry fails only the entry test below.
const matrix: Partial<Record<KeyName, { events: Partial<Record<EventType, CacheEffect>>; reason?: string }>> =
  queryKeyInvalidationMatrix;
const declared = (name: KeyName) => matrix[name]?.events ?? {};

describe('queryKeys invalidation contract (issue #431)', () => {
  it('documents derived cache keys in the frontend hooks rule', () => {
    expect(hooksRule).toMatch(/## Chaves de cache derivadas de entidades/);
    expect(hooksRule).toContain('queryKeyInvalidationMatrix');
  });

  it('declares a matrix entry for every queryKeys factory, and nothing else', () => {
    expect(keyNames.filter((name) => !(name in matrix))).toEqual([]);
    expect(Object.keys(matrix).filter((name) => !(name in queryKeys))).toEqual([]);
  });

  it('justifies every key that no event changes', () => {
    const unjustified = keyNames.filter(
      (name) => name in matrix && Object.keys(declared(name)).length === 0 && !matrix[name]?.reason?.trim(),
    );
    expect(unjustified).toEqual([]);
  });

  it('only declares known events', () => {
    const unknown = keyNames.flatMap((name) =>
      Object.keys(declared(name))
        .filter((type) => !eventTypes.includes(type as EventType))
        .map((type) => `${name}:${type}`),
    );
    expect(unknown).toEqual([]);
  });

  it.each(eventTypes)('applies exactly the declared effects of %s', (type) => {
    const { client, seeds } = seededClient();
    applyServerEvent(client, PROJECT, sampleEvents[type]);

    const expected = Object.fromEntries(keyNames.map((name) => [name, declared(name)[type] ?? null]));
    const observed = Object.fromEntries(keyNames.map((name) => [name, observedEffect(client, name, seeds.get(name))]));
    expect(observed).toEqual(expected);
  });

  it('keeps every queryKeyPrefixes entry a leading slice of its factory key (issue #448)', () => {
    const prefixes = Object.entries(queryKeyPrefixes).map(([name, prefix]) => {
      const value = typeof prefix === 'function' ? (prefix as (...a: unknown[]) => readonly unknown[])(PROJECT) : prefix;
      return { name, value, key: keyOf(name as KeyName) };
    });

    const unmatched = prefixes.filter(({ value, key }) => JSON.stringify(key.slice(0, value.length)) !== JSON.stringify(value));
    expect(unmatched.map(({ name }) => name)).toEqual([]);
    expect(prefixes.map(({ name }) => name).sort()).toEqual([
      'agentCallGroups',
      'auditEvents',
      'board',
      'cardByKey',
      'epic',
    ]);
  });
});
