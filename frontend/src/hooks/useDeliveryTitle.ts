import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** Title of an active delivery of the project, from the cached delivery list; null when unknown. */
export function useDeliveryTitle(projectId: string, deliveryId: string | null): string | null {
  const deliveries = useQuery({
    queryKey: queryKeys.deliveries(projectId),
    queryFn: () => api.listDeliveries(projectId),
    enabled: deliveryId !== null,
  });
  if (deliveryId === null) return null;
  return deliveries.data?.find((d) => d.id === deliveryId)?.title ?? null;
}
