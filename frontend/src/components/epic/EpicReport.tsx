import { useQuery } from '@tanstack/react-query';
import { Printer } from 'lucide-react';
import { useState } from 'react';
import styled, { createGlobalStyle } from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, CodeBlock, DescriptionList, ErrorText, InlineCode, Muted, PageHeader, Panel, Row, Table, TableContainer, Td, Th } from '../ui';
import { columnLabel, type EpicReport as Report, type RunResult } from '../../types/api';
import { HarnessBadge } from '../agents/AgentCatalog';
import { CopyMarkdownButton } from '../common/CopyMarkdownButton';
import { Markdown } from '../common/Markdown';
import { StatusBadge } from '../kanban/StatusBadge';
import { RUN_STATUS_LABELS, WARNING_TEXT } from '../runs/AgentRunList';
import { EpicActions } from './EpicActions';
import { EPIC_STATUS_LABELS } from './EpicStatusBadge';
import { authorLabel } from '../../services/authorship';

/** Outputs longer than this start collapsed (expanded when printing). */
export const COLLAPSE_LINES = 40;

const ACTION_LABELS = { archive: 'Arquivado', unarchive: 'Desarquivado' } as const;

// Prints only the report, in black on white, with every output expanded (FR-016).
const PrintStyles = createGlobalStyle`
  @media print {
    body { background: #fff; color: #000; }
    body * { visibility: hidden; }
    [data-print-root], [data-print-root] * { visibility: visible; }
    [data-print-root] { position: absolute; inset: 0 auto auto 0; width: 100%; border: none; background: #fff; }
    [data-print-root] pre { max-height: none !important; color: #000; background: #f4f4f4; }
    [data-print-root] [data-table-scroll] { overflow: visible; }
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

const Pre = styled(CodeBlock)<{ $collapsed: boolean }>`
  white-space: pre-wrap;
  word-break: break-word;
  max-height: ${({ $collapsed }) => ($collapsed ? '20em' : 'none')};
  overflow: ${({ $collapsed }) => ($collapsed ? 'hidden' : 'auto')};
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

/** Column names come with the report, as they were when it was taken (the board's columns may have changed).
 * Older reports only have the column key; epic jobs and runs of the former delivery phases keep their target. */
function targetLabel({ scope, target, target_name }: { scope: string; target: string; target_name: string }): string {
  if (scope !== 'column') return target_name || target;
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
            {run.effort != null && <HarnessBadge title="Esforço registrado no snapshot">{run.effort}</HarnessBadge>}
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
  const { epic } = report;
  return (
    <Panel data-print-root $gap={5}>
      <PrintStyles />
      <PageHeader
        title={epic.title}
        description={epic.objective || undefined}
        actions={
          <Row data-no-print>
            <Button onClick={() => window.print()}>
              <Printer size={14} /> Imprimir
            </Button>
            <EpicActions epic={epic} />
          </Row>
        }
      />

      <DescriptionList>
        <dt>Projeto</dt>
        <dd>{report.project.name}</dd>
        <dt>Estado</dt>
        <dd>{EPIC_STATUS_LABELS[epic.status] ?? epic.status}</dd>
        <dt>Criado em</dt>
        <dd>{formatDate(epic.created_at)}</dd>
        <dt>Arquivado em</dt>
        <dd>{formatDate(epic.archived_at)}</dd>
        <dt>Arquivado por</dt>
        <dd>{authorLabel(epic.archived_by, epic.archived_by_legacy)}</dd>
        <dt>Motivo</dt>
        <dd>{epic.archive_reason ?? '—'}</dd>
      </DescriptionList>

      <Section aria-labelledby="report-prd">
        <Row $justify="space-between">
          <h3 id="report-prd">PRD</h3>
          {report.prd && (
            <div data-no-print>
              <CopyMarkdownButton text={report.prd} />
            </div>
          )}
        </Row>
        {report.prd ? <Markdown>{report.prd}</Markdown> : <Muted>Sem PRD.</Muted>}
      </Section>

      <Section aria-labelledby="report-technical">
        <h3 id="report-technical">Épico técnico</h3>
        {report.technical_summary && <Markdown>{report.technical_summary}</Markdown>}
        {report.decisions.map((decision) => (
          <Muted key={decision.key}>
            <strong>{decision.key}</strong> {decision.title} ·{' '}
            {decision.cross_cutting ? 'Transversal' : decision.requirement_refs.join(', ')}
          </Muted>
        ))}
        {!report.technical_summary && report.decisions.length === 0 && <Muted>Sem épico técnico.</Muted>}
      </Section>

      <Section aria-labelledby="report-summary">
        <h3 id="report-summary">Resumo de execuções</h3>
        {report.run_summary.length === 0 ? (
          <Muted>Nenhuma execução.</Muted>
        ) : (
          <TableContainer data-table-scroll>
            <Table aria-labelledby="report-summary">
              <thead>
                <tr>
                  <Th>Coluna / job</Th>
                  <Th>Total</Th>
                  <Th>Sucesso</Th>
                  <Th>Falha</Th>
                  <Th>Canceladas</Th>
                  <Th>Não executadas</Th>
                  <Th>Duração</Th>
                </tr>
              </thead>
              <tbody>
                {report.run_summary.map((item) => (
                  <tr key={`${item.scope}-${item.target}`}>
                    <Td>{targetLabel(item)}</Td>
                    <Td $numeric>{item.total}</Td>
                    <Td $numeric>{item.success}</Td>
                    <Td $numeric>{item.failed}</Td>
                    <Td $numeric>{item.cancelled}</Td>
                    <Td $numeric>{item.skipped}</Td>
                    <Td $numeric>{formatDuration(item.duration_seconds)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </TableContainer>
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
            {(card.requirement_refs?.length || card.decision_keys?.length) ? (
              <Muted>Atende: {[...(card.requirement_refs ?? []), ...(card.decision_keys ?? [])].join(', ')}</Muted>
            ) : null}
            {(card.branch_name || card.commit_hash) && (
              <Muted>
                {card.branch_name && <InlineCode>{card.branch_name}</InlineCode>}{' '}
                {card.commit_hash && (
                  <>
                    · <InlineCode>{card.commit_hash.slice(0, 7)}</InlineCode>
                  </>
                )}
              </Muted>
            )}
            <RunResults runs={card.latest_runs} />
          </Item>
        ))}
      </Section>

      {report.archive_history.length > 0 && (
        <Section aria-labelledby="report-history">
          <h3 id="report-history">Histórico de arquivamento</h3>
          <TableContainer data-table-scroll>
            <Table aria-labelledby="report-history">
              <tbody>
                {report.archive_history.map((event, i) => (
                  <tr key={i}>
                    <Td>{ACTION_LABELS[event.action]}</Td>
                    <Td>{formatDate(event.created_at)}</Td>
                    <Td>{authorLabel(event.actor, event.actor_legacy)}</Td>
                    <Td>{event.reason ?? '—'}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </TableContainer>
        </Section>
      )}
    </Panel>
  );
}

/** One-page, read-only report of an archived epic (FR-009 to FR-016 of 004). */
export function EpicReport({ projectId, epicId }: { projectId: string; epicId: string }) {
  const report = useQuery({
    queryKey: queryKeys.epicReport(projectId, epicId),
    queryFn: () => api.getEpicReport(projectId, epicId),
  });
  if (report.isLoading) return <Muted>Carregando relatório…</Muted>;
  if (report.error || !report.data) return <ErrorText>{errorMessage(report.error)}</ErrorText>;
  return <ReportView report={report.data} />;
}
