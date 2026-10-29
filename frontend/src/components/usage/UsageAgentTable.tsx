import { ChevronDown, ChevronRight } from 'lucide-react';
import { Fragment, useState } from 'react';
import styled from 'styled-components';
import { Button, Muted, Panel } from '../../styles/ui';
import type { UsageAgentRow } from '../../types/api';
import { formatDuration, formatTokens, formatUsd } from '../../utils/formatUsage';
import { EstimateHint } from './UsageCards';
import { agentLabel } from './labels';

export const UsageTable = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  th, td {
    text-align: right;
    padding: 8px 10px;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
    vertical-align: middle;
    white-space: nowrap;
  }
  th:first-child, td:first-child { text-align: left; white-space: normal; }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
`;

const Scroll = styled.div`
  overflow-x: auto;
`;

const Versions = styled.td`
  background: ${({ theme }) => theme.colors.bg};
  table { width: auto; margin-left: 28px; }
`;

export function UsageAgentTable({ agents }: { agents: UsageAgentRow[] }) {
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
      <Scroll>
        <UsageTable>
          <thead>
            <tr>
              <th>Agente · Projeto</th>
              <th>
                Custo <EstimateHint />
              </th>
              <th>Tokens</th>
              <th>Runs</th>
              <th>Custo médio</th>
              <th>Duração média</th>
              <th>Turnos médios</th>
              <th>Sem dados</th>
            </tr>
          </thead>
          <tbody>
            {agents.map((agent) => {
              const label = agentLabel(agent);
              const expanded = open.has(agent.key);
              return (
                <Fragment key={agent.key}>
                  <tr>
                    <td>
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
                      {label}
                    </td>
                    <td>{formatUsd(agent.cost_usd)}</td>
                    <td title={`input ${agent.tokens.input} · output ${agent.tokens.output} · cache read ${agent.tokens.cache_read} · cache write ${agent.tokens.cache_write}`}>
                      {formatTokens(agent.tokens.total)}
                    </td>
                    <td>{agent.runs}</td>
                    <td>{formatUsd(agent.avg_cost_per_run)}</td>
                    <td>{formatDuration(agent.avg_duration_ms)}</td>
                    <td>{agent.avg_num_turns ?? '—'}</td>
                    <td>{agent.no_data_runs}</td>
                  </tr>
                  {expanded && (
                    <tr>
                      <Versions colSpan={8}>
                        <UsageTable aria-label={`Versões de ${agent.name}`}>
                          <thead>
                            <tr>
                              <th>Versão</th>
                              <th>Runs</th>
                              <th>Custo médio</th>
                            </tr>
                          </thead>
                          <tbody>
                            {agent.versions.map((v) => (
                              <tr key={v.version ?? 'none'}>
                                <td>{v.version === null ? <Muted>sem versão</Muted> : `v${v.version}`}</td>
                                <td>{v.runs}</td>
                                <td>{formatUsd(v.avg_cost_per_run)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </UsageTable>
                      </Versions>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </UsageTable>
      </Scroll>
    </Panel>
  );
}
