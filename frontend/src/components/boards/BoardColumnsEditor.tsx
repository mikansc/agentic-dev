import { useQuery } from '@tanstack/react-query';
import { BrainCircuit, Lock, Plus } from 'lucide-react';
import { useState } from 'react';
import { nextColumnTempId, useBoardColumnsAutosave } from '../../hooks/useBoardColumnsAutosave';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Notice, Panel, Row, SectionHeader, Stack } from '../ui';
import { COLUMN_NOUN, PhaseCardRow, RemoveDialog, type RowItem } from '../settings/PhaseCardRow';
import { PhaseFormModal } from '../settings/PhaseFormModal';

/** At most this many columns per board (backend MAX_COLUMNS). */
export const MAX_COLUMNS = 12;

type Editing = { mode: 'add' } | { mode: 'edit'; column: RowItem };

export const activeCardsMessage = (count: number) =>
  `Há ${count} ${count === 1 ? 'card ativo' : 'cards ativos'} nesta coluna. Mova-os antes de remover.`;

/**
 * The columns of a board as cards, with the look and behaviour of the former delivery phases (feature 026, FR-032):
 * title, description, agents and auto-advance, every action saved on the spot. The initial and the final
 * column are chosen by role (issue #681): renamable, never moved or removed; making another column initial or final
 * demotes the previous one.
 */
export function BoardColumnsEditor({
  projectId,
  boardId,
  onOpenAgents,
}: {
  projectId: string;
  boardId: string;
  onOpenAgents: () => void;
}) {
  const autosave = useBoardColumnsAutosave(boardId);
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const [editing, setEditing] = useState<Editing | null>(null);
  const [removing, setRemoving] = useState<RowItem | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);
  const { columns, items, stepsByKey, pendingKeys, dispatch, status } = autosave;

  const failure = autosave.loadError ?? agents.error;
  if (failure) return <ErrorText role="alert">{errorMessage(failure)}</ErrorText>;
  if (autosave.isLoading || agents.isLoading) return <Muted>Carregando colunas…</Muted>;
  const full = columns.length >= MAX_COLUMNS;
  const catalog = agents.data ?? [];
  const finalKey = columns.find((c) => c.role === 'final')?.key;
  const openPrColumn = columns.find((c) => c.open_pr);
  const openPrTakenBy =
    editing && openPrColumn && (editing.mode === 'add' || openPrColumn.key !== editing.column.key)
      ? openPrColumn.name
      : null;

  const remove = (item: RowItem) => {
    const active = columns.find((c) => c.key === item.key)?.active_cards ?? 0;
    if (active > 0) {
      setBlocked(activeCardsMessage(active));
      return;
    }
    setBlocked(null);
    setRemoving(item);
  };

  return (
    <Panel>
      <Stack $gap={3}>
        <SectionHeader
          level={3}
          title="Colunas"
          description={
            <>
              Adicione, renomeie, reordene ou remova colunas e escolha os agentes de cada uma. Mover um card para a
              coluna dispara os agentes dela. <Lock size={11} /> A coluna inicial e a coluna final são fixas; para trocar, torne outra coluna a inicial ou a final.
            </>
          }
          actions={
            <Row>
              <Muted aria-live="polite">{status === 'saving' ? 'Salvando…' : status === 'saved' ? 'Salvo' : ''}</Muted>
              <Button
                type="button"
                $variant="primary"
                disabled={full}
                title={full ? `Máximo de ${MAX_COLUMNS} colunas` : undefined}
                onClick={() => setEditing({ mode: 'add' })}
              >
                <Plus size={14} /> Adicionar coluna
              </Button>
            </Row>
          }
        />
        {full && <Muted>Máximo de {MAX_COLUMNS} colunas</Muted>}
        {autosave.notice && <Notice role="status">{autosave.notice}</Notice>}
      {(blocked ?? autosave.error) && <ErrorText role="alert">{blocked ?? autosave.error}</ErrorText>}
      {catalog.length === 0 && (
        <div>
          <Muted>Cadastre agentes no catálogo do projeto para configurá-los nas colunas. </Muted>
          <Button $variant="ghost" onClick={onOpenAgents}>
            <BrainCircuit size={14} /> Cadastrar agente
          </Button>
        </div>
      )}

      <PhaseCardRow
        phases={items}
        noun={COLUMN_NOUN}
        ariaLabel="Colunas do quadro"
        disabledStructure={false}
        pendingKeys={pendingKeys}
        stepsByKey={stepsByKey}
        agents={catalog}
        onEdit={(column) => setEditing({ mode: 'edit', column })}
        onRemove={remove}
        onMove={(key, toIndex) => dispatch({ kind: 'moveColumn', key, toIndex })}
        onStepsChange={(columnKey, steps) => dispatch({ kind: 'setSteps', columnKey, steps })}
        projectId={projectId}
      />
      </Stack>

      {editing && (
        <PhaseFormModal
          mode={editing.mode}
          noun={COLUMN_NOUN}
          withAutoAdvance={editing.mode === 'add' || editing.column.key !== finalKey}
          withRole
          withOpenPr
          openPrTakenBy={openPrTakenBy}
          initial={editing.mode === 'edit' ? editing.column : undefined}
          otherNames={items.filter((c) => editing.mode === 'add' || c.key !== editing.column.key).map((c) => c.name)}
          onClose={() => setEditing(null)}
          onSubmit={({ name, description, auto_advance = false, role, auto_merge, auto_archive, open_pr }) => {
            setEditing(null);
            dispatch(
              editing.mode === 'add'
                ? {
                    kind: 'addColumn',
                    tempId: nextColumnTempId(),
                    name,
                    description,
                    auto_advance,
                    open_pr,
                  }
                : {
                    kind: 'editColumn',
                    key: editing.column.key,
                    name,
                    description,
                    auto_advance,
                    role,
                    auto_merge,
                    auto_archive,
                    open_pr,
                  },
            );
          }}
        />
      )}
      {removing && (
        <RemoveDialog
          phase={removing}
          noun={COLUMN_NOUN}
          onClose={() => setRemoving(null)}
          onConfirm={() => {
            dispatch({ kind: 'removeColumn', key: removing.key });
            setRemoving(null);
          }}
        />
      )}
    </Panel>
  );
}
