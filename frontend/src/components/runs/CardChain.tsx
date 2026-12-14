import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link2, RotateCcw, Square } from 'lucide-react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { ChainStep, ChainStepStatus } from '../../types/api';
import { CanWriteBadge } from '../agents/AgentCatalog';
import { Button, ErrorText, InsetCard, Muted, PlainList, Row } from '../ui';
import { RUN_STATUS_LABELS, Status } from './AgentRunList';

const CHAIN_STATUS_LABELS: Record<ChainStepStatus, string> = { ...RUN_STATUS_LABELS, not_run: 'Não executado' };

type StepAction = { kind: 'restart' | 'stop'; step: ChainStep };

/** Agents of the card's column with their latest status; restart a stopped/failed agent or stop the running one
 * (feature 016). Which action each agent allows comes from the server. */
export function CardChain({ cardId }: { cardId: string }) {
  const queryClient = useQueryClient();
  const chain = useQuery({ queryKey: queryKeys.cardChain(cardId), queryFn: () => api.getCardChain(cardId) });
  const action = useMutation({
    mutationFn: ({ kind, step }: StepAction) =>
      kind === 'restart'
        ? api.restartCardStep(cardId, step.step_index, step.agent_id)
        : api.stopCardStep(cardId, step.step_index, step.agent_id),
    onSuccess: (card) => void queryClient.invalidateQueries({ queryKey: ['board', card.project_id] }),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: queryKeys.cardChain(cardId) }),
  });

  if (chain.error) return <ErrorText>{errorMessage(chain.error)}</ErrorText>;
  const data = chain.data;
  if (!data?.steps.length) return null;
  const resumeAt = data.card_status === 'queued' && data.resume_step_index !== null ? data.steps[data.resume_step_index] : undefined;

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
                  {step.chain_previous && (
                    <span title="Recebe a resposta do agente anterior">
                      <Link2 size={12} aria-hidden />
                    </span>
                  )}
                  <strong>
                    {step.step_index + 1}. {step.agent.name}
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
                {step.can_stop ? (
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
                ) : step.can_restart ? (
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
                ) : null}
              </Row>
            </InsetCard>
          );
        })}
      </PlainList>
      {resumeAt && <Muted>Na fila: retoma a partir de {resumeAt.agent.name} quando o runner conectar.</Muted>}
      {action.error && <ErrorText role="alert">{errorMessage(action.error)}</ErrorText>}
    </section>
  );
}
