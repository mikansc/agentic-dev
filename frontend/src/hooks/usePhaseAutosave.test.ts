import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { createElement, type ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { api, type PhaseConfigUpdate } from '../services/api';
import { emptyPipeline, makePhaseConfig } from '../test/utils';
import type { PhaseConfig } from '../types/api';
import { applyIntents, CONFLICT_NOTICE, usePhaseAutosave } from './usePhaseAutosave';
import { queryKeys } from './useWebSocket';

function apiError(status: number, data: object): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, { status, statusText: '', headers: {}, config, data });
}

/** What the server would answer to a PUT /phases body. */
function saved(body: PhaseConfigUpdate, base = makePhaseConfig()): PhaseConfig {
  return {
    ...base,
    version: body.version + 1,
    phases: body.phases.map((p, position) => ({
      key: p.key ?? `p_new${position}`,
      name: p.name,
      description: p.description ?? null,
      position,
      fixed: p.key === 'task_breakdown' || p.key === 'execution',
      agent_count: 0,
    })),
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function setup(config = makePhaseConfig()) {
  vi.spyOn(api, 'getPhases').mockResolvedValue(config);
  vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children);
  const view = renderHook(() => usePhaseAutosave('p1'), { wrapper });
  return { client, ...view };
}

const keys = (phases: { key: string }[]) => phases.map((p) => p.key);

describe('applyIntents', () => {
  const phases = makePhaseConfig().phases;

  it('adds before Task Breakdown and moves among the free phases only', () => {
    const shown = applyIntents(phases, {}, [
      { kind: 'addPhase', tempId: 'tmp_1', name: 'Nova', description: null },
      { kind: 'movePhase', key: 'tmp_1', toIndex: 0 },
      { kind: 'movePhase', key: 'discovery', toIndex: 99 },
    ]);
    expect(keys(shown.phases)).toEqual(['tmp_1', 'technical_studies', 'technical_decisions', 'discovery', 'task_breakdown', 'execution']);
    expect(shown.phases.map((p) => p.position)).toEqual([0, 1, 2, 3, 4, 5]);
  });

  it('edits, removes and replaces the steps of a phase', () => {
    const steps = [{ uid: 'u1', agent_id: 'a', chain_previous: false }];
    const shown = applyIntents(phases, { technical_studies: [] }, [
      { kind: 'editPhase', key: 'discovery', name: 'Descoberta', description: 'Escopo' },
      { kind: 'removePhase', key: 'technical_studies' },
      { kind: 'setSteps', phaseKey: 'technical_decisions', steps },
    ]);
    expect(shown.phases[0]).toMatchObject({ key: 'discovery', name: 'Descoberta', description: 'Escopo' });
    expect(keys(shown.phases)).not.toContain('technical_studies');
    expect(shown.stepsByKey).toEqual({ technical_decisions: steps });
    expect(shown.phases.find((p) => p.key === 'technical_decisions')!.agent_count).toBe(1);
  });
});

describe('usePhaseAutosave', () => {
  it('shows an action at once and sends the whole list with explicit descriptions', async () => {
    const pending = deferred<PhaseConfig>();
    const update = vi.spyOn(api, 'updatePhases').mockReturnValue(pending.promise);
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.status).toBe('idle');

    act(() => result.current.dispatch({ kind: 'addPhase', tempId: 'tmp_x', name: 'Revisão', description: 'Segurança' }));
    expect(keys(result.current.phases)).toEqual([
      'discovery',
      'technical_studies',
      'technical_decisions',
      'tmp_x',
      'task_breakdown',
      'execution',
    ]);
    expect(result.current.status).toBe('saving');
    expect(result.current.pendingKeys.has('tmp_x')).toBe(true);

    const body = update.mock.calls[0]![1];
    expect(body.version).toBe(0);
    expect(body.phases[0]).toEqual({ key: 'discovery', name: 'Discovery', description: 'Requisitos, escopo e critérios de aceite' });
    expect(body.phases[3]).toEqual({ name: 'Revisão', description: 'Segurança' });

    await act(async () => pending.resolve(saved(body)));
    await waitFor(() => expect(result.current.status).toBe('saved'));
    expect(keys(result.current.phases)[3]).toBe('p_new3');
    expect(result.current.pendingKeys.size).toBe(0);
  });

  it('runs one request at a time, in order, each with the version of the previous answer', async () => {
    const first = deferred<PhaseConfig>();
    const update = vi
      .spyOn(api, 'updatePhases')
      .mockImplementationOnce(() => first.promise)
      .mockImplementation(async (_id, body) => saved(body));
    const pipeline = vi.spyOn(api, 'updatePipeline').mockImplementation(async () => emptyPipeline());
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    act(() => {
      result.current.dispatch({ kind: 'addPhase', tempId: 'tmp_a', name: 'Nova', description: null });
      result.current.dispatch({ kind: 'setSteps', phaseKey: 'tmp_a', steps: [{ uid: 'u', agent_id: 'dev', chain_previous: false }] });
      result.current.dispatch({ kind: 'movePhase', key: 'tmp_a', toIndex: 0 });
    });
    expect(update).toHaveBeenCalledTimes(1);
    expect(pipeline).not.toHaveBeenCalled();
    expect(keys(result.current.phases)[0]).toBe('tmp_a');

    await act(async () => first.resolve(saved(update.mock.calls[0]![1])));
    await waitFor(() => expect(update).toHaveBeenCalledTimes(2));
    // The temporary key was rewritten to the one the server generated.
    expect(pipeline).toHaveBeenCalledWith('p1', { phases: { p_new3: [{ agent_id: 'dev', chain_previous: false }] } });
    const second = update.mock.calls[1]![1];
    expect(second.version).toBe(1);
    expect(second.phases[0]).toMatchObject({ key: 'p_new3', name: 'Nova' });
    await waitFor(() => expect(result.current.status).toBe('saved'));
  });

  it('undoes only the action that failed and keeps going', async () => {
    const update = vi
      .spyOn(api, 'updatePhases')
      .mockRejectedValueOnce(apiError(500, { detail: 'Falhou' }))
      .mockImplementation(async (_id, body) => saved(body));
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    act(() => {
      result.current.dispatch({ kind: 'removePhase', key: 'discovery' });
      result.current.dispatch({ kind: 'editPhase', key: 'technical_studies', name: 'Estudos', description: null });
    });
    await waitFor(() => expect(update).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(result.current.status).toBe('saved'));
    expect(keys(result.current.phases)).toContain('discovery');
    expect(result.current.phases[1]!.name).toBe('Estudos');
    // The error of the first action is cleared by the later success.
    expect(result.current.error).toBeNull();
  });

  it('keeps the error when the last action fails', async () => {
    vi.spyOn(api, 'updatePhases').mockRejectedValue(apiError(422, { detail: [{ msg: 'Nome repetido' }] }));
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    act(() => result.current.dispatch({ kind: 'editPhase', key: 'discovery', name: 'X', description: null }));
    await waitFor(() => expect(result.current.error).toBe('Nome repetido'));
    expect(result.current.phases[0]!.name).toBe('Discovery');
    expect(result.current.status).toBe('idle');
  });

  it('marks the phases locked on phases_locked', async () => {
    vi.spyOn(api, 'updatePhases').mockRejectedValue(apiError(409, { code: 'phases_locked', detail: 'Locked', active_deliveries: 2 }));
    const { result, client } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    vi.mocked(api.getPhases).mockResolvedValue(makePhaseConfig({ editable: false, active_deliveries: 2 }));
    act(() => result.current.dispatch({ kind: 'removePhase', key: 'discovery' }));
    await waitFor(() => expect(client.getQueryData<PhaseConfig>(queryKeys.phases('p1'))?.editable).toBe(false));
    expect(client.getQueryData<PhaseConfig>(queryKeys.phases('p1'))?.active_deliveries).toBe(2);
    expect(keys(result.current.phases)).toContain('discovery');
  });

  it('drops every pending action and reloads on phases_changed', async () => {
    const update = vi.spyOn(api, 'updatePhases').mockRejectedValueOnce(apiError(409, { code: 'phases_changed', detail: 'Changed', version: 5 }));
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    const getPhases = vi.mocked(api.getPhases);
    getPhases.mockClear();
    getPhases.mockResolvedValue(makePhaseConfig({ version: 5 }));

    act(() => {
      result.current.dispatch({ kind: 'removePhase', key: 'discovery' });
      result.current.dispatch({ kind: 'editPhase', key: 'technical_studies', name: 'Estudos', description: null });
    });
    await waitFor(() => expect(result.current.notice).toBe(CONFLICT_NOTICE));
    expect(update).toHaveBeenCalledTimes(1);
    expect(getPhases).toHaveBeenCalled();
    expect(result.current.phases[1]!.name).toBe('Estudos Técnicos');
    expect(keys(result.current.phases)).toContain('discovery');
  });

  it('keeps showing pending actions when a refetch changes the confirmed state', async () => {
    const pending = deferred<PhaseConfig>();
    vi.spyOn(api, 'updatePhases').mockReturnValue(pending.promise);
    const { result, client } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    act(() => result.current.dispatch({ kind: 'editPhase', key: 'discovery', name: 'Descoberta', description: null }));

    act(() => client.setQueryData(queryKeys.phases('p1'), makePhaseConfig({ version: 0, active_deliveries: 0 })));
    expect(result.current.phases[0]!.name).toBe('Descoberta');
    await act(async () => pending.resolve(saved(vi.mocked(api.updatePhases).mock.calls[0]![1])));
    await waitFor(() => expect(result.current.status).toBe('saved'));
    expect(result.current.phases[0]!.name).toBe('Descoberta');
  });
});
