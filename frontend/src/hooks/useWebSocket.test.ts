import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { makeCard, makeRun } from '../test/factories';
import type { AgentRun, Epic, TaskCard } from '../types/api';
import { logStore, taskLogKey } from './logStore';
import { discoverLogStore, MAX_DISCOVER_LOG_LINES } from './useDiscoverLog';
import { applyRunnerEvent, applyServerEvent, queryKeys, useWebSocket } from './useWebSocket';
import type { MachineClone, ProjectClones } from '../types/api';

function machine(overrides: Partial<MachineClone> = {}): MachineClone {
  return {
    runner_id: 'r1',
    runner_name: 'laptop',
    online: true,
    path: '/code/demo',
    repo_name: 'demo',
    cloned: true,
    clone: null,
    size_bytes: 1024,
    worktrees_size_bytes: 0,
    measured_at: '2026-12-02T12:00:00Z',
    dirty: false,
    branch: 'main',
    off_default_branch: false,
    can_clone: false,
    can_delete: true,
    removed_externally_at: null,
    removal_reason: null,
    ...overrides,
  };
}

describe('applyServerEvent', () => {
  it('moves updated cards on the board and drops archived ones', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard()]);
    client.setQueryData<Epic>(queryKeys.epic('p1', 'e1'), { id: 'e1', cards: [makeCard()] } as unknown as Epic);

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ column: 'review', status: 'running' }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.[0]).toMatchObject({ column: 'review', status: 'running' });

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ column: 'production', is_archived: true }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toEqual([]);
    // The epic keeps its archived cards.
    expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.cards[0]?.is_archived).toBe(true);
  });

  it('keeps a card on the lists of its own board only (feature 026)', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), []);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b2'), [makeCard({ board_id: 'b2', id: 'x' })]);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ board_id: 'b2', id: 'x', column: 'c_1a2b3c4d' }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toEqual([]);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b2'))?.[0]?.column).toBe('c_1a2b3c4d');
  });

  it('moves the card between cached boards and refetches both lists (D11)', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard({ id: 'x', board_id: 'b1' })]);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b2'), []);

    applyServerEvent(client, 'p1', {
      type: 'CARD_UPDATED',
      card: makeCard({ id: 'x', board_id: 'b2', column: 'doing' }),
    });

    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toEqual([]);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b2'))?.map((c) => c.id)).toEqual(['x']);
    expect(client.getQueryState(queryKeys.board('p1', 'b1'))?.isInvalidated).toBe(true);
    expect(client.getQueryState(queryKeys.board('p1', 'b2'))?.isInvalidated).toBe(true);
  });

  it('keeps the same-board update in cache without refetching the board (D10)', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard({ id: 'x', board_id: 'b1' })]);

    applyServerEvent(client, 'p1', {
      type: 'CARD_UPDATED',
      card: makeCard({ id: 'x', board_id: 'b1', title: 'Renamed' }),
    });

    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.[0]?.title).toBe('Renamed');
    expect(client.getQueryState(queryKeys.board('p1', 'b1'))?.isInvalidated).toBe(false);
  });

  it('replaces the cached card with the new type from CARD_UPDATED (D3, D7)', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard({ type: 'task' })]);

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ type: 'bug' }) });

    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.[0]).toMatchObject({ type: 'bug' });
    expect(client.getQueryState(queryKeys.board('p1', 'b1'))?.isInvalidated).toBe(false);
  });

  it('ignores a card of another board without touching the shown list (D11)', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard({ id: 'x', board_id: 'b1' })]);

    applyServerEvent(client, 'p1', {
      type: 'CARD_UPDATED',
      card: makeCard({ id: 'other', board_id: 'b2', title: 'Other board' }),
    });

    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.map((c) => c.id)).toEqual(['x']);
    expect(client.getQueryState(queryKeys.board('p1', 'b1'))?.isInvalidated).toBe(false);
  });

  it('refetches boards, their columns and pipelines on BOARDS_UPDATED', () => {
    const client = new QueryClient();
    for (const key of [queryKeys.boards('p1'), queryKeys.boardColumns('b1'), queryKeys.boardPipeline('b1')]) {
      client.setQueryData(key, {});
    }
    applyServerEvent(client, 'p1', { type: 'BOARDS_UPDATED', project_id: 'p1' });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect([stale(queryKeys.boards('p1')), stale(queryKeys.boardColumns('b1')), stale(queryKeys.boardPipeline('b1'))]).toEqual([
      true,
      true,
      true,
    ]);
  });

  it('refreshes the project, the project list, repositories and the repository access on PROJECT_UPDATED', () => {
    const client = new QueryClient();
    const keys = [
      queryKeys.project('p1'),
      queryKeys.projects,
      queryKeys.projectRepositories('p1'),
      queryKeys.projectAllRepositories('p1'),
      queryKeys.projectAllRepositories('p2'),
      ['repositoryAccess', 'p1'],
      ['repositoryAccess', 'p2'],
    ];
    for (const key of keys) client.setQueryData(key, {});
    applyServerEvent(client, 'p1', { type: 'PROJECT_UPDATED', project_id: 'p1' });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect(keys.map(stale)).toEqual([true, true, true, true, false, true, false]);
  });

  it('refetches the user\'s runners on RUNNER_STATUS', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.myRunners, []);
    applyServerEvent(client, 'p1', { type: 'RUNNER_STATUS', project_id: 'p1', online: true, runners: ['pc'] });
    expect(client.getQueryState(queryKeys.myRunners)?.isInvalidated).toBe(true);
  });

  it('refetches the machines on CLONE_STATE and updates the project row (epic 2866c246, D5, D6)', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.myRunners, []);
    client.setQueryData(queryKeys.projectClones('p1'), [machine({ cloned: false, can_delete: false, size_bytes: null })]);
    applyServerEvent(client, 'p1', {
      type: 'CLONE_STATE',
      project_id: 'p1',
      runner_id: 'r1',
      machine: machine({ size_bytes: 2048, worktrees_size_bytes: 1024 }),
    });
    expect(client.getQueryState(queryKeys.myRunners)?.isInvalidated).toBe(true);
    expect(client.getQueryData<MachineClone[]>(queryKeys.projectClones('p1'))?.[0]?.size_bytes).toBe(2048);
  });

  it('applies CLONE_STATE to the row of its own repository only (R8)', () => {
    const client = new QueryClient();
    const repo = (id: string, row: MachineClone) => ({
      repository_id: id,
      label: id,
      repo_url: `https://github.com/acme/${id}`,
      repo_name: id,
      default_branch: 'main',
      machines: [row],
    });
    client.setQueryData<ProjectClones>(queryKeys.projectClonesGrouped('p1'), {
      machines: [],
      repositories: [
        repo('api', machine({ repository_id: 'api', size_bytes: 1 })),
        repo('web', machine({ repository_id: 'web', size_bytes: 2 })),
      ],
    });
    // The repository comes in the machine row, as the backend's row always carries it.
    applyServerEvent(client, 'p1', {
      type: 'CLONE_STATE',
      project_id: 'p1',
      runner_id: 'r1',
      machine: machine({ repository_id: 'web', size_bytes: 4096 }),
    });
    const grouped = client.getQueryData<ProjectClones>(queryKeys.projectClonesGrouped('p1'));
    expect(grouped?.repositories?.map((r) => r.machines[0]?.size_bytes)).toEqual([1, 4096]);

    // Without any repository, the rows of several repositories are refetched, never all overwritten.
    applyServerEvent(client, 'p1', {
      type: 'CLONE_STATE',
      project_id: 'p1',
      runner_id: 'r1',
      machine: machine({ size_bytes: 8 }),
    });
    const after = client.getQueryData<ProjectClones>(queryKeys.projectClonesGrouped('p1'));
    expect(after?.repositories?.map((r) => r.machines[0]?.size_bytes)).toEqual([1, 4096]);
    expect(client.getQueryState(queryKeys.projectClonesGrouped('p1'))?.isInvalidated).toBe(true);
  });

  it('applies the runner-only socket events to the machines, including CLONE_STATE (D7)', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.myRunners, []);
    applyRunnerEvent(client, { type: 'RUNNER_STATUS', project_id: null, online: true, runners: ['pc'] });
    expect(client.getQueryState(queryKeys.myRunners)?.isInvalidated).toBe(true);

    client.setQueryData(queryKeys.myRunners, []);
    applyRunnerEvent(client, { type: 'CLONE_STATE', project_id: 'p1', runner_id: 'r1', machine: machine() });
    expect(client.getQueryState(queryKeys.myRunners)?.isInvalidated).toBe(true);
  });

  it('respects the epic filter of a board', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'other'), []);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard() });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'other'))).toEqual([]);
  });

  it('keeps standalone cards on the unfiltered board only', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), []);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'e1'), []);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ epic_id: null }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toHaveLength(1);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'e1'))).toEqual([]);
    expect(client.getQueryCache().findAll({ queryKey: ['epic'] })).toEqual([]);
  });

  it('drops a relinked card from the epic it left and refreshes its progress', () => {
    const client = new QueryClient();
    client.setQueryData<Epic>(queryKeys.epic('p1', 'e1'), { id: 'e1', cards: [makeCard()] } as unknown as Epic);
    client.setQueryData(queryKeys.epicProgress('p1', 'e1'), {});
    client.setQueryData(queryKeys.epicReport('p1', 'e1'), {});

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ epic_id: 'e2' }) });
    expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.cards).toEqual([]);
    expect(client.getQueryState(queryKeys.epicProgress('p1', 'e1'))?.isInvalidated).toBe(true);
    expect(client.getQueryState(queryKeys.epicReport('p1', 'e1'))?.isInvalidated).toBe(true);

    client.setQueryData<Epic>(queryKeys.epic('p1', 'e2'), { id: 'e2', cards: [makeCard({ epic_id: 'e2' })] } as unknown as Epic);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ epic_id: null }) });
    expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e2'))?.cards).toEqual([]);
  });

  it('removes deleted cards everywhere', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard(), makeCard({ id: 'other' })]);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'e1'), [makeCard()]);
    client.setQueryData<Epic>(queryKeys.epic('p1', 'e1'), { id: 'e1', cards: [makeCard()] } as unknown as Epic);
    client.setQueryData(queryKeys.cardLogs('card-1'), []);
    client.setQueryData(queryKeys.cardRuns('card-1'), []);

    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', epic_id: 'e1' });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.map((c) => c.id)).toEqual(['other']);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'e1'))).toEqual([]);
    expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.cards).toEqual([]);
    expect(client.getQueryData(queryKeys.cardLogs('card-1'))).toBeUndefined();
    expect(client.getQueryData(queryKeys.cardRuns('card-1'))).toBeUndefined();
  });

  it('refreshes the epic list and progress of a deleted card without the epic cached (issue #431)', () => {
    const client = new QueryClient();
    for (const key of [queryKeys.epics('p1'), queryKeys.epicProgress('p1', 'e1'), queryKeys.epicReport('p1', 'e1')]) {
      client.setQueryData(key, {});
    }
    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', epic_id: 'e1' });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect(
      [queryKeys.epics('p1'), queryKeys.epicProgress('p1', 'e1'), queryKeys.epicReport('p1', 'e1')].map(stale),
    ).toEqual([true, true, true]);
  });

  it('updates the card opened by key on CARD_UPDATED, leaving other cards alone (issue #431)', () => {
    const client = new QueryClient();
    const other = makeCard({ id: 'other', key: 'AG-2' });
    client.setQueryData(queryKeys.cardByKey('p1', 'AG-1'), makeCard({ key: 'AG-1' }));
    client.setQueryData(queryKeys.cardByKey('p1', 'AG-2'), other);

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ key: 'AG-1', column: 'review' }) });
    expect(client.getQueryData<TaskCard>(queryKeys.cardByKey('p1', 'AG-1'))?.column).toBe('review');
    expect(client.getQueryData(queryKeys.cardByKey('p1', 'AG-2'))).toBe(other);
  });

  it('drops the usage of a deleted epic (issue #431)', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.epicUsage('p1', 'e1'), {});
    applyServerEvent(client, 'p1', { type: 'EPIC_DELETED', epic_id: 'e1' });
    expect(client.getQueryState(queryKeys.epicUsage('p1', 'e1'))).toBeUndefined();
  });

  it('refreshes the chain view of a card on its events', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.cardChain('card-1'), { steps: [] });
    client.setQueryData(queryKeys.cardChain('other'), { steps: [] });
    const invalidated = (id: string) => client.getQueryState(queryKeys.cardChain(id))?.isInvalidated;

    applyServerEvent(client, 'p1', { type: 'AGENT_RUN_UPDATED', run: makeRun({ card_id: 'card-1' }) });
    expect(invalidated('card-1')).toBe(true);
    expect(invalidated('other')).toBe(false);

    client.setQueryData(queryKeys.cardChain('other'), { steps: [] });
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ id: 'other' }) });
    expect(invalidated('other')).toBe(true);

    client.setQueryData(queryKeys.cardChain('card-1'), { steps: [] });
    client.setQueryData(queryKeys.cardChain('other'), { steps: [] });
    applyServerEvent(client, 'p1', { type: 'AGENTS_CHANGED', project_id: 'p1' });
    expect([invalidated('card-1'), invalidated('other')]).toEqual([true, true]);

    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', epic_id: null });
    expect(client.getQueryData(queryKeys.cardChain('card-1'))).toBeUndefined();
  });

  it('keeps the context summary of a cached run when the broadcast row carries none (D13)', () => {
    const client = new QueryClient();
    const context = {
      consumed: [],
      fields_report: { received: ['summary'], missing: [], missing_unexpected: [], truncated: false },
      warnings: [],
      total_chars: 9,
      recorded_at: null,
    };
    client.setQueryData(queryKeys.cardRuns('card-1'), [makeRun({ id: 'r1', card_id: 'card-1', context })]);

    applyServerEvent(client, 'p1', {
      type: 'AGENT_RUN_UPDATED',
      run: makeRun({ id: 'r1', card_id: 'card-1', status: 'success', context: null }),
    });

    const [run] = client.getQueryData<AgentRun[]>(queryKeys.cardRuns('card-1'))!;
    expect(run!.status).toBe('success');
    expect(run!.context?.total_chars).toBe(9);
    expect(client.getQueryState(queryKeys.cardRuns('card-1'))?.isInvalidated).toBe(false);
  });

  it('refetches the runs when the cached run still has no context (D13)', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.cardRuns('card-1'), [makeRun({ id: 'r1', card_id: 'card-1' })]);
    applyServerEvent(client, 'p1', { type: 'AGENT_RUN_UPDATED', run: makeRun({ id: 'r1', card_id: 'card-1' }) });
    expect(client.getQueryState(queryKeys.cardRuns('card-1'))?.isInvalidated).toBe(true);
  });

  it('streams live logs', () => {
    const client = new QueryClient();

    applyServerEvent(client, 'p1', { type: 'LOG_STREAM', task_id: 'card-9', job_id: null, stream: 'stdout', chunk: 'hi\n' });
    expect(logStore.get(taskLogKey('card-9'))).toEqual([{ stream: 'stdout', chunk: 'hi\n' }]);
  });

  it('refreshes the finalized cards when a card is archived or deleted', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.archivedCards('p1'), { pages: [], pageParams: [] });
    const stale = () => client.getQueryState(queryKeys.archivedCards('p1'))?.isInvalidated;

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ title: 'Ainda ativo' }) });
    expect(stale()).toBe(false);

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ is_archived: true, archived_at: '2026-12-01T10:00:00Z' }) });
    expect(stale()).toBe(true);

    client.setQueryData(queryKeys.archivedCards('p1'), { pages: [], pageParams: [] });
    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', epic_id: 'e1' });
    expect(stale()).toBe(true);
  });

  it('invalidates the filtered variants of the finalized cards through the base key and their filter options', () => {
    const client = new QueryClient();
    const filtered = queryKeys.archivedCards('p1', { q: 'login' });
    client.setQueryData(filtered, { pages: [], pageParams: [] });
    client.setQueryData(queryKeys.archivedCardFilters('p1'), { epics: [], requesters: [], has_unrequested: false });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;

    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', epic_id: null });
    expect(stale(filtered)).toBe(true);
    expect(stale(queryKeys.archivedCardFilters('p1'))).toBe(true);
  });

  it('refreshes the epic, the lists and the boards on EPIC_UPDATED and EPIC_DELETED', () => {
    const client = new QueryClient();
    for (const key of [queryKeys.epic('p1', 'e1'), queryKeys.epics('p1'), queryKeys.archivedEpics('p1'), queryKeys.board('p1', 'b1')]) {
      client.setQueryData(key, {});
    }
    applyServerEvent(client, 'p1', {
      type: 'EPIC_UPDATED',
      epic_id: 'e1',
      status: 'executing',
      archived: true,
      product_in_review: false,
    });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect(
      [queryKeys.epic('p1', 'e1'), queryKeys.epics('p1'), queryKeys.archivedEpics('p1'), queryKeys.board('p1', 'b1')].map(stale),
    ).toEqual([true, true, true, true]);

    applyServerEvent(client, 'p1', { type: 'EPIC_DELETED', epic_id: 'e1' });
    expect(client.getQueryData(queryKeys.epic('p1', 'e1'))).toBeUndefined();
  });

  it('invalidates the finalized lists and their options on EPIC_UPDATED and EPIC_DELETED', () => {
    const client = new QueryClient();
    const filtered = queryKeys.archivedCards('p1', { epic_id: 'e1' });
    const filters = queryKeys.archivedCardFilters('p1');
    client.setQueryData(filtered, { pages: [], pageParams: [] });
    client.setQueryData(filters, { epics: [], requesters: [], has_unrequested: false });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;

    applyServerEvent(client, 'p1', {
      type: 'EPIC_UPDATED',
      epic_id: 'e1',
      status: 'executing',
      archived: true,
      product_in_review: false,
    });
    expect(stale(filters)).toBe(true);

    client.setQueryData(filtered, { pages: [], pageParams: [] });
    client.setQueryData(filters, { epics: [], requesters: [], has_unrequested: false });
    applyServerEvent(client, 'p1', { type: 'EPIC_DELETED', epic_id: 'e1' });
    expect(stale(filtered)).toBe(true);
    expect(stale(filters)).toBe(true);
  });

  it('refreshes the idea list and the idea on DISCOVER_UPDATED', () => {
    const client = new QueryClient();
    for (const key of [queryKeys.ideas('p1'), queryKeys.idea('i1'), queryKeys.idea('i2')]) client.setQueryData(key, {});
    applyServerEvent(client, 'p1', { type: 'DISCOVER_UPDATED', idea_id: 'i1' });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect([stale(queryKeys.ideas('p1')), stale(queryKeys.idea('i1')), stale(queryKeys.idea('i2'))]).toEqual([true, true, false]);
  });

  it('refreshes the files of the idea that changed on DISCOVER_UPDATED, and only those', () => {
    const client = new QueryClient();
    const mine = queryKeys.ideaFile('i1', 'f1');
    const other = queryKeys.ideaFile('i2', 'f1');
    for (const key of [mine, other]) client.setQueryData(key, {});
    applyServerEvent(client, 'p1', { type: 'DISCOVER_UPDATED', idea_id: 'i1' });
    expect([client.getQueryState(mine)?.isInvalidated, client.getQueryState(other)?.isInvalidated]).toEqual([true, false]);
  });

  it('publishes DISCOVER_LOG lines per idea, keeping the last ones', () => {
    const client = new QueryClient();
    applyServerEvent(client, 'p1', { type: 'DISCOVER_LOG', idea_id: 'log-idea', turn_id: 't1', chunk: 'lendo README\n' });
    expect(discoverLogStore.get('log-idea')).toEqual([{ turn_id: 't1', chunk: 'lendo README\n' }]);
    for (let i = 0; i < MAX_DISCOVER_LOG_LINES + 5; i += 1) {
      applyServerEvent(client, 'p1', { type: 'DISCOVER_LOG', idea_id: 'log-idea', turn_id: 't1', chunk: `${i}` });
    }
    const lines = discoverLogStore.get('log-idea');
    expect(lines).toHaveLength(MAX_DISCOVER_LOG_LINES);
    expect(lines.at(-1)?.chunk).toBe(`${MAX_DISCOVER_LOG_LINES + 4}`);
    expect(discoverLogStore.get('other-idea')).toEqual([]);
  });

  it('invalidates agentTags, agents and agent on AGENT_TAGS_CHANGED without touching pipelines or cardChain', () => {
    const client = new QueryClient();
    const affected = [queryKeys.agentTags, queryKeys.agents('p1'), queryKeys.agent('p1', 'a1')];
    const untouched = [queryKeys.pipeline('p1'), queryKeys.boardPipeline('b1'), queryKeys.cardChain('card-1')];
    for (const key of [...affected, ...untouched]) client.setQueryData(key, {});

    applyServerEvent(client, 'p1', { type: 'AGENT_TAGS_CHANGED', project_id: 'p1' });

    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect(affected.map(stale)).toEqual([true, true, true]);
    expect(untouched.map(stale)).toEqual([false, false, false]);
  });

  it('invalidates agentTags when AGENTS_CHANGED arrives', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.agentTags, []);

    applyServerEvent(client, 'p1', { type: 'AGENTS_CHANGED', project_id: 'p1' });

    expect(client.getQueryState(queryKeys.agentTags)?.isInvalidated).toBe(true);
  });
});

