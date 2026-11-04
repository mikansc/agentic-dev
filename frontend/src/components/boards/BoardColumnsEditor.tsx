import { useQuery, useQueryClient } from '@tanstack/react-query';
import { BrainCircuit, Lock, Plus } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { nextColumnTempId, useBoardColumnsAutosave } from '../../hooks/useBoardColumnsAutosave';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import { COLUMN_NOUN, PhaseCardRow, RemoveDialog, type RowItem } from '../settings/PhaseCardRow';
import { PhaseFormModal } from '../settings/PhaseFormModal';
import { nextStepUid } from '../settings/PipelineBox';
import { PR_WRITER_NAME, PR_WRITER_OFFER, REVIEW_KEY } from './handoff';

/** At most this many columns per board (backend MAX_COLUMNS). */
export const MAX_COLUMNS = 12;

const Notice = styled.p`
  margin: 0;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.primaryMuted};
`;

const Offer = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.primaryMuted};
`;

type Editing = { mode: 'add' } | { mode: 'edit'; column: RowItem };

export const activeCardsMessage = (count: number) =>
  `Há ${count} ${count === 1 ? 'card ativo' : 'cards ativos'} nesta coluna. Mova-os antes de remover.`;

/**
 * The columns of a board as cards, with the look and behaviour of the former delivery phases (feature 026, FR-032):
 * title, description, agents and auto-advance, every action saved on the spot. Backlog and the final
 * column are fixed: renamable, never moved or removed. Saving "consome" on the review column offers the PR writer.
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
  const queryClient = useQueryClient();
  const autosave = useBoardColumnsAutosave(boardId);
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const [editing, setEditing] = useState<Editing | null>(null);
  const [removing, setRemoving] = useState<RowItem | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);
  const [offerFor, setOfferFor] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [offerError, setOfferError] = useState<string | null>(null);
  const { columns, items, stepsByKey, pendingKeys, dispatch, status } = autosave;

  const failure = autosave.loadError ?? agents.error;
  if (failure) return <ErrorText>{errorMessage(failure)}</ErrorText>;
  if (autosave.isLoading || agents.isLoading) return <Muted>Carregando colunas…</Muted>;
  const full = columns.length >= MAX_COLUMNS;
  const catalog = agents.data ?? [];
  const finalKey = columns.find((c) => c.role === 'final')?.key;
  // The flags and the role come from the column itself; the row item only has what the card shows.
  const editedColumn = editing?.mode === 'edit' ? columns.find((c) => c.key === editing.column.key) : undefined;

  const remove = (item: RowItem) => {
    const active = columns.find((c) => c.key === item.key)?.active_cards ?? 0;
    if (active > 0) {
      setBlocked(activeCardsMessage(active));
      return;
    }
    setBlocked(null);
    setRemoving(item);
  };

  const firstIsPrWriter = (key: string) => {
    const first = stepsByKey[key]?.[0];
    return first !== undefined && catalog.find((a) => a.id === first.agent_id)?.name === PR_WRITER_NAME;
  };

  const addPrWriter = async (key: string) => {
    setAdding(true);
    setOfferError(null);
    try {
      const agent = await api.ensurePrWriterAgent(projectId);
      void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      const current = stepsByKey[key] ?? [];
      dispatch({
        kind: 'setSteps',
        columnKey: key,
        steps: [{ uid: nextStepUid(), agent_id: agent.id, chain_previous: false }, ...current],
      });
      setOfferFor(null);
    } catch (e) {
      setOfferError(errorMessage(e));
    } finally {
      setAdding(false);
    }
  };

  const dismissOffer = () => {
    setOfferFor(null);
    setOfferError(null);
  };

  return (
    <Panel aria-labelledby="column-list-title" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Row $justify="space-between">
        <div>
          <strong id="column-list-title">Colunas</strong>
          <div>
            <Muted>
              Adicione, renomeie, reordene ou remova colunas e escolha os agentes de cada uma. Mover um card para a
              coluna dispara os agentes dela. <Lock size={11} /> Backlog e a coluna final são fixas.
            </Muted>
          </div>
        </div>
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
      </Row>
      {full && <Muted>Máximo de {MAX_COLUMNS} colunas</Muted>}
      {autosave.notice && <Notice role="status">{autosave.notice}</Notice>}
      {offerFor && (
        <Offer role="status">
          <span>{PR_WRITER_OFFER}</span>
          <Row>
            <Button type="button" $variant="primary" disabled={adding} onClick={() => void addPrWriter(offerFor)}>
              Adicionar
            </Button>
            <Button type="button" $variant="ghost" disabled={adding} onClick={dismissOffer}>
              Agora não
            </Button>
          </Row>
        </Offer>
      )}
      {offerError && <ErrorText role="alert">{offerError}</ErrorText>}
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
        onOpenAgents={onOpenAgents}
      />

      {editing && (
        <PhaseFormModal
          mode={editing.mode}
          noun={COLUMN_NOUN}
          withAutoAdvance={editing.mode === 'add' || editing.column.key !== finalKey}
          handoff={
            editing.mode === 'add'
              ? { initialColumn: false, hasAgents: false }
              : {
                  initialColumn: editedColumn?.role === 'initial',
                  hasAgents: (stepsByKey[editing.column.key]?.length ?? 0) > 0,
                }
          }
          initial={
            editing.mode === 'edit'
              ? {
                  ...editing.column,
                  handoff_produces: editedColumn?.handoff_produces ?? false,
                  handoff_consumes: editedColumn?.handoff_consumes ?? false,
                }
              : undefined
          }
          otherNames={items.filter((c) => editing.mode === 'add' || c.key !== editing.column.key).map((c) => c.name)}
          onClose={() => setEditing(null)}
          onSubmit={({
            name,
            description,
            auto_advance = false,
            handoff_produces = false,
            handoff_consumes = false,
          }) => {
            setEditing(null);
            if (
              editing.mode === 'edit' &&
              editing.column.key === REVIEW_KEY &&
              handoff_consumes &&
              !editedColumn?.handoff_consumes &&
              !firstIsPrWriter(REVIEW_KEY)
            ) {
              setOfferFor(REVIEW_KEY);
            }
            dispatch(
              editing.mode === 'add'
                ? {
                    kind: 'addColumn',
                    tempId: nextColumnTempId(),
                    name,
                    description,
                    auto_advance,
                    handoff_produces,
                    handoff_consumes,
                  }
                : {
                    kind: 'editColumn',
                    key: editing.column.key,
                    name,
                    description,
                    auto_advance,
                    handoff_produces,
                    handoff_consumes,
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
