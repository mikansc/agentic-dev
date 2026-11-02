import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { useSlotQueue } from './useSlotQueue';
import { applyServerEvent, queryKeys } from './useWebSocket';

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children);
  const hook = renderHook(() => useSlotQueue('p1'), { wrapper });
  return { client, ...hook };
}

describe('useSlotQueue', () => {
  afterEach(() => vi.restoreAllMocks());

  it('loads the project queue and gives the position of cards and phases', async () => {
    const get = vi.spyOn(api, 'getSlotQueue').mockResolvedValue({
      items: [
        { kind: 'card', card_id: 'c1', board_id: 'b1', position: 1 },
        { kind: 'stage', delivery_id: 'd1', phase: 'discovery', position: 2 },
        { kind: 'card', card_id: 'c2', board_id: 'b2', position: 3 },
      ],
    });
    const { result } = setup();

    await waitFor(() => expect(result.current.positionOfCard('c1')).toBe(1));
    expect(get).toHaveBeenCalledWith('p1');
    expect(result.current.positionOfCard('c2')).toBe(3);
    expect(result.current.positionOfStage('d1', 'discovery')).toBe(2);
    expect(result.current.positionOfStage('d1', 'task_breakdown')).toBeNull();
    expect(result.current.positionOfCard('unknown')).toBeNull();
  });

  it('follows SLOT_QUEUE events', async () => {
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({
      items: [{ kind: 'card', card_id: 'c1', board_id: 'b1', position: 1 }],
    });
    const { client, result } = setup();
    await waitFor(() => expect(result.current.positionOfCard('c1')).toBe(1));

    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'SLOT_QUEUE',
        project_id: 'p1',
        items: [
          { kind: 'stage', delivery_id: 'd1', phase: 'discovery', position: 1 },
          { kind: 'card', card_id: 'c2', board_id: 'b1', position: 2 },
        ],
      }),
    );

    await waitFor(() => expect(result.current.positionOfCard('c1')).toBeNull());
    expect(result.current.positionOfCard('c2')).toBe(2);
    expect(result.current.positionOfStage('d1', 'discovery')).toBe(1);
    expect(client.getQueryData(queryKeys.slotQueue('p1'))).toEqual({
      items: expect.arrayContaining([expect.objectContaining({ card_id: 'c2' })]),
    });
  });

  it('knows no position while the queue is unavailable', async () => {
    vi.spyOn(api, 'getSlotQueue').mockRejectedValue(new Error('offline'));
    const { result } = setup();
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.positionOfCard('c1')).toBeNull();
  });
});
