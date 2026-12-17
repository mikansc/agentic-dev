import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { api } from '../services/api';
import { makeGitHubOwnerList, makeRepoOptions } from '../test/factories';
import { useGitHubOwners, useGitHubRepoOptions } from './useGitHubOwners';

/**
 * A client configured to retry every query: the hooks must override it with
 * `retry: false` so a transient failure reaches the page's manual retry action.
 */
function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: 3, retryDelay: 0 } },
  });
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client }, children);
  return { client, wrapper };
}

describe('useGitHubOwners', () => {
  afterEach(() => vi.restoreAllMocks());

  it('does not retry automatically and refetches only on demand', async () => {
    const list = vi
      .spyOn(api, 'listGitHubOwners')
      .mockRejectedValueOnce(new Error('github_unavailable'))
      .mockResolvedValue(makeGitHubOwnerList());
    const { wrapper } = setup();
    const { result } = renderHook(() => useGitHubOwners(), { wrapper });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(list).toHaveBeenCalledTimes(1);

    await act(async () => {
      await result.current.refetch();
    });

    expect(list).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(result.current.data?.personal.login).toBe('alice'));
  });
});

describe('useGitHubRepoOptions', () => {
  afterEach(() => vi.restoreAllMocks());

  it('does not retry automatically and refetches only on demand', async () => {
    const options = vi
      .spyOn(api, 'getGitHubRepoOptions')
      .mockRejectedValueOnce(new Error('github_unavailable'))
      .mockResolvedValue(makeRepoOptions());
    const { wrapper } = setup();
    const { result } = renderHook(() => useGitHubRepoOptions(), { wrapper });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(options).toHaveBeenCalledTimes(1);

    await act(async () => {
      await result.current.refetch();
    });

    expect(options).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(result.current.data?.gitignore_templates).toContain('Node'));
  });
});
