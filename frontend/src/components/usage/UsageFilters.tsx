import styled from 'styled-components';
import { CheckboxField, Fieldset, Input, Label, Row, Select } from '../../components/ui';
import type { UsageEpicOption } from '../../hooks/useUsageEpics';
import type { UsageFilters as Filters, UsagePeriod } from '../../hooks/useUsageFilters';
import type { UsageAgentOption, UsageRunStatus, UsageSource } from '../../types/api';
import { agentLabel } from './labels';

const PERIOD_LABELS: Record<UsagePeriod, string> = {
  '7d': 'Últimos 7 dias',
  '30d': 'Últimos 30 dias',
  month: 'Mês atual',
  custom: 'Intervalo personalizado',
};

const SOURCE_LABELS: Record<UsageSource, string> = { card: 'Cards', epic: 'Épicos', discover: 'Discover', backend: 'Plataforma' };
const STATUS_LABELS: Record<UsageRunStatus, string> = { success: 'Sucesso', failed: 'Falha', cancelled: 'Cancelada' };

const Bar = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: ${({ theme }) => theme.space(3)};
  select, input { min-width: 0; }
`;

interface Props {
  filters: Filters;
  agents: UsageAgentOption[];
  epics: UsageEpicOption[];
  onChange: (patch: Partial<Filters>) => void;
}

export function UsageFilters({ filters, agents, epics, onChange }: Props) {
  const toggleStatus = (status: UsageRunStatus) =>
    onChange({
      status: filters.status.includes(status) ? filters.status.filter((s) => s !== status) : [...filters.status, status],
    });

  return (
    <Bar role="search" aria-label="Filtros de consumo">
      <Label>
        Período
        <Select
          value={filters.period}
          onChange={(e) => {
            const period = e.target.value as UsagePeriod;
            // A custom range starts from the days already shown.
            onChange(period === 'custom' ? { period, from: filters.from, to: filters.to } : { period });
          }}
        >
          {(Object.keys(PERIOD_LABELS) as UsagePeriod[]).map((p) => (
            <option key={p} value={p}>
              {PERIOD_LABELS[p]}
            </option>
          ))}
        </Select>
      </Label>
      {filters.period === 'custom' && (
        <>
          <Label>
            De
            <Input
              type="date"
              value={filters.from}
              max={filters.to}
              onChange={(e) => e.target.value && onChange({ from: e.target.value })}
            />
          </Label>
          <Label>
            Até
            <Input
              type="date"
              value={filters.to}
              min={filters.from}
              onChange={(e) => e.target.value && onChange({ to: e.target.value })}
            />
          </Label>
        </>
      )}
      <Label>
        Agente
        <Select value={filters.agent ?? ''} onChange={(e) => onChange({ agent: e.target.value || null })}>
          <option value="">Todos os agentes</option>
          {agents.map((a) => (
            <option key={a.key} value={a.key}>
              {agentLabel(a)}
            </option>
          ))}
        </Select>
      </Label>
      <Label>
        Épico
        <Select value={filters.epic ?? ''} onChange={(e) => onChange({ epic: e.target.value || null })}>
          <option value="">Todos os épicos</option>
          <option value="none">Sem épico</option>
          {epics.map((e) => (
            <option key={e.id} value={e.id}>
              {e.archived ? `${e.title} (arquivado)` : e.title}
            </option>
          ))}
          {filters.epic && filters.epic !== 'none' && !epics.some((e) => e.id === filters.epic) && (
            <option value={filters.epic}>Épico não encontrado</option>
          )}
        </Select>
      </Label>
      <Label>
        Origem
        <Select value={filters.source ?? ''} onChange={(e) => onChange({ source: (e.target.value || null) as UsageSource | null })}>
          <option value="">Todas</option>
          {(Object.keys(SOURCE_LABELS) as UsageSource[]).map((s) => (
            <option key={s} value={s}>
              {SOURCE_LABELS[s]}
            </option>
          ))}
        </Select>
      </Label>
      <Fieldset>
        <legend>Status</legend>
        <Row $gap={3}>
          {(Object.keys(STATUS_LABELS) as UsageRunStatus[]).map((s) => (
            <CheckboxField
              key={s}
              label={STATUS_LABELS[s]}
              checked={filters.status.includes(s)}
              onChange={() => toggleStatus(s)}
            />
          ))}
        </Row>
      </Fieldset>
    </Bar>
  );
}
