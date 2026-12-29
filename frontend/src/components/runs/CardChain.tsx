import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, RotateCcw, Square } from 'lucide-react';
import { queryKeyPrefixes, queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import type { CardStatus, ChainStep, ChainStepStatus } from '../../types/api';
import { AgentEditLink } from '../agents/AgentEditLink';
import { CanWriteBadge } from '../agents/AgentCatalog';
import { formatManifestSummary } from '../agents/contextManifest';
import { Button, ErrorText, InsetCard, Muted, Notice, PlainList, Row } from '../ui';
import { RUN_STATUS_LABELS, Status } from './AgentRunList';

const CHAIN_STATUS_LABELS: Record<ChainStepStatus, string> = { ...RUN_STATUS_LABELS, not_run: 'Não executado' };
const ISOLATED_QUEUE_STATUSES: CardStatus[] = ['queued', 'waiting_slot', 'waiting_clone'];

type StepAction = { kind: 'run' | 'restart' | 'stop'; step: ChainStep };

/** Agents of the card's column with their latest status; stop the running agent, run one agent alone (Play) or
 * restart the chain from a succeeded/failed agent (feature 016, epic 76be5000). Which action each agent allows
 * comes from the server; restart is only shown for success/failed steps even when the API accepts cancelled ones
 * (D12). Play and restart never appear together. */
export function CardChain({ cardId, projectId, readOnly = false }: { cardId: string; projectId: string; readOnly?: boolean }) {
  const queryClient = useQueryClient();
  const chain = useQuery({ queryKey: queryKeys.cardChain(cardId), queryFn: () => api.getCardChain(cardId) });
  const action = useMutation({
    mutationFn: ({ kind, step }: StepAction) => {
      if (kind === 'run') return api.runCardStep(cardId, step.step_index, step.agent_id);
      return kind === 'restart'
        ? api.restartCardStep(cardId, step.step_index, step.agent_id)
        : api.stopCardStep(cardId, step.step_index, step.agent_id);
    },
    onSuccess: (card) => void queryClient.invalidateQueries({ queryKey: queryKeyPrefixes.board(card.project_id) }),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: queryKeys.cardChain(cardId) }),
  });

  if (chain.error) return <ErrorText role="alert">{errorMessage(chain.error)}</ErrorText>;
  const data = chain.data;
  if (!data?.steps.length) return null;
  const resumeAt = data.card_status === 'queued' && data.resume_step_index !== null ? data.steps[data.resume_step_index] : undefined;
  const isolatedStepIndex =
    data.isolated_step_index !== null && ISOLATED_QUEUE_STATUSES.includes(data.card_status)
      ? data.isolated_step_index
      : null;

  return (
    <section aria-label="Cadeia de agentes">
      <PlainList as="ol" $gap={1} aria-label="Agentes da coluna">
        {data.steps.map((step) => {
          const ranVersion = step.latest_run?.agent_snapshot.version;
          return (
            <InsetCard
              as="li"
              key={step.step_index}
              $padding={1}
              $radius="sm"
              data-testid={`chain-step-${step.step_index}`}
            >
              <Row $justify="space-between" $gap={2}>
                <Row $gap={2} $minWidth={0}>
                  <strong>
                    {step.step_index + 1}.{' '}
                    <AgentEditLink variant="inline" projectId={projectId} agentId={step.agent_id} name={step.agent.name} />
                  </strong>
                  <Muted>v{step.agent_version}</Muted>
                  {ranVersion !== undefined && ranVersion !== step.agent_version && (
                    <Muted title="O próximo reinício usará a versão atual">última execução: v{ranVersion}</Muted>
                  )}
                  {step.agent.can_write && <CanWriteBadge />}
                  <Status $status={step.status} data-status={step.status}>
                    {CHAIN_STATUS_LABELS[step.status]}
                  </Status>
                </Row>
                {!readOnly &&
                  (step.can_stop ? (
                    <Button
                      $variant="danger"
                      $size="sm"
                      aria-label="Parar agente"
                      title="Parar agente"
                      disabled={action.isPending}
                      onClick={() => action.mutate({ kind: 'stop', step })}
                    >
                      <Square size={13} />
                    </Button>
                  ) : step.can_run ? (
                    <Button
                      $variant="ghost"
                      $size="sm"
                      aria-label="Executar agente"
                      title="Executar agente"
                      disabled={action.isPending}
                      onClick={() => action.mutate({ kind: 'run', step })}
                    >
                      <Play size={13} />
                    </Button>
                  ) : (step.status === 'success' || step.status === 'failed') && step.can_restart ? (
                    <Button
                      $variant="ghost"
                      $size="sm"
                      aria-label="Reiniciar agente"
                      title="Reiniciar agente"
                      disabled={action.isPending}
                      onClick={() => action.mutate({ kind: 'restart', step })}
                    >
                      <RotateCcw size={13} />
                    </Button>
                  ) : null)}
              </Row>
              <Muted>{formatManifestSummary(step.agent.context_manifest)}</Muted>
              {step.warnings?.map((warning) => (
                <Notice key={warning.message} $tone="warning">
                  {warning.message}
                </Notice>
              ))}
            </InsetCard>
          );
        })}
      </PlainList>
      {resumeAt && <Muted>Na fila: retoma a partir de {resumeAt.agent.name} quando o runner conectar.</Muted>}
      {isolatedStepIndex !== null && (
        <Muted>O agente {isolatedStepIndex + 1} executa quando o runner conectar</Muted>
      )}
      {action.error && <ErrorText role="alert">{dispatchErrorMessage(action.error)}</ErrorText>}
    </section>
  );
}
