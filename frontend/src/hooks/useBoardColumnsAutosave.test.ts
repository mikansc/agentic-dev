import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeBoardColumns } from '../test/factories';
import type { BoardColumns, BoardPipeline } from '../types/api';
import { applyColumnIntent, useBoardColumnsAutosave } from './useBoardColumnsAutosave';

describe('applyColumnIntent', () => {
  const { columns } = makeBoardColumns();

  it('adds a column before the final one', () => {
    const next = applyColumnIntent(columns, {
      kind: 'addColumn',
      tempId: 'tmp_x',
      name: 'Spec',
      description: null,
      auto_advance: false,
    });
    expect(next.at(-2)?.key).toBe('tmp_x');
    expect(next.at(-2)?.name).toBe('Spec');
  });

  it('moves the initial role to another column, which goes to the top, and demotes the previous one', () => {
    const next = applyColumnIntent(columns, {
      kind: 'editColumn',
      key: 'doing',
      name: 'Doing',
      description: null,
      auto_advance: false,
      role: 'initial',
    });
    expect(next.map((c) => [c.key, c.role])).toEqual([
      ['doing', 'initial'],
      ['backlog', 'free'],
      ['todo', 'free'],
      ['review', 'free'],
      ['staging', 'free'],
      ['production', 'final'],
    ]);
  });

  it('moves the final role to another column and drops the options of the previous one', () => {
    const next = applyColumnIntent(columns, {
      kind: 'editColumn',
      key: 'staging',
      name: 'Staging',
      description: null,
      auto_advance: true,
      role: 'final',
      auto_merge: true,
      auto_archive: false,
    });
    expect(next.map((c) => [c.key, c.role, c.auto_advance, c.auto_merge, c.auto_archive])).toEqual([
      ['backlog', 'initial', false, false, false],
      ['todo', 'free', false, false, false],
      ['doing', 'free', false, false, false],
      ['review', 'free', false, false, false],
      ['production', 'free', false, false, false],
      ['staging', 'final', false, true, false],
    ]);
  });

  it('keeps the options of the final column when only its text is edited', () => {
    const next = applyColumnIntent(columns, {
      kind: 'editColumn',
      key: 'production',
      name: 'Prod',
      description: null,
      auto_advance: false,
    });
    expect(next.at(-1)).toMatchObject({ role: 'final', auto_merge: true, auto_archive: true });
  });

  it('edits a column', () => {
    const next = applyColumnIntent(columns, {
      kind: 'editColumn',
      key: 'doing',
      name: 'Doing 2',
      description: 'Updated',
      auto_advance: true,
    });
    expect(next.find((c) => c.key === 'doing')).toMatchObject({
      name: 'Doing 2',
      description: 'Updated',
      auto_advance: true,
    });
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

  it('saves a pending setSteps before a subsequent editColumn', async () => {
    const order: string[] = [];
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    vi.spyOn(api, 'putBoardPipeline').mockImplementation(async (_id, body) => {
      order.push('pipeline');
      await gate;
      return { columns: body } as BoardPipeline;
    });
    vi.spyOn(api, 'putBoardColumns').mockImplementation(async (_id, body) => {
      order.push('columns');
      columns = {
        columns_version: columns.columns_version + 1,
        columns: body.columns.map((c, i) => ({ ...columns.columns[0]!, ...c, key: c.key ?? `c_${i}`, role: 'free' })),
      };
      return columns;
    });
    const { result } = setup();
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    act(() => {
      result.current.dispatch({
        kind: 'setSteps',
        columnKey: 'doing',
        steps: [{ uid: 's1', agent_id: 'dev' }],
      });
      result.current.dispatch({
        kind: 'editColumn',
        key: 'doing',
        name: 'Doing 2',
        description: null,
        auto_advance: true,
      });
    });
    expect(result.current.columns.find((c) => c.key === 'doing')?.name).toBe('Doing 2');
    expect(api.putBoardColumns).not.toHaveBeenCalled();

    release();
    await waitFor(() => expect(result.current.status).toBe('saved'));
    expect(order).toEqual(['pipeline', 'columns']);
    expect(result.current.error).toBeNull();
    const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
    expect(body.columns.find((c) => c.key === 'doing')).toMatchObject({ name: 'Doing 2', auto_advance: true });
  });

  it('sends a new column in the PUT without legacy handoff flags', async () => {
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
      }),
    );
    await waitFor(() => expect(result.current.status).toBe('saved'));
    const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
    expect(body.columns.at(-2)).toEqual({
      key: null,
      name: 'Spec',
      description: null,
      auto_advance: false,
      role: 'free',
      auto_merge: false,
      auto_archive: false,
      open_pr: false,
    });
  });
});
