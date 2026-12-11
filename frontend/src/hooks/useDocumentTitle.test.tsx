import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { api } from '../services/api';
import { makeAppSettings } from '../test/factories';
import { useDocumentTitle } from './useDocumentTitle';
import { queryKeys } from './useWebSocket';

function wrapper(client: QueryClient) {
  return ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe('useDocumentTitle', () => {
  beforeEach(() => {
    document.title = '';
    vi.spyOn(api, 'getSettings').mockReturnValue(new Promise(() => {}));
  });
  afterEach(() => vi.restoreAllMocks());

  it('ends with the instance name', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.appSettings, makeAppSettings({ instance_name: 'Minha Instância' }));
    renderHook(() => useDocumentTitle('A', 'B'), { wrapper: wrapper(client) });
    expect(document.title).toBe('A · B · Minha Instância');
  });

  it('leaves the name out while it loads', () => {
    renderHook(() => useDocumentTitle('A', 'B'), { wrapper: wrapper(new QueryClient()) });
    expect(document.title).toBe('A · B');
  });

  it('skips empty parts', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.appSettings, makeAppSettings({ instance_name: 'X' }));
    renderHook(() => useDocumentTitle('A', undefined, ''), { wrapper: wrapper(client) });
    expect(document.title).toBe('A · X');
  });
});
