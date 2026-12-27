import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeIdea } from '../../test/factories';
import type { Idea } from '../../types/api';
import { useIdeaTitleEdit } from './useIdeaTitleEdit';

beforeEach(() => {
  vi.restoreAllMocks();
});

function failure(status: number, body: Record<string, unknown>) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: 'Error',
    headers: {},
    config,
    data: body,
  });
}

function setup(initial: Idea) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const apply = vi.fn();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const view = renderHook(({ idea }) => useIdeaTitleEdit(idea.id, idea, apply), {
    wrapper,
    initialProps: { idea: initial },
  });
  return { ...view, apply };
}

const open = (title = 'Título antigo', status: Idea['status'] = 'refining') =>
  makeIdea({ title, status, ...(status === 'awaiting' ? { messages: [], started_at: null } : {}) });

describe('useIdeaTitleEdit', () => {
  it('saves the normalized draft with the title read when the edit began, then applies the idea', async () => {
    const saved = open('Novo título');
    const put = vi.spyOn(api, 'updateIdeaTitle').mockResolvedValue(saved);
    const { result, apply } = setup(open());
    act(() => result.current.start());
    act(() => result.current.setDraft('  Novo\ntítulo  '));
    act(() => result.current.save());
    await waitFor(() => expect(result.current.editing).toBe(false));
    expect(put).toHaveBeenCalledWith('i1', 'Novo título', 'Título antigo');
    expect(apply).toHaveBeenCalledWith(saved);
  });

  it('sends one call for repeated saves before the answer', async () => {
    let resolve!: (idea: Idea) => void;
    const put = vi.spyOn(api, 'updateIdeaTitle').mockReturnValue(new Promise<Idea>((r) => (resolve = r)));
    const { result } = setup(open());
    act(() => result.current.start());
    await act(async () => {
      result.current.save();
      result.current.save();
      result.current.save();
    });
    expect(put).toHaveBeenCalledTimes(1);
    await act(async () => resolve(open()));
  });

  it('does not send an empty or too long title', () => {
    const put = vi.spyOn(api, 'updateIdeaTitle');
    const { result } = setup(open());
    act(() => result.current.start());
    act(() => result.current.setDraft(' \n '));
    act(() => result.current.save());
    expect(result.current.problem).toBe('empty');
    act(() => result.current.setDraft('a'.repeat(121)));
    act(() => result.current.save());
    expect(result.current.problem).toBe('too_long');
    expect(put).not.toHaveBeenCalled();
  });

  it('keeps the draft on a conflict, adopts the stored title as the base and saves over it next', async () => {
    const put = vi
      .spyOn(api, 'updateIdeaTitle')
      .mockRejectedValueOnce(failure(409, { detail: 'x', code: 'idea_title_changed', current_title: 'Título da outra pessoa' }))
      .mockResolvedValueOnce(open('Meu título'));
    const { result } = setup(open());
    act(() => result.current.start());
    act(() => result.current.setDraft('Meu título'));
    act(() => result.current.save());
    await waitFor(() => expect(result.current.conflictTitle).toBe('Título da outra pessoa'));
    expect(result.current.editing).toBe(true);
    expect(result.current.draft).toBe('Meu título');
    expect(result.current.error).toBeNull();
    act(() => result.current.save());
    await waitFor(() => expect(result.current.editing).toBe(false));
    expect(put).toHaveBeenLastCalledWith('i1', 'Meu título', 'Título da outra pessoa');
  });

  it('ends the edit keeping the draft when the answer is idea_not_refining', async () => {
    vi.spyOn(api, 'updateIdeaTitle').mockRejectedValue(failure(409, { detail: 'x', code: 'idea_not_refining' }));
    vi.spyOn(api, 'getIdea').mockResolvedValue(open('Título antigo', 'closed'));
    const { result } = setup(open());
    act(() => result.current.start());
    act(() => result.current.setDraft('Rascunho perdido'));
    act(() => result.current.save());
    await waitFor(() => expect(result.current.lostDraft).toBe('Rascunho perdido'));
    expect(result.current.editing).toBe(false);
  });

  it.each(['closed', 'discarded'] as const)('ends the edit keeping the draft when the idea becomes %s', (status) => {
    const { result, rerender } = setup(open());
    act(() => result.current.start());
    act(() => result.current.setDraft('Rascunho'));
    rerender({ idea: open('Título antigo', status) });
    expect(result.current.editing).toBe(false);
    expect(result.current.lostDraft).toBe('Rascunho');
  });

  it('keeps editing when the idea goes from awaiting to refining', () => {
    const { result, rerender } = setup(open('Título antigo', 'awaiting'));
    act(() => result.current.start());
    act(() => result.current.setDraft('Rascunho'));
    rerender({ idea: open('Título antigo', 'refining') });
    expect(result.current.editing).toBe(true);
    expect(result.current.lostDraft).toBeNull();
  });

  it.each(['closed', 'discarded'] as const)('does not start an edit on a %s idea', (status) => {
    const { result } = setup(open('Título antigo', status));
    act(() => result.current.start());
    expect(result.current.editing).toBe(false);
  });

  it('shows another failure, keeps the draft and allows trying again', async () => {
    const put = vi
      .spyOn(api, 'updateIdeaTitle')
      .mockRejectedValueOnce(new Error('Network Error'))
      .mockResolvedValueOnce(open('Novo'));
    const { result } = setup(open());
    act(() => result.current.start());
    act(() => result.current.setDraft('Novo'));
    act(() => result.current.save());
    await waitFor(() => expect(result.current.error).toBe('Network Error'));
    expect(result.current.editing).toBe(true);
    expect(result.current.draft).toBe('Novo');
    act(() => result.current.save());
    await waitFor(() => expect(result.current.editing).toBe(false));
    expect(put).toHaveBeenCalledTimes(2);
  });
});
