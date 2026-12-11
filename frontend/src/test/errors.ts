import { AxiosError, AxiosHeaders } from 'axios';

/** The error axios raises for a 401 (no session). */
export function unauthorized() {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('401', 'ERR_BAD_REQUEST', config, null, {
    status: 401,
    statusText: 'Unauthorized',
    headers: {},
    config,
    data: { detail: 'Authentication required', code: 'unauthenticated' },
  });
}
