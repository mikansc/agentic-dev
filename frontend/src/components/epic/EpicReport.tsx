import { useQuery } from '@tanstack/react-query';
import { Printer } from 'lucide-react';
import { useState } from 'react';
import { createGlobalStyle } from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import {
  Badge,
  Button,
  CodeBlock,
  CopyButton,
  DescriptionList,
  ErrorText,
  InlineCode,
  InsetCard,
  Markdown,
  Muted,
  PageHeader,
  Panel,
  Row,
  SectionHeader,
  SmartLink,
  Stack,
  Table,
  TableContainer,
  Td,
  Text,
  Th,
} from '../ui';
import { columnLabel, type EpicReport as Report, type RunResult } from '../../types/api';
import { HarnessBadge } from '../agents/AgentCatalog';
import { StatusBadge } from '../kanban/StatusBadge';
import { RUN_STATUS_LABELS, warningText } from '../runs/AgentRunList';
import { EpicActions } from './EpicActions';
import { EPIC_STATUS_LABELS } from './EpicStatusBadge';
import { authorLabel } from '../../services/authorship';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { PROJECT_LEVEL_LABEL } from '../usage/UsageRepositoryTable';

const PREPARE_STATUS_LABELS: Record<string, string> = {
  pending: 'Pendente',
  running: 'Preparando',
  done: 'Preparado',
  failed: 'Falhou',
};

const PR_STATE_LABELS: Record<string, string> = {
  open: 'Aberto',
  merged: 'Integrado',
  closed: 'Fechado',
};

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
      <CodeBlock aria-label={label} $wrap $maxHeight={long && !expanded ? '20em' : 'none'}>
        {text}
      </CodeBlock>
      {long && !expanded && (
        <Row>
          <Button $variant="ghost" data-no-print onClick={() => setExpanded(true)}>
            Mostrar tudo
          </Button>
        </Row>
      )}
    </>
  );
}

function RunResults({ runs }: { runs: RunResult[] }) {
  if (runs.length === 0) return <Muted>Nenhuma execução.</Muted>;
  return (
    <>
      {runs.map((run) => (
        <InsetCard
          key={`${run.target}-${run.agent_id ?? run.agent_name}`}
          as="article"
          aria-label={`Última execução de ${run.agent_name}`}
          $gap={1}
          $padding={3}
        >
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
              {warningText(w.code)} {w.detail && `(${w.detail})`}
            </Muted>
          ))}
          {run.skills_called.length > 0 && <Muted>Skills chamadas: {run.skills_called.join(', ')}</Muted>}
        </InsetCard>
      ))}
    </>
  );
}

