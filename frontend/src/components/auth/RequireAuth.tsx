import { useQuery } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, loginRedirect } from '../../services/api';

/** Renders the app only for a signed-in user; without a session, goes to /login and comes back after. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation();
  const me = useQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: Infinity, retry: false });
  if (me.isPending) return null;
  if (me.error instanceof AxiosError && me.error.response?.status === 401) {
    return <Navigate replace to={loginRedirect(location)} />;
  }
  // Other failures (backend down) render the app, which shows its own errors.
  return <>{children}</>;
}
