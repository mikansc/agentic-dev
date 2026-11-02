import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { api } from '../services/api';
import type { DeliveryPhase } from '../types/api';
import { queryKeys } from './useWebSocket';

export interface SlotQueuePositions {
  /** Project-wide position (from 1) of a card waiting for a runner slot; null when it is not in the queue. */
  positionOfCard: (cardId: string) => number | null;
  /** Project-wide position (from 1) of a delivery phase waiting for a runner slot; null when it is not in the queue. */
  positionOfStage: (deliveryId: string, phase: DeliveryPhase) => number | null;
  isError: boolean;
}

const stageKey = (deliveryId: string, phase: DeliveryPhase) => `${deliveryId}:${phase}`;

/**
 * Items waiting for a free runner slot (feature 028, research R24): loaded from GET /slot-queue and kept
 * up to date by the SLOT_QUEUE event, which `useWebSocket` writes into the same query.
 */
export function useSlotQueue(projectId: string): SlotQueuePositions {
  const query = useQuery({
    queryKey: queryKeys.slotQueue(projectId),
    queryFn: () => api.getSlotQueue(projectId),
    enabled: !!projectId,
  });
  const items = query.data?.items;

  return useMemo(() => {
    const cards = new Map<string, number>();
    const stages = new Map<string, number>();
    for (const item of items ?? []) {
      if (item.kind === 'card') cards.set(item.card_id, item.position);
      else stages.set(stageKey(item.delivery_id, item.phase), item.position);
    }
    return {
      positionOfCard: (cardId) => cards.get(cardId) ?? null,
      positionOfStage: (deliveryId, phase) => stages.get(stageKey(deliveryId, phase)) ?? null,
      isError: query.isError,
    };
  }, [items, query.isError]);
}