describe('useWebSocket reconnection', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('invalidates agentTags and agents when the socket opens', () => {
    const sockets: { onopen: (() => void) | null; onclose: (() => void) | null; close: () => void; send: () => void }[] = [];
    class FakeWebSocket {
      static OPEN = 1;
      readyState = FakeWebSocket.OPEN;
      onopen: (() => void) | null = null;
      onmessage: ((msg: MessageEvent<string>) => void) | null = null;
      onclose: (() => void) | null = null;
      send = vi.fn();
      close = vi.fn();
      constructor() {
        sockets.push(this);
      }
    }
    vi.stubGlobal('WebSocket', FakeWebSocket);

    const client = new QueryClient();
    client.setQueryData(queryKeys.agentTags, []);
    client.setQueryData(queryKeys.agents('p1'), []);
    client.setQueryData(queryKeys.pipeline('p1'), {});

    function Probe() {
      useWebSocket('p1');
      return null;
    }
    const wrapper = ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client }, children);

    const { unmount } = render(createElement(Probe), { wrapper });
    expect(sockets).toHaveLength(1);
    act(() => {
      sockets[0]?.onopen?.();
    });

    expect(client.getQueryState(queryKeys.agentTags)?.isInvalidated).toBe(true);
    expect(client.getQueryState(queryKeys.agents('p1'))?.isInvalidated).toBe(true);
    expect(client.getQueryState(queryKeys.pipeline('p1'))?.isInvalidated).toBe(false);

    unmount();
  });
});
