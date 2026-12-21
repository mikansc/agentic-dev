import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, http } from '../services/api';
import { takeBlockedRequests } from './networkGuard';

// An api call left unmocked must fail the test with a clear message instead of reaching the network from jsdom.
describe('network guard', () => {
  afterEach(() => vi.restoreAllMocks());

  it('rejects an unmocked api call before it reaches the real HTTP adapter', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch');

    await expect(api.getMe()).rejects.toThrow(/Requisição HTTP real em teste: GET .*\/me/);
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(typeof http.defaults.adapter).toBe('function');
    // Taken here so the setup does not fail this test for the request it was meant to block.
    expect(takeBlockedRequests()).toEqual([expect.stringMatching(/^GET .*\/api\/v1\/me$/)]);
  });

  it('records a request swallowed by the caller, so the setup still fails the test', async () => {
    await api.listProjects().catch(() => undefined);

    expect(takeBlockedRequests()).toEqual([expect.stringMatching(/^GET .*\/projects$/)]);
  });
});
