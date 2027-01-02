import { arrayMove } from '@dnd-kit/sortable';
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useRef, useState } from 'react';
import type { RowItem } from '../components/settings/PhaseCardRow';
import { nextStepUid } from '../components/settings/PipelineBox';
import type { StepDraft } from '../components/settings/StepEditor';
import { api, errorCode, manifestErrorMessage } from '../services/api';
import type { BoardColumn, BoardColumns, BoardPipeline, ColumnRole } from '../types/api';
import { useBoardColumns, useBoardPipeline } from './useBoards';
import { queryKeys } from './useWebSocket';

export type AutosaveStatus = 'idle' | 'saving' | 'saved';

/** One user action on the columns of a board, saved in order by the queue (feature 026, research R9). */
export type ColumnIntent =
  | {
      kind: 'addColumn';
      tempId: string;
      name: string;
      description: string | null;
      auto_advance: boolean;
      open_pr?: boolean;
    }
  | {
      kind: 'editColumn';
      key: string;
      name: string;
      description: string | null;
      auto_advance: boolean;
      /** A free column may become the initial or the final one; the previous holder of the role becomes free. */
      role?: ColumnRole;
      /** Final column only. */
      auto_merge?: boolean;
      auto_archive?: boolean;
      open_pr?: boolean;
    }
  /** `toIndex` counts the free (non-fixed) columns only. */
  | { kind: 'moveColumn'; key: string; toIndex: number }
  | { kind: 'removeColumn'; key: string }
  | { kind: 'setSteps'; columnKey: string; steps: StepDraft[] };

export const COLUMNS_CONFLICT_NOTICE = 'As colunas foram alteradas em outro lugar. A configuração atual foi recarregada.';

let tempCounter = 0;
const TEMP_PREFIX = 'tmp_';
export const nextColumnTempId = () => `${TEMP_PREFIX}${++tempCounter}`;

/** The column list after one intent; step intents leave it untouched. New columns go right before the final one. */
export function applyColumnIntent(columns: BoardColumn[], intent: ColumnIntent): BoardColumn[] {
  switch (intent.kind) {
    case 'addColumn': {
      const at = columns.findIndex((c) => c.role === 'final');
      const index = at === -1 ? columns.length : at;
      const added: BoardColumn = {
        key: intent.tempId,
        name: intent.name,
        description: intent.description,
        role: 'free',
        auto_advance: intent.auto_advance,
        auto_merge: false,
        auto_archive: false,
        open_pr: intent.open_pr ?? false,
        active_cards: 0,
      };
      return [...columns.slice(0, index), added, ...columns.slice(index)];
    }
    case 'editColumn': {
      const edited = columns.map((c): BoardColumn => {
        if (c.key !== intent.key) return c;
        const role = intent.role ?? c.role;
        const final = role === 'final';
        return {
          ...c,
          name: intent.name,
          description: intent.description,
          role,
          auto_advance: !final && intent.auto_advance,
          auto_merge: final && (intent.auto_merge ?? c.auto_merge),
          auto_archive: final && (intent.auto_archive ?? c.auto_archive),
          open_pr: intent.open_pr ?? c.open_pr,
        };
      });
      const promoted = edited.find((c) => c.key === intent.key);
      if (!promoted || promoted.role === 'free' || columns.find((c) => c.key === intent.key)?.role === promoted.role) {
        return edited;
      }
      // The board has one initial and one final column: the previous holder becomes free (and loses the final
      // options) and the promoted column takes its place at the edge, as the row shows them.
      const demoted = edited
        .filter((c) => c.key !== promoted.key)
        .map((c): BoardColumn =>
          c.role === promoted.role ? { ...c, role: 'free', auto_merge: false, auto_archive: false } : c,
        );
      return promoted.role === 'initial' ? [promoted, ...demoted] : [...demoted, promoted];
    }
    case 'moveColumn': {
      const free = columns.filter((c) => c.role === 'free');
      const from = free.findIndex((c) => c.key === intent.key);
      if (from === -1) return columns;
      const to = Math.max(0, Math.min(intent.toIndex, free.length - 1));
      return [
        ...columns.filter((c) => c.role === 'initial'),
        ...arrayMove(free, from, to),
        ...columns.filter((c) => c.role === 'final'),
      ];
    }
    case 'removeColumn':
      return columns.filter((c) => c.key !== intent.key);
    case 'setSteps':
      return columns;
  }
}

const keyOf = (intent: ColumnIntent): string | undefined =>
  intent.kind === 'setSteps' ? intent.columnKey : intent.kind === 'addColumn' ? undefined : intent.key;

const rekey = (intent: ColumnIntent, from: string, to: string): ColumnIntent => {
  if ((intent.kind === 'editColumn' || intent.kind === 'moveColumn' || intent.kind === 'removeColumn') && intent.key === from)
    return { ...intent, key: to };
  if (intent.kind === 'setSteps' && intent.columnKey === from) return { ...intent, columnKey: to };
  return intent;
};

/** A column shaped as an item of the card row (feature 026). */
export function toRowItem(column: BoardColumn, position: number, steps: StepDraft[] | undefined): RowItem {
  return {
    key: column.key,
    name: column.name,
    description: column.description,
    position,
    fixed: column.role !== 'free',
    agent_count: steps?.length ?? 0,
    auto_advance: column.auto_advance,
    role: column.role,
    auto_merge: column.auto_merge,
    auto_archive: column.auto_archive,
    open_pr: column.open_pr,
  };
}

/**
 * Autosave of the columns of a board (the delivery phases had the same behaviour before feature 029): every
 * action shows at once and is saved through a serial queue built from the latest confirmed state.
 * A failure undoes only its own action; `columns_changed` drops everything pending and reloads.
 */
