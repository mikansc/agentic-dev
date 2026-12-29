import { ChevronDown, ChevronRight } from 'lucide-react';
import { Fragment, useState } from 'react';
import styled from 'styled-components';
import { Badge, Button, Muted, Panel, Table, TableContainer, Td, Th } from '../../components/ui';
import type { UsageAgentRow } from '../../types/api';
import { formatDuration, formatOriginTokens, formatTokens, formatUsd, tokenBreakdown } from '../../utils/formatUsage';
import { AgentEditLink } from '../agents/AgentEditLink';
import { EstimateHint } from './UsageCards';
import {
  agentLabel,
  agentScopeSuffix,
  MAIN_ORIGIN_COLUMN,
  PARTIAL_ORIGIN_BADGE,
  PARTIAL_ORIGIN_HINT,
  SUBAGENT_ORIGIN_COLUMN,
  UNIDENTIFIED_ORIGIN_COLUMN,
} from './labels';

const VersionsCell = styled(Td)`
  background: ${({ theme }) => theme.colors.bg};
`;

const VersionsTable = styled(Table)`
  width: auto;
  margin-left: ${({ theme }) => theme.space(7)};
`;

export function UsageAgentTable({ agents, projectId }: { agents: UsageAgentRow[]; projectId: string }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (key: string) =>
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  return (
    <Panel aria-label="Consumo por agente">
      <TableContainer>
        <Table>
          <thead>
            <tr>
              <Th>Agente · Projeto</Th>
              <Th>
                Custo <EstimateHint />
              </Th>
              <Th>Tokens</Th>
              <Th>{MAIN_ORIGIN_COLUMN}</Th>
              <Th>{SUBAGENT_ORIGIN_COLUMN}</Th>
              <Th>{UNIDENTIFIED_ORIGIN_COLUMN}</Th>
              <Th>Runs</Th>
              <Th>Custo médio</Th>
              <Th>Duração média</Th>
              <Th>Turnos médios</Th>
              <Th>Sem dados</Th>
            </tr>
          </thead>
          <tbody>
            {agents.map((agent) => {
              const label = agentLabel(agent);
              const expanded = open.has(agent.key);
              return (
                <Fragment key={agent.key}>
                  <tr>
                    <Td>
                      <Button
                        type="button"
                        $variant="ghost"
                        aria-expanded={expanded}
                        aria-label={`Versões de ${label}`}
                        disabled={agent.versions.length === 0}
                        onClick={() => toggle(agent.key)}
                      >
                        {expanded ? <ChevronDown size={14} aria-hidden /> : <ChevronRight size={14} aria-hidden />}
                      </Button>
                      <AgentEditLink
                        variant="inline"
                        projectId={projectId}
                        agentId={agent.deleted ? null : agent.agent_id}
                        name={agent.name}
                      />
                      {agentScopeSuffix(agent)}
                    </Td>
                    <Td $align="right" $numeric>{formatUsd(agent.cost_usd)}</Td>
                    <Td
                      $align="right"
                      $numeric
                      title={`input ${agent.tokens.input} · output ${agent.tokens.output} · cache read ${agent.tokens.cache_read} · cache write ${agent.tokens.cache_write}`}
                    >
                      {formatTokens(agent.tokens.total)}
                    </Td>
                    <Td
                      $align="right"
                      $numeric
                      title={agent.origin_split?.main ? tokenBreakdown(agent.origin_split.main) : undefined}
                    >
                      {formatOriginTokens(agent.origin_split?.main)}
                      {agent.origin_split && agent.origin_split.partial_calls > 0 && (
                        <>
                          {' '}
                          <Badge $tone="warning" title={PARTIAL_ORIGIN_HINT}>{PARTIAL_ORIGIN_BADGE}</Badge>
                        </>
                      )}
                    </Td>
                    <Td
                      $align="right"
                      $numeric
                      title={agent.origin_split?.subagent ? tokenBreakdown(agent.origin_split.subagent) : undefined}
                    >
                      {formatOriginTokens(agent.origin_split?.subagent)}
                    </Td>
                    <Td
                      $align="right"
                      $numeric
                      title={agent.origin_split ? tokenBreakdown(agent.origin_split.unidentified) : undefined}
                    >
                      {formatOriginTokens(agent.origin_split?.unidentified)}
                    </Td>
                    <Td $align="right" $numeric>{agent.runs}</Td>
                    <Td $align="right" $numeric>{formatUsd(agent.avg_cost_per_run)}</Td>
                    <Td $align="right" $numeric>{formatDuration(agent.avg_duration_ms)}</Td>
                    <Td $align="right" $numeric>{agent.avg_num_turns ?? '—'}</Td>
                    <Td $align="right" $numeric>{agent.no_data_runs}</Td>
                  </tr>
                  {expanded && (
                    <tr>
                      <VersionsCell colSpan={11}>
                        <VersionsTable aria-label={`Versões de ${agent.name}`}>
                          <thead>
                            <tr>
                              <Th>Versão</Th>
                              <Th>Runs</Th>
                              <Th>Custo médio</Th>
                            </tr>
                          </thead>
                          <tbody>
                            {agent.versions.map((v) => (
                              <tr key={v.version ?? 'none'}>
                                <Td>{v.version === null ? <Muted>sem versão</Muted> : `v${v.version}`}</Td>
                                <Td $align="right" $numeric>{v.runs}</Td>
                                <Td $align="right" $numeric>{formatUsd(v.avg_cost_per_run)}</Td>
                              </tr>
                            ))}
                          </tbody>
                        </VersionsTable>
                      </VersionsCell>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </Table>
      </TableContainer>
    </Panel>
  );
}
