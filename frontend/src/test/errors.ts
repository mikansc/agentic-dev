import { AxiosError, AxiosHeaders } from 'axios';

/** The error axios raises for a 401 (no session). */
export function unauthorized() {
  return apiError(401, 'unauthenticated', 'Authentication required');
}

/** An axios error with the given status and API error code, as the backend serves them. */
export function apiError(status: number, code: string, detail: string = code) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data: { detail, code },
  });
}
