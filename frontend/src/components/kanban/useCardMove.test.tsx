import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { apiError } from '../../test/errors';
import { makeCard } from '../../test/factories';
import type { TaskCard } from '../../types/api';
import { useCardMove, type CardMoveOptions } from './useCardMove';

const jobRunning = () => apiError(409, 'job_running', 'An agent job is running for this card');
const accessDenied = () => apiError(403, 'repo_access_denied', 'repo_access_denied');
const ACCESS_DENIED_MESSAGE =
  'Você não tem acesso no GitHub a um ou mais repositórios do projeto. Peça acesso a esses repositórios para disparar agentes neste projeto.';

const card = makeCard({ id: 'card-1', title: 'Setup auth', column: 'todo' });
const other = makeCard({ id: 'card-2', title: 'Other', column: 'todo', position: 1 });

/** A client with the same project cached under two board keys: the whole board and one epic's slice. */
function setup(options: CardMoveOptions = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const allKey = queryKeys.board('p1', 'b1');
  const epicKey = queryKeys.board('p1', 'b1', 'e1');
  client.setQueryData<TaskCard[]>(allKey, [card, other]);
  client.setQueryData<TaskCard[]>(epicKey, [card]);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const hook = renderHook(() => useCardMove(options), { wrapper });
  const columnOf = (key: readonly unknown[], id = 'card-1') =>
    client.getQueryData<TaskCard[]>(key)?.find((c) => c.id === id)?.column;
  return { client, allKey, epicKey, columnOf, ...hook };
}

/** A move that stays in flight until the test settles it. */
function deferredMove() {
  let resolve!: (value: TaskCard) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<TaskCard>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  const spy = vi.spyOn(api, 'moveCard').mockReturnValue(promise);
  return { spy, resolve, reject };
}

