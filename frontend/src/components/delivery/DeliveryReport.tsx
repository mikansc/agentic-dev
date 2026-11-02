import { useQuery } from '@tanstack/react-query';
import { Printer } from 'lucide-react';
import { useState } from 'react';
import styled, { createGlobalStyle } from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import {
  columnLabel,
  type DeliveryReport as Report,
  type RunResult,
  type StageReport,
} from '../../types/api';
import { StatusBadge } from '../kanban/StatusBadge';
import { RUN_STATUS_LABELS, WARNING_TEXT } from '../runs/AgentRunList';
import { DeliveryActions } from './DeliveryActions';
import { authorLabel } from '../../services/authorship';

/** Outputs longer than this start collapsed (expanded when printing). */
export const COLLAPSE_LINES = 40;

const STAGE_STATUS: Record<StageReport['status'], string> = {
  draft: 'Rascunho',
  waiting_slot: 'Aguardando vaga',
  running: 'Em execução',
  approved: 'Aprovada',
  failed: 'Falhou',
  not_started: 'Não iniciada',
};

const ACTION_LABELS = { archive: 'Arquivada', unarchive: 'Desarquivada' } as const;

// Prints only the report, in black on white, with every output expanded (FR-016).
const PrintStyles = createGlobalStyle`
  @media print {
    body { background: #fff; color: #000; }
    body * { visibility: hidden; }
    [data-print-root], [data-print-root] * { visibility: visible; }
    [data-print-root] { position: absolute; inset: 0 auto auto 0; width: 100%; border: none; background: #fff; }
    [data-print-root] pre { max-height: none !important; color: #000; background: #f4f4f4; }
    [data-no-print] { display: none !important; }
  }
`;

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  h3 { margin: 0; font-size: 15px; }
  h4 { margin: 0; font-size: 13px; }
`;

const Facts = styled.dl`
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 4px 16px;
  margin: 0;
  dt { color: ${({ theme }) => theme.colors.textMuted}; font-size: 12px; }
  dd { margin: 0; }
`;

const Pre = styled.pre<{ $collapsed: boolean }>`
  margin: 0;
  padding: 8px 10px;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
  background: ${({ theme }) => theme.colors.bg};
  border-radius: ${({ theme }) => theme.radii.sm};
  max-height: ${({ $collapsed }) => ($collapsed ? '20em' : 'none')};
  overflow: hidden;
`;

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid ${({ theme }) => theme.colors.border}; }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
`;

const Item = styled.article`
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 0;
  border-top: 1px solid ${({ theme }) => theme.colors.border};
`;