export function useBoardColumnsAutosave(boardId: string) {
  const queryClient = useQueryClient();
  const columnsKey = queryKeys.boardColumns(boardId);
  const pipelineKey = queryKeys.boardPipeline(boardId);
  const columnsQuery = useBoardColumns(boardId);
  const pipelineQuery = useBoardPipeline(boardId);

  const queue = useRef<ColumnIntent[]>([]);
  const running = useRef(false);
  const tempKeys = useRef(new Map<string, string>());
  const shownUids = useRef(new Map<string, StepDraft[]>());
  const [pending, setPending] = useState<ColumnIntent[]>([]);
  const [status, setStatus] = useState<AutosaveStatus>('idle');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const run = useCallback(
    async (raw: ColumnIntent) => {
      const key = keyOf(raw);
      const real = key && tempKeys.current.get(key);
      const intent = key && real ? rekey(raw, key, real) : raw;
      if (intent.kind === 'setSteps') {
        const steps = intent.steps.map(({ agent_id }) => ({ agent_id }));
        const saved = await api.putBoardPipeline(boardId, { [intent.columnKey]: steps });
        await queryClient.cancelQueries({ queryKey: pipelineKey });
        queryClient.setQueryData(pipelineKey, saved);
        return;
      }
      const confirmed = queryClient.getQueryData<BoardColumns>(columnsKey);
      if (!confirmed) throw new Error('Colunas do quadro não carregadas.');
      const before = new Set(confirmed.columns.map((c) => c.key));
      const next = applyColumnIntent(confirmed.columns, intent);
      const saved = await api.putBoardColumns(boardId, {
        expected_version: confirmed.columns_version,
        columns: next.map(({ key, name, description, auto_advance, role, auto_merge, auto_archive, open_pr }) => ({
          key: before.has(key) ? key : null,
          name,
          description,
          auto_advance,
          role,
          auto_merge,
          auto_archive,
          open_pr,
        })),
      });
      await queryClient.cancelQueries({ queryKey: columnsKey });
      queryClient.setQueryData(columnsKey, saved);
      void queryClient.invalidateQueries({ queryKey: pipelineKey });
      if (intent.kind === 'addColumn') {
        const added = saved.columns.find((c) => !before.has(c.key))?.key;
        if (added) {
          tempKeys.current.set(intent.tempId, added);
          queue.current = queue.current.map((i) => rekey(i, intent.tempId, added));
        }
      }
    },
    [boardId, queryClient, columnsKey, pipelineKey],
  );

  const drain = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    let failed = false;
    while (queue.current.length > 0) {
      const intent = queue.current[0]!;
      try {
        await run(intent);
        queue.current = queue.current.slice(1);
        failed = false;
        setError(null);
        setNotice(null);
      } catch (e) {
        failed = true;
        if (errorCode(e) === 'columns_changed') {
          queue.current = [];
          setNotice(COLUMNS_CONFLICT_NOTICE);
          setError(null);
          void queryClient.invalidateQueries({ queryKey: columnsKey });
          void queryClient.invalidateQueries({ queryKey: pipelineKey });
        } else {
          queue.current = queue.current.slice(1);
          if (intent.kind === 'addColumn') queue.current = queue.current.filter((i) => keyOf(i) !== intent.tempId);
          // e.g. column_has_cards: "Há 3 cards ativos nesta coluna. Mova-os antes de remover."
          setError(manifestErrorMessage(e));
        }
      }
      setPending(queue.current);
    }
    running.current = false;
    setStatus(failed ? 'idle' : 'saved');
  }, [run, queryClient, columnsKey, pipelineKey]);

  const dispatch = useCallback(
    (intent: ColumnIntent) => {
      queue.current = [...queue.current, intent];
      setPending(queue.current);
      setStatus('saving');
      void drain();
    },
    [drain],
  );

  const confirmed = queryClient.getQueryData<BoardColumns>(columnsKey) ?? columnsQuery.data;
  const pipeline = queryClient.getQueryData<BoardPipeline>(pipelineKey) ?? pipelineQuery.data;

  const stepsByKey: Record<string, StepDraft[]> = {};
  for (const [key, steps] of Object.entries(pipeline?.columns ?? {})) {
    const previous = [...(shownUids.current.get(key) ?? [])];
    stepsByKey[key] = steps.map(({ agent_id, warnings }) => {
      const match = previous.findIndex((p) => p.agent_id === agent_id);
      const uid = match === -1 ? nextStepUid() : previous.splice(match, 1)[0]!.uid;
      return { uid, agent_id, warnings: warnings?.map((w) => w.message) };
    });
  }
  let columns = confirmed?.columns ?? [];
  for (const intent of pending) {
    columns = applyColumnIntent(columns, intent);
    if (intent.kind === 'setSteps') stepsByKey[intent.columnKey] = intent.steps;
    if (intent.kind === 'removeColumn') delete stepsByKey[intent.key];
  }
  for (const [key, steps] of Object.entries(stepsByKey)) shownUids.current.set(key, steps);

  return {
    columns,
    items: columns.map((c, i) => toRowItem(c, i, stepsByKey[c.key])),
    stepsByKey,
    pendingKeys: new Set(columns.filter((c) => c.key.startsWith(TEMP_PREFIX)).map((c) => c.key)),
    dispatch,
    status,
    error,
    notice,
    isLoading: columnsQuery.isLoading || pipelineQuery.isLoading,
    loadError: columnsQuery.error ?? pipelineQuery.error,
  };
}
