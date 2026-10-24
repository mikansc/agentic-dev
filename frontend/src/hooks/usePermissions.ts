import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import type { Me, Permission } from '../types/api';
import { queryKeys } from './useWebSocket';

/** Permissions of the current user. While loading or on error nothing is allowed. */
export function usePermissions(): { me: Me | undefined; can: (permission: Permission) => boolean } {
  // Permissions only change when the deployment restarts.
  const me = useQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: Infinity });
  return { me: me.data, can: (permission) => me.data?.permissions.includes(permission) ?? false };
}
