import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import type { User, UserCreate, UserUpdate } from '../types/api';
import { queryKeyPrefixes, queryKeys } from './useWebSocket';

/** Every user of the instance (admins only), newest first. */
export function useUsers() {
  return useQuery({ queryKey: queryKeys.users, queryFn: api.listUsers });
}

export function useAuditEvents(offset: number) {
  return useQuery({ queryKey: queryKeys.auditEvents(offset), queryFn: () => api.listAuditEvents(offset) });
}

/** Mutations of the users page; each one refreshes the list and the audit trail it wrote to. */
export function useUserMutations() {
  const client = useQueryClient();
  const onSuccess = () => {
    void client.invalidateQueries({ queryKey: queryKeys.users });
    void client.invalidateQueries({ queryKey: queryKeyPrefixes.auditEvents });
  };
  return {
    create: useMutation({ mutationFn: (body: UserCreate) => api.createUser(body), onSuccess }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: UserUpdate }) => api.updateUser(id, body),
      onSuccess,
    }),
    deactivate: useMutation({ mutationFn: (user: User) => api.deactivateUser(user.id), onSuccess }),
    reactivate: useMutation({ mutationFn: (user: User) => api.reactivateUser(user.id), onSuccess }),
  };
}
