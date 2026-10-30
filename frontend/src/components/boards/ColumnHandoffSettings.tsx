import { useQueryClient } from '@tanstack/react-query';
import { ArrowRightLeft } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import type { ColumnIntent } from '../../hooks/useBoardColumnsAutosave';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { Agent, BoardColumn } from '../../types/api';
import type { StepDraft } from '../settings/StepEditor';
import { nextStepUid } from '../settings/PipelineBox';

/** Name of the preset agent offered as the review column's first step (backend agent_presets.PR_WRITER). */
export const PR_WRITER_NAME = 'PR writer';
/** The column whose runner action opens the PR (backend COLUMN_ACTIONS). */
export const REVIEW_KEY = 'review';

export const HINT_INITIAL = 'A coluna inicial não troca handoff';
export const HINT_NO_AGENTS = 'Adicione ao menos um agente para produzir handoff';
export const PR_WRITER_OFFER =
  'Adicionar o agente PR writer como primeiro passo? Ele reescreve o corpo do PR a partir do handoff.';

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  th,
  td {
    padding: 6px 8px;
    text-align: left;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  }
  th:not(:first-child),
  td:not(:first-child) {
    width: 140px;
    text-align: center;
  }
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

/**
 * Which columns produce and consume a handoff (feature 027, contracts/ui.md). Producing needs agents;
 * the initial column takes neither. Turning on "consome" in the review column offers the PR writer.
 */
export function ColumnHandoffSettings({
  projectId,
  columns,
  stepsByKey,
  pendingKeys,
  agents,
  dispatch,
}: {
  projectId: string;
  columns: BoardColumn[];
  stepsByKey: Record<string, StepDraft[]>;
  pendingKeys: Set<string>;
  agents: Agent[];
  dispatch: (intent: ColumnIntent) => void;
}) {
  const queryClient = useQueryClient();
  const [offerFor, setOfferFor] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const firstIsPrWriter = (key: string) => {
    const first = stepsByKey[key]?.[0];
    return first !== undefined && agents.find((a) => a.id === first.agent_id)?.name === PR_WRITER_NAME;
  };

  const set = (column: BoardColumn, produces: boolean, consumes: boolean) => {
    dispatch({ kind: 'setHandoff', key: column.key, produces, consumes });
    if (column.key === REVIEW_KEY && consumes && !column.handoff_consumes && !firstIsPrWriter(column.key)) {
      setOfferFor(column.key);
    }
  };

  const addPrWriter = async (key: string) => {
    setAdding(true);
    setError(null);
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
      setError(errorMessage(e));
    } finally {
      setAdding(false);
    }
  };

  return (
    <section aria-labelledby="handoff-title" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div>
        <strong id="handoff-title">
          <ArrowRightLeft size={14} /> Handoff entre colunas
        </strong>
        <div>
          <Muted>
            Uma coluna que produz handoff termina com um resumo (decisões, pendências e riscos). A próxima coluna que
            consome recebe esse resumo no primeiro agente.
          </Muted>
        </div>
      </div>
      <Table aria-label="Handoff das colunas">
        <thead>
          <tr>
            <th>Coluna</th>
            <th>Produz handoff</th>
            <th>Consome handoff</th>
          </tr>
        </thead>
        <tbody>
          {columns.map((column) => {
            const initial = column.role === 'initial';
            const pending = pendingKeys.has(column.key);
            const noAgents = (stepsByKey[column.key]?.length ?? 0) === 0;
            const produceHint = initial ? HINT_INITIAL : noAgents || pending ? HINT_NO_AGENTS : undefined;
            return (
              <tr key={column.key}>
                <td>{column.name}</td>
                <td title={produceHint}>
                  <input
                    type="checkbox"
                    aria-label={`${column.name}: produz handoff`}
                    checked={column.handoff_produces}
                    disabled={initial || pending || (noAgents && !column.handoff_produces)}
                    onChange={(e) => set(column, e.target.checked, column.handoff_consumes)}
                  />
                </td>
                <td title={initial ? HINT_INITIAL : undefined}>
                  <input
                    type="checkbox"
                    aria-label={`${column.name}: consome handoff`}
                    checked={column.handoff_consumes}
                    disabled={initial || pending}
                    onChange={(e) => set(column, column.handoff_produces, e.target.checked)}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </Table>
      {offerFor && (
        <Offer role="status">
          <span>{PR_WRITER_OFFER}</span>
          <Row>
            <Button type="button" $variant="primary" disabled={adding} onClick={() => void addPrWriter(offerFor)}>
              Adicionar
            </Button>
            <Button type="button" $variant="ghost" onClick={() => setOfferFor(null)}>
              Agora não
            </Button>
          </Row>
        </Offer>
      )}
      {error && <ErrorText role="alert">{error}</ErrorText>}
    </section>
  );
}
