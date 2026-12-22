import type { InternalAxiosRequestConfig } from 'axios';
import { http } from '../services/api';

// An api call left unmocked would hit the network from jsdom and make the test depend on how that I/O settles.
// The guard rejects it before the real adapter runs. Rejecting alone is not enough: react-query and the pages
// degrade quietly on a failed request, so each blocked request is also recorded for setup.ts to fail the test.
// Tests that exercise the HTTP client keep overriding `http.defaults.adapter` explicitly (see api.test.ts).
const blockedRequests: string[] = [];

export function networkGuardMessage(requests: string[]): string {
  return `Requisição HTTP real em teste: ${[...new Set(requests)].join(', ')}. Mocke o método de api com vi.spyOn(api, ...).`;
}

async function networkGuard(config: InternalAxiosRequestConfig): Promise<never> {
  const request = `${(config.method ?? 'get').toUpperCase()} ${http.getUri(config)}`;
  blockedRequests.push(request);
  throw new Error(networkGuardMessage([request]));
}

export function installNetworkGuard(): void {
  http.defaults.adapter = networkGuard;
}

/** Returns the requests blocked since the last call and forgets them. */
export function takeBlockedRequests(): string[] {
  return blockedRequests.splice(0);
}
