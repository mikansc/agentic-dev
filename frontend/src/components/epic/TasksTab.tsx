import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Circle, ExternalLink, KanbanSquare, Loader2, RotateCcw, Sparkles, XCircle } from 'lucide-react';
import { epicLogKey, useLiveLogs } from '../../hooks/logStore';
import { useBoards } from '../../hooks/useBoards';
import { queryKeys } from '../../hooks/useWebSocket';
import { epicBoardPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import { FallbackNotice, PrimaryAttemptSection } from '../runs/FallbackPresentation';
import {
  Button,
  ErrorText,
  IconLink,
  Muted,
  Notice,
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
import type { Epic, EpicJobAction, EpicRepository, RepositoryPrepareStatus } from '../../types/api';
import { Terminal } from '../terminal/Terminal';
import { EpicProgressBar } from './EpicsView';
import { featurePrLabel } from './EpicHeader';

type StepState = 'done' | 'current' | 'todo' | 'failed';

const STEP_STATE: Record<RepositoryPrepareStatus, StepState> = {
  pending: 'todo',
  running: 'current',
  done: 'done',
  failed: 'failed',
};

/** One step per affected repository, in their order, then the card generation when it is due (D12). */
function repositorySteps(epic: Epic): { key: string; label: string; state: StepState }[] {
  const generating = epic.job_action === 'generate_cards';
  const steps = epic.repositories.map((repo) => {
    // A queued job is the current step even before a runner takes it.
    const queued = repo.status === 'pending' && epic.job_repository_id === repo.repository_id;
    const actionLabel = epic.write_adrs
      ? repo.action === 'update_adrs'
        ? 'atualizando ADRs'
        : 'criando branch e ADRs'
      : repo.action === 'update_adrs'
        ? 'atualizando comentário de ADRs no PR'
        : 'criando branch e comentário de ADRs no PR';
    return {
      key: repo.repository_id,
      label: `${repo.label}: ${actionLabel}`,
      state: queued ? 'current' : STEP_STATE[repo.status ?? 'pending'],
    };
  });
  if (generating || epic.cards_generated_revision === null) {
    steps.push({ key: 'cards', label: 'Gerando cards', state: generating ? 'current' : 'todo' });
  }
  return steps;
}

/** The preparation steps and where the epic is: ADRs first (branch on the first approval), then the cards. */
function preparationSteps(epic: Epic): { key: string; label: string; state: StepState }[] {
  if (epic.repositories.length > 0) return repositorySteps(epic);
  const action: EpicJobAction | null = epic.job_action;
  const updateLabel = epic.write_adrs ? 'Atualizando ADRs' : 'Atualizando comentário de ADRs no PR';
  const branchLabel = epic.write_adrs ? 'Criando branch e ADRs' : 'Criando branch e comentário de ADRs no PR';
  if (action === 'update_adrs') return [{ key: 'adrs', label: updateLabel, state: 'current' }];
  const generating = action === 'generate_cards';
  return [
    { key: 'branch', label: branchLabel, state: generating ? 'done' : 'current' },
    { key: 'cards', label: 'Gerando cards', state: generating ? 'current' : 'todo' },
  ];
}

function StepIcon({ state }: { state: StepState }) {
  if (state === 'done') return <Check size={14} aria-hidden />;
  if (state === 'current') return <Loader2 size={14} aria-hidden />;
  if (state === 'failed') return <XCircle size={14} aria-hidden />;
  return <Circle size={14} aria-hidden />;
}

function StepList({ steps }: { steps: { key: string; label: string; state: StepState }[] }) {
  return (
    <PlainList as="ol" $gap={1}>
      {steps.map((step) => (
        <Row
          as="li"
          $gap={2}
          key={step.key}
          data-state={step.state}
          aria-current={step.state === 'current' ? 'step' : undefined}
        >
          <StepIcon state={step.state} />{' '}
          <Text
            $tone={step.state === 'failed' ? 'danger' : step.state === 'current' ? 'default' : 'muted'}
            $weight={step.state === 'current' ? 600 : undefined}
          >
            {step.label}
          </Text>
        </Row>
      ))}
    </PlainList>
  );
}

/** The repository the job waits for, named in the waiting messages (D21). */
function jobRepository(epic: Epic): EpicRepository | undefined {
  return epic.repositories.find((repo) => repo.repository_id === epic.job_repository_id);
}

/** The feature PR of each prepared repository, with its state (D13). */
function FeaturePrs({ epic }: { epic: Epic }) {
  const withPr = epic.repositories.filter((repo) => repo.feature_pr_url);
  if (withPr.length === 0) return null;
  return (
    <Stack as="section" $gap={1} aria-label="PRs de feature">
      <Text $weight={700}>PRs de feature</Text>
      <PlainList $gap={1}>
        {withPr.map((repo) => (
          <li key={repo.repository_id}>
            <IconLink href={repo.feature_pr_url ?? undefined} external>
              <ExternalLink size={13} aria-hidden /> {repo.label}: {featurePrLabel(epic, repo.feature_pr_state)}
            </IconLink>
          </li>
        ))}
      </PlainList>
    </Stack>
  );
}

/** The epic job's live output (EPIC_LOG); not stored, so it starts empty after a reload. */
function EpicJobLog({ epicId }: { epicId: string }) {
  const lines = useLiveLogs(epicLogKey(epicId));
  return <Terminal lines={lines} emptyText="Os logs do job aparecem aqui enquanto ele roda." />;
}

/**
 * Persistent notice of the epic's most recent card generation when it fell back to another model (epic 3d2a411e,
 * D7): the notice, plus the primary attempt (consumption, original error and logs on demand). It only follows
 * the latest run, so a newer generation without fallback makes it disappear.
 */
function CardGenerationFallback({ epic }: { epic: Epic }) {
  const run = useQuery({
    queryKey: queryKeys.epicCardGenerationRun(epic.project_id, epic.id),
    queryFn: () => api.getEpicCardGenerationRun(epic.project_id, epic.id),
  });
  const fallback = run.data?.fallback;
  if (!run.data || !fallback) return null;
  const runId = run.data.id;
  return (
    <Stack as="section" $gap={2} aria-label="Fallback na geração de cards">
      <FallbackNotice fallback={fallback} />
      <PrimaryAttemptSection
        fallback={fallback}
        showUsage
        projectId={epic.project_id}
        logs={{
          queryKey: queryKeys.epicRunFallbackLogs(epic.project_id, epic.id, runId),
          load: () => api.getEpicRunFallbackLogs(epic.project_id, epic.id, runId),
        }}
      />
    </Stack>
  );
}

/** Why the epic's jobs wait: an open complement round or new decisions nobody confirmed yet (AD-507, RF-11). */
export function complementBlockReason(epic: Epic): string | null {
  if (epic.complement_open) return 'Há uma rodada técnica complementar aberta; feche ou cancele a rodada para continuar.';
  if (epic.pending_confirmation) return 'Há decisões novas aguardando confirmação; confirme as novidades para continuar.';
  return null;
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
  const blocked = complementBlockReason(epic);
  const changesPending =
    epic.status === 'executing' &&
    epic.approved_revision !== null &&
    (epic.cards_generated_revision ?? 0) < epic.approved_revision;

  if (epic.status === 'preparing') {
    const waitingFor = jobRepository(epic);
    return (
      <Stack as="section" $gap={2} aria-label="Preparação do épico">
        <Text $weight={700}>Preparando</Text>
        <StepList steps={preparationSteps(epic)} />
        {epic.job_state === 'queued' && <Muted>Aguardando vaga ou o runner de quem aprovou o épico…</Muted>}
        {epic.job_state === 'waiting_clone' && (
          <Muted>{waitingFor ? `Aguardando o clone de ${waitingFor.label}…` : 'Aguardando o clone do projeto…'}</Muted>
        )}
        <EpicJobLog epicId={epic.id} />
      </Stack>
    );
  }
  if (epic.status === 'prepare_failed') {
    return (
      <Stack as="section" $gap={2} aria-label="Preparação do épico">
        <Text $weight={700}>Falha na preparação</Text>
        {epic.repositories.length > 0 && <StepList steps={repositorySteps(epic)} />}
        {epic.prepare_error && <ErrorText role="alert">{epic.prepare_error}</ErrorText>}
        {epic.repositories.some((repo) => repo.status === 'done') && (
          <Muted>Os repositórios concluídos não são preparados de novo.</Muted>
        )}
        {active && (
          <Row>
            <Button
              type="button"
              onClick={() => retry.mutate()}
              disabled={retry.isPending || blocked !== null}
              title={blocked ?? undefined}
            >
              <RotateCcw size={14} aria-hidden /> Tentar de novo
            </Button>
          </Row>
        )}
        {active && blocked && <Muted data-testid="complement-block-reason">{blocked}</Muted>}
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
          <Button
            type="button"
            onClick={() => generate.mutate()}
            disabled={generate.isPending || blocked !== null}
            title={blocked ?? undefined}
          >
            <Sparkles size={14} aria-hidden /> Gerar cards para as mudanças
          </Button>
        </Row>
        {blocked && <Muted data-testid="complement-block-reason">{blocked}</Muted>}
        {generate.error && <ErrorText role="alert">{dispatchErrorMessage(generate.error)}</ErrorText>}
      </Stack>
    );
  }
  return null;
}

/**
 * Warning notices and live progress for the single PR ADR comment (`write_adrs === false`, D6, D19, D20).
 * Kept separate from `Preparation` because a comment failure never blocks or changes `epic.status`.
 */
function AdrCommentPanel({ epic }: { epic: Epic }) {
  const queryClient = useQueryClient();
  const apply = (next: Epic) => queryClient.setQueryData(queryKeys.epic(epic.project_id, epic.id), next);
  const publish = useMutation({
    mutationFn: (repositoryId: string) => api.publishEpicAdrComment(epic.project_id, epic.id, repositoryId),
    onSuccess: apply,
  });

  const failedRepos = epic.write_adrs
    ? []
    : epic.repositories.filter((repo) => repo.adr_comment_status === 'failed');
  const publishing = epic.job_action === 'comment_adrs';
  const blocked = complementBlockReason(epic);

  if (failedRepos.length === 0 && !publishing) return null;

  const waitingFor = jobRepository(epic);
  const canPublish =
    !epic.archived_at &&
    (epic.status === 'executing' || epic.status === 'prepare_failed') &&
    epic.job_action === null &&
    !publish.isPending &&
    blocked === null;

  return (
    <Stack as="section" $gap={2} aria-label="Comentário de ADRs no PR">
      {publishing && (
        <Stack $gap={2}>
          <Text $weight={700}>
            {waitingFor
              ? `Publicando comentário de ADRs em ${waitingFor.label}`
              : 'Publicando comentário de ADRs'}
          </Text>
          {epic.job_state === 'queued' && (
            <Muted>Aguardando vaga ou o runner para publicar o comentário de ADRs…</Muted>
          )}
          {epic.job_state === 'waiting_clone' && (
            <Muted>
              {waitingFor
                ? `Aguardando o clone de ${waitingFor.label}…`
                : 'Aguardando o clone do projeto…'}
            </Muted>
          )}
          {epic.job_state === 'running' && (
            <Muted>
              {waitingFor
                ? `Atualizando o comentário único de ADRs no PR de ${waitingFor.label}…`
                : 'Atualizando o comentário único de ADRs no PR…'}
            </Muted>
          )}
          <EpicJobLog epicId={epic.id} />
        </Stack>
      )}
      {failedRepos.map((repo) => {
        const disabled = !canPublish || !repo.has_branch || !repo.feature_pr_url || repo.adr_count === 0;
        return (
          <Notice
            key={repo.repository_id}
            $tone="warning"
            role="alert"
            action={
              <Button
                type="button"
                $size="sm"
                disabled={disabled}
                title={blocked ?? undefined}
                onClick={() => publish.mutate(repo.repository_id)}
              >
                <RotateCcw size={13} aria-hidden /> Publicar de novo
              </Button>
            }
          >
            <Stack $gap={1}>
              <Text $weight={600}>Não foi possível publicar o comentário de ADRs em {repo.label}.</Text>
              {repo.adr_comment_error && <Text>{repo.adr_comment_error}</Text>}
              <Muted>
                As ADRs continuam disponíveis em <strong>Ver ADR</strong>.
              </Muted>
              {blocked && <Muted data-testid="complement-block-reason">{blocked}</Muted>}
            </Stack>
          </Notice>
        );
      })}
      {publish.error && <ErrorText role="alert">{dispatchErrorMessage(publish.error)}</ErrorText>}
    </Stack>
  );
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

  if (progress.error) return <ErrorText role="alert">{errorMessage(progress.error)}</ErrorText>;
  const data = progress.data;
  return (
    <Panel $gap={4}>
      <Preparation epic={epic} />
      <CardGenerationFallback epic={epic} />
      <AdrCommentPanel epic={epic} />
      <FeaturePrs epic={epic} />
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
      {data && data.by_repository.length > 0 && (
        <TableContainer>
          <Table aria-label="Cards por repositório">
            <thead>
              <tr>
                <Th>Repositório</Th>
                <Th>Concluídos</Th>
                <Th>Cards</Th>
              </tr>
            </thead>
            <tbody>
              {data.by_repository.map((item) => (
                <tr key={item.repository_id}>
                  <Td>{item.label}</Td>
                  <Td $numeric>{item.done}</Td>
                  <Td $numeric>{item.total}</Td>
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
