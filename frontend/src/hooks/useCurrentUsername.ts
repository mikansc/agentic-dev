import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

export const ANONYMOUS = 'anonymous';

/** Login of the current user, used to keep per-user preferences apart. `ready` once /me settled. */
export function useCurrentUsername(): { username: string; ready: boolean } {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: Infinity });
  return { username: me.data?.username ?? ANONYMOUS, ready: !me.isPending };
}

/** Id of the signed-in user, from the cached /me; undefined until it settles. */
export function useCurrentUserId(): string | undefined {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: Infinity });
  return me.data?.id;
}
