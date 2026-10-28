import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ChevronDown, ChevronRight, Link2 } from 'lucide-react';
import { useState } from 'react';
import styled, { keyframes, type DefaultTheme } from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { AgentRun, AgentRunStatus, ChainStepStatus, DeliveryPhase } from '../../types/api';
import { CanWriteBadge } from '../agents/AgentCatalog';

export const RUN_STATUS_LABELS: Record<AgentRunStatus, string> = {
  pending: 'Na fila',
  running: 'Executando',
  success: 'Concluído',
  failed: 'Falhou',
  cancelled: 'Cancelado',
  skipped: 'Não executado',
};

function color(status: ChainStepStatus, theme: DefaultTheme): string {
  switch (status) {
    case 'running':
      return theme.colors.info;
    case 'success':
      return theme.colors.success;
    case 'failed':
      return theme.colors.danger;
    case 'cancelled':
      return theme.colors.warning;
    default:
      return theme.colors.textMuted;
  }
}

const pulse = keyframes`50% { opacity: 0.35; }`;

export const Status = styled.span<{ $status: ChainStepStatus }>`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: ${({ $status, theme }) => color($status, theme)};
  &::before {
    content: '';
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    animation: ${({ $status }) => ($status === 'running' ? pulse : 'none')} 1.2s ease-in-out infinite;
  }
`;

const Jobs = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

const Steps = styled.ol`
  margin: 4px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
`;

const Step = styled.li`
  list-style: none;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
`;

const Answer = styled.pre`
  margin: 0;
  padding: 8px 10px;
  max-height: 360px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.terminalBg};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
`;

const Warning = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.warning};
  svg { flex-shrink: 0; margin-top: 1px; }
`;

export const WARNING_TEXT: Record<string, string> = {
  write_attempt: 'O agente tentou alterar o repositório sem permissão; as alterações foram desfeitas.',
  chain_input_truncated: 'A resposta do passo anterior era longa demais e foi truncada.',
  permission_denied: 'O agente teve ações negadas por falta de permissão.',
};

function Collapsible({ label, children, initiallyOpen = false }: { label: string; children: React.ReactNode; initiallyOpen?: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <div>
      <Button $variant="ghost" type="button" onClick={() => setOpen(!open)} style={{ padding: '2px 0' }} aria-expanded={open}>
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />} {label}
      </Button>
      {open && children}
    </div>
  );
}

function RunStep({ run }: { run: AgentRun }) {
  const { agent_snapshot: agent } = run;
  return (
    <Step data-testid={`run-step-${run.step_index}`}>
      <Row $gap={2}>
        <strong>
          {run.step_index + 1}. {agent.name}
        </strong>
        <Muted>v{agent.version}</Muted>
        {agent.can_write && <CanWriteBadge />}
        <Status $status={run.status} data-status={run.status}>
          {RUN_STATUS_LABELS[run.status]}
        </Status>
      </Row>
      {run.warnings.map((w, i) => (
        <Warning key={i} role="status">
          <AlertTriangle size={13} />
          <span>
            {WARNING_TEXT[w.code] ?? w.code} {w.detail && <Muted>({w.detail})</Muted>}
          </span>
        </Warning>
      ))}
      {run.error && <ErrorText>{run.error}</ErrorText>}
      {run.skills_called.length > 0 && <Muted>Skills chamadas: {run.skills_called.join(', ')}</Muted>}
      {run.chained_input !== null && (
        <Collapsible label="Entrada recebida do passo anterior">
          <Answer>
            <Link2 size={11} /> {run.chained_input || '(vazia)'}
          </Answer>
        </Collapsible>
      )}
      {run.status === 'success' || run.output ? (
        <Collapsible label="Resposta" initiallyOpen>
          <Answer data-testid="run-output">{run.output || '(resposta vazia)'}</Answer>
        </Collapsible>
      ) : null}
    </Step>
  );
}

/** Agent step runs grouped by job (most recent job first), each with its answer, skills and warnings. */
export function AgentRunList({ runs, loading, error }: { runs: AgentRun[] | undefined; loading?: boolean; error?: unknown }) {
  if (error) return <ErrorText>{errorMessage(error)}</ErrorText>;
  if (loading) return <Muted>Carregando execuções…</Muted>;
  if (!runs?.length) return <Muted>Nenhuma execução de agente ainda.</Muted>;

  const jobs = new Map<string, AgentRun[]>();
  for (const run of runs) jobs.set(run.job_id, [...(jobs.get(run.job_id) ?? []), run]);
  const startedAt = (list: AgentRun[]) => list.map((r) => r.started_at).filter(Boolean).sort()[0];
  // The server lists the latest job first; keep that order and sort steps within each job.
  const ordered = [...jobs.values()].map((list) => [...list].sort((a, b) => a.step_index - b.step_index));

  return (
    <Jobs data-testid="agent-runs">
      {ordered.map((list, i) => (
        <section key={list[0]!.job_id} aria-label={i === 0 ? 'Execução mais recente' : 'Execução anterior'}>
          <Muted>
            {i === 0 ? 'Execução mais recente' : 'Execução anterior'}
            {list[0]!.step_index > 0 ? ` · retomada a partir do passo ${list[0]!.step_index + 1}` : ''}
            {startedAt(list) ? ` · ${new Date(startedAt(list)!).toLocaleString()}` : ''}
          </Muted>
          <Steps>
            {list.map((run) => (
              <RunStep key={run.id} run={run} />
            ))}
          </Steps>
        </section>
      ))}
    </Jobs>
  );
}

export function CardRuns({ cardId }: { cardId: string }) {
  const runs = useQuery({ queryKey: queryKeys.cardRuns(cardId), queryFn: () => api.getCardRuns(cardId) });
  return <AgentRunList runs={runs.data} loading={runs.isLoading} error={runs.error} />;
}

export function StageRuns({ projectId, deliveryId, phase }: { projectId: string; deliveryId: string; phase: DeliveryPhase }) {
  const runs = useQuery({
    queryKey: queryKeys.stageRuns(deliveryId, phase),
    queryFn: () => api.getStageRuns(projectId, deliveryId, phase),
  });
  return <AgentRunList runs={runs.data} loading={runs.isLoading} error={runs.error} />;
}
