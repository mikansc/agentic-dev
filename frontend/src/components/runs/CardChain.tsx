import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link2, RotateCcw, Square } from 'lucide-react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { ChainStep, ChainStepStatus } from '../../types/api';
import { CanWriteBadge } from '../agents/AgentCatalog';
import { RUN_STATUS_LABELS, Status } from './AgentRunList';

const CHAIN_STATUS_LABELS: Record<ChainStepStatus, string> = { ...RUN_STATUS_LABELS, not_run: 'Não executado' };

const Steps = styled.ol`
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

const Step = styled.li`
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: ${({ theme }) => theme.space(2)};
  min-height: 30px;
  padding: 2px 4px 2px 10px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
`;

const IconButton = styled(Button)`
  padding: 4px 6px;
`;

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
      <Steps aria-label="Agentes da coluna">
        {data.steps.map((step) => {
          const ranVersion = step.latest_run?.agent_snapshot.version;
          return (
            <Step key={step.step_index} data-testid={`chain-step-${step.step_index}`}>
              <Row $gap={2}>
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
                <IconButton
                  $variant="danger"
                  aria-label="Parar agente"
                  title="Parar agente"
                  disabled={action.isPending}
                  onClick={() => action.mutate({ kind: 'stop', step })}
                >
                  <Square size={13} />
                </IconButton>
              ) : step.can_restart ? (
                <IconButton
                  aria-label="Reiniciar agente"
                  title="Reiniciar agente"
                  disabled={action.isPending}
                  onClick={() => action.mutate({ kind: 'restart', step })}
                >
                  <RotateCcw size={13} />
                </IconButton>
              ) : null}
            </Step>
          );
        })}
      </Steps>
      {resumeAt && <Muted>Na fila: retoma a partir de {resumeAt.agent.name} quando o runner conectar.</Muted>}
      {action.error && <ErrorText role="alert">{errorMessage(action.error)}</ErrorText>}
    </section>
  );
}
