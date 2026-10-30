import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';
import { makeCard, makeRun } from '../test/utils';
import type { Delivery, Project, ServerEvent, TaskCard } from '../types/api';
import { logStore, taskLogKey } from './logStore';
import { discoverLogStore, MAX_DISCOVER_LOG_LINES } from './useDiscoverLog';
import { applyServerEvent, queryKeys } from './useWebSocket';

describe('applyServerEvent', () => {
  it('moves updated cards on the board and drops archived ones', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard()]);
    client.setQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'), [makeCard()]);

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ column: 'review', status: 'running' }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.[0]).toMatchObject({ column: 'review', status: 'running' });

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ column: 'production', is_archived: true }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toEqual([]);
    // History keeps archived cards.
    expect(client.getQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'))?.[0]?.is_archived).toBe(true);
  });

  it('keeps a card on the lists of its own board only (feature 026)', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), []);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b2'), [makeCard({ board_id: 'b2', id: 'x' })]);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ board_id: 'b2', id: 'x', column: 'c_1a2b3c4d' }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toEqual([]);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b2'))?.[0]?.column).toBe('c_1a2b3c4d');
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

  it('respects the delivery filter of a board', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'other'), []);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard() });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'other'))).toEqual([]);
  });

  it('keeps standalone cards on the unfiltered board only', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), []);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'd1'), []);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ delivery_id: null }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))).toHaveLength(1);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'd1'))).toEqual([]);
    expect(client.getQueryCache().findAll({ queryKey: ['deliveryCards'] })).toEqual([]);
    expect(client.getQueryCache().findAll({ queryKey: ['delivery'] })).toEqual([]);
  });

  it('drops a relinked card from the delivery it left', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'), [makeCard()]);
    client.setQueryData<Delivery>(queryKeys.delivery('p1', 'd1'), { id: 'd1', cards: [makeCard()] } as unknown as Delivery);
    client.setQueryData(queryKeys.deliveryReport('p1', 'd1'), {});

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ delivery_id: 'd2' }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'))).toEqual([]);
    expect(client.getQueryData<Delivery>(queryKeys.delivery('p1', 'd1'))?.cards).toEqual([]);
    expect(client.getQueryState(queryKeys.deliveryReport('p1', 'd1'))?.isInvalidated).toBe(true);

    client.setQueryData<TaskCard[]>(queryKeys.deliveryCards('d2'), [makeCard({ delivery_id: 'd2' })]);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ delivery_id: null }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.deliveryCards('d2'))).toEqual([]);
  });

  it('removes deleted cards everywhere', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [makeCard(), makeCard({ id: 'other' })]);
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'd1'), [makeCard()]);
    client.setQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'), [makeCard()]);
    client.setQueryData<Delivery>(queryKeys.delivery('p1', 'd1'), { id: 'd1', cards: [makeCard()] } as unknown as Delivery);
    client.setQueryData(queryKeys.cardLogs('card-1'), []);
    client.setQueryData(queryKeys.cardRuns('card-1'), []);

    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', delivery_id: 'd1' });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.map((c) => c.id)).toEqual(['other']);
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1', 'd1'))).toEqual([]);
    expect(client.getQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'))).toEqual([]);
    expect(client.getQueryData<Delivery>(queryKeys.delivery('p1', 'd1'))?.cards).toEqual([]);
    expect(client.getQueryData(queryKeys.cardLogs('card-1'))).toBeUndefined();
    expect(client.getQueryData(queryKeys.cardRuns('card-1'))).toBeUndefined();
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

    applyServerEvent(client, 'p1', { type: 'CARD_DELETED', card_id: 'card-1', delivery_id: null });
    expect(client.getQueryData(queryKeys.cardChain('card-1'))).toBeUndefined();
  });

  it('tracks runner status and live logs', () => {
    const client = new QueryClient();
    client.setQueryData<Project>(queryKeys.project('p1'), { id: 'p1', runner_online: false, runners: [] } as unknown as Project);
    applyServerEvent(client, 'p1', { type: 'RUNNER_STATUS', project_id: 'p1', online: true, runners: ['mac'] });
    expect(client.getQueryData<Project>(queryKeys.project('p1'))).toMatchObject({ runner_online: true, runners: ['mac'] });

    applyServerEvent(client, 'p1', { type: 'LOG_STREAM', task_id: 'card-9', job_id: null, stream: 'stdout', chunk: 'hi\n' });
    expect(logStore.get(taskLogKey('card-9'))).toEqual([{ stream: 'stdout', chunk: 'hi\n' }]);
  });

  it('refetches phases, pipelines and agents when the phases are saved', () => {
    const client = new QueryClient();
    for (const key of [queryKeys.phases('p1'), queryKeys.pipeline('p1'), queryKeys.agents('p1'), queryKeys.board('p1', 'b1')]) {
      client.setQueryData(key, {});
    }
    applyServerEvent(client, 'p1', { type: 'PHASES_UPDATED', project_id: 'p1', version: 2 });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect([stale(queryKeys.phases('p1')), stale(queryKeys.pipeline('p1')), stale(queryKeys.agents('p1'))]).toEqual([
      true,
      true,
      true,
    ]);
    expect(stale(queryKeys.board('p1', 'b1'))).toBe(false);
  });

  it('refreshes the phase lock when a delivery is archived or deleted', () => {
    for (const type of ['DELIVERY_UPDATED', 'DELIVERY_DELETED'] as const) {
      const client = new QueryClient();
      client.setQueryData(queryKeys.phases('p1'), {});
      applyServerEvent(client, 'p1', { type, delivery_id: 'd1' } as ServerEvent);
      expect(client.getQueryState(queryKeys.phases('p1'))?.isInvalidated).toBe(true);
    }
  });

  it('refreshes the idea list and the idea on DISCOVER_UPDATED', () => {
    const client = new QueryClient();
    for (const key of [queryKeys.ideas('p1'), queryKeys.idea('i1'), queryKeys.idea('i2')]) client.setQueryData(key, {});
    applyServerEvent(client, 'p1', { type: 'DISCOVER_UPDATED', idea_id: 'i1' });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect([stale(queryKeys.ideas('p1')), stale(queryKeys.idea('i1')), stale(queryKeys.idea('i2'))]).toEqual([true, true, false]);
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
});
