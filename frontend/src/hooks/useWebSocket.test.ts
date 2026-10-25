import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';
import { makeCard } from '../test/utils';
import type { Project, ServerEvent, TaskCard } from '../types/api';
import { logStore, taskLogKey } from './logStore';
import { applyServerEvent, queryKeys } from './useWebSocket';

describe('applyServerEvent', () => {
  it('moves updated cards on the board and drops archived ones', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1'), [makeCard()]);
    client.setQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'), [makeCard()]);

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ column: 'review', status: 'running' }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1'))?.[0]).toMatchObject({ column: 'review', status: 'running' });

    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard({ column: 'production', is_archived: true }) });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1'))).toEqual([]);
    // History keeps archived cards.
    expect(client.getQueryData<TaskCard[]>(queryKeys.deliveryCards('d1'))?.[0]?.is_archived).toBe(true);
  });

  it('respects the delivery filter of a board', () => {
    const client = new QueryClient();
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'other'), []);
    applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: makeCard() });
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'other'))).toEqual([]);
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
    for (const key of [queryKeys.phases('p1'), queryKeys.pipeline('p1'), queryKeys.agents('p1'), queryKeys.board('p1')]) {
      client.setQueryData(key, {});
    }
    applyServerEvent(client, 'p1', { type: 'PHASES_UPDATED', project_id: 'p1', version: 2 });
    const stale = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated;
    expect([stale(queryKeys.phases('p1')), stale(queryKeys.pipeline('p1')), stale(queryKeys.agents('p1'))]).toEqual([
      true,
      true,
      true,
    ]);
    expect(stale(queryKeys.board('p1'))).toBe(false);
  });

  it('refreshes the phase lock when a delivery is archived or deleted', () => {
    for (const type of ['DELIVERY_UPDATED', 'DELIVERY_DELETED'] as const) {
      const client = new QueryClient();
      client.setQueryData(queryKeys.phases('p1'), {});
      applyServerEvent(client, 'p1', { type, delivery_id: 'd1' } as ServerEvent);
      expect(client.getQueryState(queryKeys.phases('p1'))?.isInvalidated).toBe(true);
    }
  });
});
