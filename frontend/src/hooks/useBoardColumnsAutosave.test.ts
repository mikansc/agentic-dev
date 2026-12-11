import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeBoardColumns } from '../test/factories';
import type { BoardColumns, BoardPipeline } from '../types/api';
import { applyColumnIntent, useBoardColumnsAutosave } from './useBoardColumnsAutosave';

const flags = (columns: BoardColumns['columns'], key: string) => {
  const column = columns.find((c) => c.key === key)!;
  return { produces: column.handoff_produces, consumes: column.handoff_consumes };
};

describe('applyColumnIntent handoff flags (AD-94)', () => {
  const { columns } = makeBoardColumns([{}, {}, { handoff_produces: true, handoff_consumes: true }]);

  it('adds a column with the flags of the intent', () => {
    const next = applyColumnIntent(columns, {
      kind: 'addColumn',
      tempId: 'tmp_x',
      name: 'Spec',
      description: null,
      auto_advance: false,
      handoff_produces: false,
      handoff_consumes: true,
    });
    expect(flags(next, 'tmp_x')).toEqual({ produces: false, consumes: true });
  });

  it('edits the flags of a column', () => {
    const next = applyColumnIntent(columns, {
      kind: 'editColumn',
      key: 'doing',
      name: 'Doing',
      description: null,
      auto_advance: false,
      handoff_produces: false,
      handoff_consumes: true,
    });
    expect(flags(next, 'doing')).toEqual({ produces: false, consumes: true });
    expect(flags(next, 'todo')).toEqual({ produces: false, consumes: false });
  });
});

describe('useBoardColumnsAutosave', () => {
  let columns: BoardColumns;
  beforeEach(() => {
    columns = makeBoardColumns();
    vi.spyOn(api, 'getBoardColumns').mockImplementation(async () => columns);
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
  });
  afterEach(() => vi.restoreAllMocks());

  function setup() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children);
    return renderHook(() => useBoardColumnsAutosave('b1'), { wrapper });
  }

  it('saves a pending setSteps before the editColumn that turns on produces', async () => {
    const order: string[] = [];
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    let stepsSaved = false;
    vi.spyOn(api, 'putBoardPipeline').mockImplementation(async (_id, body) => {
      order.push('pipeline');
      await gate;
      stepsSaved = true;
      return { columns: body } as BoardPipeline;
    });
    vi.spyOn(api, 'putBoardColumns').mockImplementation(async (_id, body) => {
      order.push('columns');
      // The backend rule column_handoff_requires_agents: the agents must already be saved.
      const doing = body.columns.find((c) => c.key === 'doing')!;
      if (doing.handoff_produces && !stepsSaved) throw new Error('column_handoff_requires_agents');
      columns = {
        columns_version: columns.columns_version + 1,
        columns: columns.columns.map((c) => {
          const sent = body.columns.find((b) => b.key === c.key)!;
          return { ...c, handoff_produces: sent.handoff_produces, handoff_consumes: sent.handoff_consumes };
        }),
      };
      return columns;
    });
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    act(() => {
      result.current.dispatch({
        kind: 'setSteps',
        columnKey: 'doing',
        steps: [{ uid: 's1', agent_id: 'dev', chain_previous: false }],
      });
      result.current.dispatch({
        kind: 'editColumn',
        key: 'doing',
        name: 'Doing',
        description: null,
        auto_advance: false,
        handoff_produces: true,
        handoff_consumes: false,
      });
    });
    // The edit shows at once, while the steps are still being saved.
    expect(flags(result.current.columns, 'doing').produces).toBe(true);
    expect(api.putBoardColumns).not.toHaveBeenCalled();

    release();
    await waitFor(() => expect(result.current.status).toBe('saved'));
    expect(order).toEqual(['pipeline', 'columns']);
    expect(result.current.error).toBeNull();
    const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
    expect(body.columns.find((c) => c.key === 'doing')).toMatchObject({ handoff_produces: true, handoff_consumes: false });
  });

  it('sends the flags of a new column in the PUT', async () => {
    vi.spyOn(api, 'putBoardColumns').mockImplementation(async (_id, body) => {
      columns = {
        columns_version: 1,
        columns: body.columns.map((c, i) => ({ ...columns.columns[0]!, ...c, key: c.key ?? `c_${i}`, role: 'free' })),
      };
      return columns;
    });
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    act(() =>
      result.current.dispatch({
        kind: 'addColumn',
        tempId: 'tmp_new',
        name: 'Spec',
        description: null,
        auto_advance: false,
        handoff_produces: false,
        handoff_consumes: true,
      }),
    );
    await waitFor(() => expect(result.current.status).toBe('saved'));
    const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
    expect(body.columns.at(-2)).toEqual({
      key: null,
      name: 'Spec',
      description: null,
      auto_advance: false,
      handoff_produces: false,
      handoff_consumes: true,
    });
  });
});