function formatDate(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—';
}

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.floor(seconds / 60);
  return minutes < 60 ? `${minutes} min ${Math.round(seconds % 60)} s` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** Phase and column names come with the report, as they were when it was taken (the project's phases and
 * the board's columns may have changed). Older reports only have the column key. */
function targetLabel({ scope, target, target_name }: { scope: string; target: string; target_name: string }): string {
  if (scope === 'phase') return target_name || target;
  return target_name && target_name !== target ? target_name : columnLabel(target);
}

/** A long text, collapsed beyond COLLAPSE_LINES lines until the reader asks for all of it. */
function LongText({ text, label }: { text: string; label: string }) {
  const long = text.split('\n').length > COLLAPSE_LINES;
  const [expanded, setExpanded] = useState(false);
  return (
    <>
      <Pre aria-label={label} $collapsed={long && !expanded}>
        {text}
      </Pre>
      {long && !expanded && (
        <Button $variant="ghost" data-no-print onClick={() => setExpanded(true)}>
          Mostrar tudo
        </Button>
      )}
    </>
  );
}

function RunResults({ runs }: { runs: RunResult[] }) {
  if (runs.length === 0) return <Muted>Nenhuma execução.</Muted>;
  return (
    <>
      {runs.map((run) => (
        <Item key={`${run.target}-${run.agent_id ?? run.agent_name}`} aria-label={`Última execução de ${run.agent_name}`}>
          <Row>
            <strong>{run.agent_name}</strong>
            <Muted>
              {targetLabel(run)} · {RUN_STATUS_LABELS[run.status]} · {formatDate(run.finished_at ?? run.started_at)}
            </Muted>
          </Row>
          {run.output && <LongText text={run.output} label={`Resposta de ${run.agent_name}`} />}
          {run.error && <ErrorText>{run.error}</ErrorText>}
          {run.warnings.map((w, i) => (
            <Muted key={i}>
              {WARNING_TEXT[w.code] ?? w.code} {w.detail && `(${w.detail})`}
            </Muted>
          ))}
          {run.skills_called.length > 0 && <Muted>Skills chamadas: {run.skills_called.join(', ')}</Muted>}
        </Item>
      ))}
    </>
  );
}

export function ReportView({ report }: { report: Report }) {
  const { delivery, archive } = report;
  return (
    <Panel data-print-root style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <PrintStyles />
      <Row $justify="space-between" style={{ alignItems: 'flex-start' }}>
        <div>
          <h2 style={{ margin: 0 }}>{delivery.title}</h2>
          {delivery.objective && <Muted>{delivery.objective}</Muted>}
        </div>
        <Row data-no-print>
          <Button onClick={() => window.print()}>
            <Printer size={14} /> Imprimir
          </Button>
          <DeliveryActions delivery={delivery} />
        </Row>
      </Row>

      <Facts>
        <dt>Projeto</dt>
        <dd>{report.project.name}</dd>
        <dt>Fase</dt>
        <dd>{archive?.phase_name ?? delivery.phase_name}</dd>
        <dt>Criada em</dt>
        <dd>{formatDate(delivery.created_at)}</dd>
        <dt>Arquivada em</dt>
        <dd>{formatDate(delivery.archived_at)}</dd>
        <dt>Arquivada por</dt>
        <dd>{authorLabel(delivery.archived_by, delivery.archived_by_legacy)}</dd>
        <dt>Motivo</dt>
        <dd>{delivery.archive_reason ?? '—'}</dd>
      </Facts>

      <Section aria-labelledby="report-stages">
        <h3 id="report-stages">Etapas</h3>
        {report.stages.map((stage) => (
          <Item key={stage.phase} aria-label={`Etapa ${stage.name}`}>
            <Row>
              <h4>{stage.name}</h4>
              <Muted>{STAGE_STATUS[stage.status]}</Muted>
            </Row>
            {stage.content && <LongText text={stage.content} label={`Conteúdo de ${stage.name}`} />}
            {stage.status !== 'not_started' && <RunResults runs={stage.latest_runs} />}
          </Item>
        ))}
      </Section>

      <Section aria-labelledby="report-summary">
        <h3 id="report-summary">Resumo de execuções</h3>
        {report.run_summary.length === 0 ? (
          <Muted>Nenhuma execução.</Muted>
        ) : (
          <Table aria-labelledby="report-summary">
            <thead>
              <tr>
                <th>Etapa / coluna</th>
                <th>Total</th>
                <th>Sucesso</th>
                <th>Falha</th>
                <th>Canceladas</th>
                <th>Não executadas</th>
                <th>Duração</th>
              </tr>
            </thead>
            <tbody>
              {report.run_summary.map((item) => (
                <tr key={`${item.scope}-${item.target}`}>
                  <td>{targetLabel(item)}</td>
                  <td>{item.total}</td>
                  <td>{item.success}</td>
                  <td>{item.failed}</td>
                  <td>{item.cancelled}</td>
                  <td>{item.skipped}</td>
                  <td>{formatDuration(item.duration_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>

      <Section aria-labelledby="report-cards">
        <h3 id="report-cards">Tarefas</h3>
        {report.cards.length === 0 && <Muted>Nenhuma tarefa.</Muted>}
        {report.cards.map((card) => (
          <Item key={card.id} aria-label={`Tarefa ${card.title}`}>
            <Row>
              <h4>{card.title}</h4>
              <Muted>{card.column_name ?? columnLabel(card.column)}</Muted>
              <StatusBadge status={card.status} />
            </Row>
            {(card.branch_name || card.commit_hash) && (
              <Muted>
                {card.branch_name} {card.commit_hash && `· ${card.commit_hash.slice(0, 7)}`}
              </Muted>
            )}
            <RunResults runs={card.latest_runs} />
          </Item>
        ))}
      </Section>

      {report.archive_history.length > 0 && (
        <Section aria-labelledby="report-history">
          <h3 id="report-history">Histórico de arquivamento</h3>
          <Table aria-labelledby="report-history">
            <tbody>
              {report.archive_history.map((event, i) => (
                <tr key={i}>
                  <td>{ACTION_LABELS[event.action]}</td>
                  <td>{formatDate(event.created_at)}</td>
                  <td>{authorLabel(event.actor, event.actor_legacy)}</td>
                  <td>{event.reason ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Section>
      )}
    </Panel>
  );
}

/** One-page, read-only report of an archived delivery (FR-009 to FR-016). */
export function DeliveryReport({ projectId, deliveryId }: { projectId: string; deliveryId: string }) {
  const report = useQuery({
    queryKey: queryKeys.deliveryReport(projectId, deliveryId),
    queryFn: () => api.getDeliveryReport(projectId, deliveryId),
  });
  if (report.isLoading) return <Muted>Carregando relatório…</Muted>;
  if (report.error || !report.data) return <ErrorText>{errorMessage(report.error)}</ErrorText>;
  return <ReportView report={report.data} />;
}