export function ReportView({ report }: { report: Report }) {
  const { epic } = report;
  const removedKeys = new Set(report.decisions.filter((d) => d.removed).map((d) => d.key));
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

      <Stack as="section" $gap={2} aria-label="PRD">
        <SectionHeader
          title="PRD"
          level={3}
          actions={
            report.prd ? (
              <Row data-no-print>
                <CopyButton value={report.prd} label="Copiar markdown" ariaLabel="Copiar markdown do PRD" />
              </Row>
            ) : undefined
          }
        />
        {report.prd ? <Markdown>{report.prd}</Markdown> : <Muted>Sem PRD.</Muted>}
      </Stack>

      <Stack as="section" $gap={2} aria-label="Épico técnico">
        <SectionHeader title="Épico técnico" level={3} />
        {report.technical_summary && <Markdown>{report.technical_summary}</Markdown>}
        {report.decisions.map((decision) => (
          <Muted key={decision.key}>
            <strong>{decision.key}</strong> {decision.title} ·{' '}
            {decision.cross_cutting ? 'Transversal' : decision.requirement_refs.join(', ')}
            {decision.removed && (
              <>
                {' '}
                <Badge $tone="warning">removida</Badge>
              </>
            )}
          </Muted>
        ))}
        {!report.technical_summary && report.decisions.length === 0 && <Muted>Sem épico técnico.</Muted>}
      </Stack>

      {((report.repositories && report.repositories.length > 0) || Boolean(report.project_level_usage)) && (
        <Stack as="section" $gap={2} aria-label="Repositórios">
          <SectionHeader title="Repositórios" level={3} />
          <TableContainer data-table-scroll>
            <Table aria-label="Repositórios do épico">
              <thead>
                <tr>
                  <Th>Repositório</Th>
                  <Th>Preparação</Th>
                  <Th>PR de feature</Th>
                  <Th>Cards</Th>
                  <Th>Tokens</Th>
                  <Th>Custo</Th>
                </tr>
              </thead>
              <tbody>
                {(report.repositories ?? []).map((repo) => (
                  <tr key={repo.repository_id}>
                    <Td>
                      <Row $gap={2} $align="center">
                        <span>{repo.label}</span>
                        {repo.unlinked && <Badge>Desvinculado</Badge>}
                      </Row>
                    </Td>
                    <Td>{repo.prepare_status ? (PREPARE_STATUS_LABELS[repo.prepare_status] ?? repo.prepare_status) : '—'}</Td>
                    <Td>
                      {repo.feature_pr_url ? (
                        <Row $gap={2} $align="center">
                          <SmartLink href={repo.feature_pr_url} external>
                            PR
                          </SmartLink>
                          {repo.feature_pr_state && (
                            <Muted>{PR_STATE_LABELS[repo.feature_pr_state] ?? repo.feature_pr_state}</Muted>
                          )}
                        </Row>
                      ) : (
                        '—'
                      )}
                    </Td>
                    <Td $numeric>
                      {repo.cards_done}/{repo.cards_total}
                    </Td>
                    <Td $numeric>{formatTokens(repo.usage.tokens.total)}</Td>
                    <Td $numeric>{formatUsd(repo.usage.cost_usd)}</Td>
                  </tr>
                ))}
                {report.project_level_usage && (
                  <tr>
                    <Td>
                      <Muted>{PROJECT_LEVEL_LABEL}</Muted>
                    </Td>
                    <Td>—</Td>
                    <Td>—</Td>
                    <Td $numeric>—</Td>
                    <Td $numeric>{formatTokens(report.project_level_usage.tokens.total)}</Td>
                    <Td $numeric>{formatUsd(report.project_level_usage.cost_usd)}</Td>
                  </tr>
                )}
              </tbody>
            </Table>
          </TableContainer>
        </Stack>
      )}

      <Stack as="section" $gap={2} aria-label="Resumo de execuções">
        <SectionHeader title="Resumo de execuções" level={3} />
        {report.run_summary.length === 0 ? (
          <Muted>Nenhuma execução.</Muted>
        ) : (
          <TableContainer data-table-scroll>
            <Table aria-label="Resumo de execuções">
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
      </Stack>

      <Stack as="section" $gap={2} aria-label="Tarefas">
        <SectionHeader title="Tarefas" level={3} />
        {report.cards.length === 0 && <Muted>Nenhuma tarefa.</Muted>}
        {report.cards.map((card) => (
          <InsetCard key={card.id} as="article" aria-label={`Tarefa ${card.title}`} $gap={1} $padding={3}>
            <Row>
              <Text as="h4" $weight={600}>
                {card.title}
              </Text>
              {card.repository && <Badge>{card.repository.label}</Badge>}
              <Muted>{card.column_name ?? columnLabel(card.column)}</Muted>
              <StatusBadge status={card.status} />
            </Row>
            {(card.requirement_refs?.length || card.decision_keys?.length) ? (
              <Muted>
                Atende:{' '}
                {[
                  ...(card.requirement_refs ?? []),
                  ...(card.decision_keys ?? []).map((key) => (removedKeys.has(key) ? `${key} (removida)` : key)),
                ].join(', ')}
              </Muted>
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
          </InsetCard>
        ))}
      </Stack>

      {report.archive_history.length > 0 && (
        <Stack as="section" $gap={2} aria-label="Histórico de arquivamento">
          <SectionHeader title="Histórico de arquivamento" level={3} />
          <TableContainer data-table-scroll>
            <Table aria-label="Histórico de arquivamento">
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
        </Stack>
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
  if (report.error || !report.data) return <ErrorText role="alert">{errorMessage(report.error)}</ErrorText>;
  return <ReportView report={report.data} />;
}
