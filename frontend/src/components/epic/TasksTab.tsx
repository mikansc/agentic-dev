import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Circle, KanbanSquare, Loader2, RotateCcw, Sparkles } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { epicLogKey, useLiveLogs } from '../../hooks/logStore';
import { useBoards } from '../../hooks/useBoards';
import { queryKeys } from '../../hooks/useWebSocket';
import { epicBoardPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { Epic, EpicJobAction } from '../../types/api';
import { Terminal } from '../terminal/Terminal';
import { EpicProgressBar } from './EpicsView';

const Table = styled.table`
  border-collapse: collapse;
  font-size: 13px;
  th, td { text-align: left; padding: 6px 10px; border-bottom: 1px solid ${({ theme }) => theme.colors.border}; }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
`;

const BoardLink = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: ${({ theme }) => theme.colors.primary};
`;

const Steps = styled.ol`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
  li { display: flex; align-items: center; gap: 8px; }
  li[data-state='done'] { color: ${({ theme }) => theme.colors.textMuted}; }
  li[data-state='current'] { font-weight: 600; }
  li[data-state='todo'] { color: ${({ theme }) => theme.colors.textMuted}; }
`;

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
`;

type StepState = 'done' | 'current' | 'todo';

/** The preparation steps and where the epic is: ADRs first (branch on the first approval), then the cards. */
function preparationSteps(epic: Epic): { label: string; state: StepState }[] {
  const action: EpicJobAction | null = epic.job_action;
  if (action === 'update_adrs') return [{ label: 'Atualizando ADRs', state: 'current' }];
  const generating = action === 'generate_cards';
  return [
    { label: 'Criando branch e ADRs', state: generating ? 'done' : 'current' },
    { label: 'Gerando cards', state: generating ? 'current' : 'todo' },
  ];
}

function StepIcon({ state }: { state: StepState }) {
  if (state === 'done') return <Check size={14} aria-hidden />;
  if (state === 'current') return <Loader2 size={14} aria-hidden />;
  return <Circle size={14} aria-hidden />;
}

/** The epic job's live output (EPIC_LOG); not stored, so it starts empty after a reload. */
function EpicJobLog({ epicId }: { epicId: string }) {
  const lines = useLiveLogs(epicLogKey(epicId));
  return <Terminal lines={lines} emptyText="Os logs do job aparecem aqui enquanto ele roda." />;
}

/**
 * From the approval to the cards (feature 029, US4): the preparation steps while `preparing`, the reason and
 * "Tentar de novo" when it failed, and "Gerar cards para as mudanças" after a re-approval changed decisions.
 */
function Preparation({ epic }: { epic: Epic }) {
  const queryClient = useQueryClient();
  const apply = (next: Epic) => queryClient.setQueryData(queryKeys.epic(epic.project_id, epic.id), next);
  const retry = useMutation({ mutationFn: () => api.retryEpicPreparation(epic.project_id, epic.id), onSuccess: apply });
  const generate = useMutation({ mutationFn: () => api.generateEpicCards(epic.project_id, epic.id), onSuccess: apply });
  const active = !epic.archived_at;
  const changesPending =
    epic.status === 'executing' &&
    epic.approved_revision !== null &&
    (epic.cards_generated_revision ?? 0) < epic.approved_revision;

  if (epic.status === 'preparing') {
    return (
      <Section aria-label="Preparação do épico">
        <strong>Preparando</strong>
        <Steps>
          {preparationSteps(epic).map((step) => (
            <li key={step.label} data-state={step.state} aria-current={step.state === 'current' ? 'step' : undefined}>
              <StepIcon state={step.state} /> {step.label}
            </li>
          ))}
        </Steps>
        {epic.job_state === 'queued' && <Muted>Aguardando vaga ou o runner de quem aprovou o épico…</Muted>}
        {epic.job_state === 'waiting_clone' && <Muted>Aguardando o clone do projeto…</Muted>}
        <EpicJobLog epicId={epic.id} />
      </Section>
    );
  }
  if (epic.status === 'prepare_failed') {
    return (
      <Section aria-label="Preparação do épico">
        <strong>Falha na preparação</strong>
        {epic.prepare_error && <ErrorText role="alert">{epic.prepare_error}</ErrorText>}
        {active && (
          <Row>
            <Button type="button" onClick={() => retry.mutate()} disabled={retry.isPending}>
              <RotateCcw size={14} aria-hidden /> Tentar de novo
            </Button>
          </Row>
        )}
        {retry.error && <ErrorText role="alert">{errorMessage(retry.error)}</ErrorText>}
        <EpicJobLog epicId={epic.id} />
      </Section>
    );
  }
  if (changesPending && active) {
    return (
      <Section aria-label="Cards das mudanças">
        <Muted>A aprovação mais recente mudou decisões que ainda não viraram cards.</Muted>
        <Row>
          <Button type="button" onClick={() => generate.mutate()} disabled={generate.isPending}>
            <Sparkles size={14} aria-hidden /> Gerar cards para as mudanças
          </Button>
        </Row>
        {generate.error && <ErrorText role="alert">{errorMessage(generate.error)}</ErrorText>}
      </Section>
    );
  }
  return null;
}

/**
 * Progress of the epic's cards: done over total and the active ones per board column. The cards themselves are
 * followed on the Kanban, filtered by the epic (no columns are copied here, SC-004).
 */
export function TasksTab({ epic }: { epic: Epic }) {
  const progress = useQuery({
    queryKey: queryKeys.epicProgress(epic.project_id, epic.id),
    queryFn: () => api.getEpicProgress(epic.project_id, epic.id),
  });
  const boards = useBoards(epic.project_id);
  // The boards holding the epic's cards, else its target board, else the default one.
  const boardIds = [...new Set(epic.cards.map((c) => c.board_id))];
  if (boardIds.length === 0) boardIds.push(epic.target_board_id ?? boards.data?.find((b) => b.is_default)?.id ?? '');
  const linked = (boards.data ?? []).filter((b) => boardIds.includes(b.id));

  if (progress.error) return <ErrorText>{errorMessage(progress.error)}</ErrorText>;
  const data = progress.data;
  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Preparation epic={epic} />
      <Row>
        <strong>Progresso</strong>
        {data ? <EpicProgressBar done={data.done} total={data.total} /> : <Muted>Carregando…</Muted>}
      </Row>
      {data && data.by_column.length > 0 && (
        <Table aria-label="Cards por coluna">
          <thead>
            <tr>
              <th>Quadro</th>
              <th>Coluna</th>
              <th>Cards</th>
            </tr>
          </thead>
          <tbody>
            {data.by_column.map((item) => (
              <tr key={`${item.board_id}-${item.column}`}>
                <td>{item.board_name}</td>
                <td>{item.column_name}</td>
                <td>{item.count}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {data && data.total === 0 && (
        <Muted>Os cards deste épico aparecem aqui assim que forem criados no Kanban, vinculados ao épico.</Muted>
      )}
      <Row>
        {linked.map((board) => (
          <BoardLink key={board.id} to={epicBoardPath(epic.project_id, epic.id, board.is_default ? null : board.prefix)}>
            <KanbanSquare size={14} aria-hidden /> Abrir no Kanban{linked.length > 1 ? ` (${board.name})` : ''}
          </BoardLink>
        ))}
      </Row>
    </Panel>
  );
}
