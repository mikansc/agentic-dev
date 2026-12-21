import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Circle, KanbanSquare, Loader2, RotateCcw, Sparkles } from 'lucide-react';
import { epicLogKey, useLiveLogs } from '../../hooks/logStore';
import { useBoards } from '../../hooks/useBoards';
import { queryKeys } from '../../hooks/useWebSocket';
import { epicBoardPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import {
  Button,
  ErrorText,
  IconLink,
  Muted,
  Panel,
  PlainList,
  Row,
  Stack,
  Table,
  TableContainer,
  Td,
  Text,
  Th,
} from '../ui';
import type { Epic, EpicJobAction } from '../../types/api';
import { Terminal } from '../terminal/Terminal';
import { EpicProgressBar } from './EpicsView';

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
      <Stack as="section" $gap={2} aria-label="Preparação do épico">
        <Text $weight={700}>Preparando</Text>
        <PlainList as="ol" $gap={1}>
          {preparationSteps(epic).map((step) => (
            <Row
              as="li"
              $gap={2}
              key={step.label}
              data-state={step.state}
              aria-current={step.state === 'current' ? 'step' : undefined}
            >
              <StepIcon state={step.state} />{' '}
              <Text
                $tone={step.state === 'current' ? 'default' : 'muted'}
                $weight={step.state === 'current' ? 600 : undefined}
              >
                {step.label}
              </Text>
            </Row>
          ))}
        </PlainList>
        {epic.job_state === 'queued' && <Muted>Aguardando vaga ou o runner de quem aprovou o épico…</Muted>}
        {epic.job_state === 'waiting_clone' && <Muted>Aguardando o clone do projeto…</Muted>}
        <EpicJobLog epicId={epic.id} />
      </Stack>
    );
  }
  if (epic.status === 'prepare_failed') {
    return (
      <Stack as="section" $gap={2} aria-label="Preparação do épico">
        <Text $weight={700}>Falha na preparação</Text>
        {epic.prepare_error && <ErrorText role="alert">{epic.prepare_error}</ErrorText>}
        {active && (
          <Row>
            <Button type="button" onClick={() => retry.mutate()} disabled={retry.isPending}>
              <RotateCcw size={14} aria-hidden /> Tentar de novo
            </Button>
          </Row>
        )}
        {retry.error && <ErrorText role="alert">{dispatchErrorMessage(retry.error)}</ErrorText>}
        <EpicJobLog epicId={epic.id} />
      </Stack>
    );
  }
  if (changesPending && active) {
    return (
      <Stack as="section" $gap={2} aria-label="Cards das mudanças">
        <Muted>A aprovação mais recente mudou decisões que ainda não viraram cards.</Muted>
        <Row>
          <Button type="button" onClick={() => generate.mutate()} disabled={generate.isPending}>
            <Sparkles size={14} aria-hidden /> Gerar cards para as mudanças
          </Button>
        </Row>
        {generate.error && <ErrorText role="alert">{dispatchErrorMessage(generate.error)}</ErrorText>}
      </Stack>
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
    <Panel $gap={4}>
      <Preparation epic={epic} />
      <Row>
        <Text $weight={700}>Progresso</Text>
        {data ? <EpicProgressBar done={data.done} total={data.total} /> : <Muted>Carregando…</Muted>}
      </Row>
      {data && data.by_column.length > 0 && (
        <TableContainer>
          <Table aria-label="Cards por coluna">
            <thead>
              <tr>
                <Th>Quadro</Th>
                <Th>Coluna</Th>
                <Th>Cards</Th>
              </tr>
            </thead>
            <tbody>
              {data.by_column.map((item) => (
                <tr key={`${item.board_id}-${item.column}`}>
                  <Td>{item.board_name}</Td>
                  <Td>{item.column_name}</Td>
                  <Td $numeric>{item.count}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </TableContainer>
      )}
      {data && data.total === 0 && (
        <Muted>Os cards deste épico aparecem aqui assim que forem criados no Kanban, vinculados ao épico.</Muted>
      )}
      <Row>
        {linked.map((board) => (
          <IconLink
            key={board.id}
            to={epicBoardPath(epic.project_id, epic.id, board.is_default ? null : board.prefix)}
          >
            <KanbanSquare size={14} aria-hidden /> Abrir no Kanban{linked.length > 1 ? ` (${board.name})` : ''}
          </IconLink>
        ))}
      </Row>
    </Panel>
  );
}