describe('useCardMove', () => {
  it('moves the card in every cached board of the project while the request is in flight, without a board id', async () => {
    const { spy, resolve } = deferredMove();
    const { result, allKey, epicKey, columnOf } = setup();

    act(() => result.current.move(card, 'doing'));

    await waitFor(() => expect(result.current.isPending).toBe(true));
    expect(columnOf(allKey)).toBe('doing');
    expect(columnOf(epicKey)).toBe('doing');
    expect(columnOf(allKey, 'card-2')).toBe('todo');
    expect(spy).toHaveBeenCalledExactlyOnceWith('card-1', 'doing', { force: false });

    await act(async () => resolve({ ...card, column: 'doing' }));
    await waitFor(() => expect(result.current.isPending).toBe(false));
  });

  it('does not call the API when the card is already in the target column', async () => {
    const spy = vi.spyOn(api, 'moveCard').mockResolvedValue(card);
    const { result, columnOf, allKey } = setup();

    // The mutation function runs a microtask after `mutate`, so let it settle before asserting the absence.
    await act(async () => result.current.move(card, 'todo'));

    expect(spy).not.toHaveBeenCalled();
    expect(result.current.isPending).toBe(false);
    expect(columnOf(allKey)).toBe('todo');
  });

  it('rolls every cached board back and reports the translated message when the move fails', async () => {
    const { reject } = deferredMove();
    const onError = vi.fn();
    const { result, allKey, epicKey, columnOf } = setup({ onError });

    act(() => result.current.move(card, 'doing'));
    await waitFor(() => expect(columnOf(allKey)).toBe('doing'));
    await act(async () => reject(accessDenied()));

    await waitFor(() => expect(onError).toHaveBeenCalledTimes(1));
    expect(columnOf(allKey)).toBe('todo');
    expect(columnOf(epicKey)).toBe('todo');
    expect(onError).toHaveBeenCalledWith(ACCESS_DENIED_MESSAGE, expect.anything());
    expect(result.current.pendingInterrupt).toBeNull();
  });

  it('asks to interrupt on a running card, and forces the move only after the confirmation', async () => {
    const moved = { ...card, column: 'doing' } as TaskCard;
    const spy = vi.spyOn(api, 'moveCard').mockRejectedValueOnce(jobRunning()).mockResolvedValue(moved);
    const onError = vi.fn();
    const onMoved = vi.fn();
    const { result, allKey, columnOf } = setup({ onError, onMoved });

    act(() => result.current.move(card, 'doing'));

    await waitFor(() => expect(result.current.pendingInterrupt).toEqual({ card, column: 'doing' }));
    expect(columnOf(allKey)).toBe('todo');
    expect(onError).not.toHaveBeenCalled();
    expect(spy).toHaveBeenCalledTimes(1);

    act(() => result.current.confirmInterrupt());

    await waitFor(() => expect(onMoved).toHaveBeenCalledExactlyOnceWith(moved));
    expect(spy).toHaveBeenLastCalledWith('card-1', 'doing', { force: true });
    expect(result.current.pendingInterrupt).toBeNull();
    expect(columnOf(allKey)).toBe('doing');
  });

  it('keeps the card where it was and sends nothing more when the interruption is cancelled', async () => {
    const spy = vi.spyOn(api, 'moveCard').mockRejectedValueOnce(jobRunning());
    const { result, allKey, columnOf } = setup();

    act(() => result.current.move(card, 'doing'));
    await waitFor(() => expect(result.current.pendingInterrupt).not.toBeNull());
    act(() => result.current.cancelInterrupt());

    expect(result.current.pendingInterrupt).toBeNull();
    expect(spy).toHaveBeenCalledTimes(1);
    expect(columnOf(allKey)).toBe('todo');
  });

  it('rolls back and reports the error when the forced move is refused again', async () => {
    vi.spyOn(api, 'moveCard').mockRejectedValueOnce(jobRunning()).mockRejectedValueOnce(accessDenied());
    const onError = vi.fn();
    const { result, allKey, columnOf } = setup({ onError });

    act(() => result.current.move(card, 'doing'));
    await waitFor(() => expect(result.current.pendingInterrupt).not.toBeNull());
    act(() => result.current.confirmInterrupt());

    await waitFor(() => expect(onError).toHaveBeenCalledWith(ACCESS_DENIED_MESSAGE, expect.anything()));
    expect(columnOf(allKey)).toBe('todo');
    expect(result.current.pendingInterrupt).toBeNull();
  });

  it('removes from every board a card the server returns archived', async () => {
    vi.spyOn(api, 'moveCard').mockResolvedValue({ ...card, column: 'production', is_archived: true });
    const onMoved = vi.fn();
    const { result, client, allKey, epicKey } = setup({ onMoved });

    act(() => result.current.move(card, 'production'));

    await waitFor(() => expect(onMoved).toHaveBeenCalledTimes(1));
    expect(client.getQueryData<TaskCard[]>(allKey)?.map((c) => c.id)).toEqual(['card-2']);
    expect(client.getQueryData<TaskCard[]>(epicKey)).toEqual([]);
  });

  it('still calls onMoved when the caller unmounts before the move finishes', async () => {
    const { resolve } = deferredMove();
    const onMoved = vi.fn();
    const { result, unmount } = setup({ onMoved });

    act(() => result.current.move(card, 'doing'));
    unmount();
    await act(async () => resolve({ ...card, column: 'doing' }));

    await waitFor(() => expect(onMoved).toHaveBeenCalledTimes(1));
  });

  it('still calls onError when the caller unmounts before the move fails', async () => {
    const { reject } = deferredMove();
    const onError = vi.fn();
    const { result, unmount } = setup({ onError });

    act(() => result.current.move(card, 'doing'));
    unmount();
    await act(async () => reject(accessDenied()));

    await waitFor(() => expect(onError).toHaveBeenCalledWith(ACCESS_DENIED_MESSAGE, expect.anything()));
  });
});
