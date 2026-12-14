import { CheckboxField, Fieldset, Input, Label, Muted, Row, Select } from '../../components/ui';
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

/**
 * Controles de data e seleção encolhem dentro da barra sem estourar a linha:
 * o `min-width: 0` que a `Bar` aplicava aos campos agora vive em cada controle.
 */
const shrink = { minWidth: 0 } as const;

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
    <Row role="search" aria-label="Filtros de consumo" $gap={3} $align="flex-end">
      <Label>
        <Muted>Período</Muted>
        <Select
          style={shrink}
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
            <Muted>De</Muted>
            <Input
              style={shrink}
              type="date"
              value={filters.from}
              max={filters.to}
              onChange={(e) => e.target.value && onChange({ from: e.target.value })}
            />
          </Label>
          <Label>
            <Muted>Até</Muted>
            <Input
              style={shrink}
              type="date"
              value={filters.to}
              min={filters.from}
              onChange={(e) => e.target.value && onChange({ to: e.target.value })}
            />
          </Label>
        </>
      )}
      <Label>
        <Muted>Agente</Muted>
        <Select style={shrink} value={filters.agent ?? ''} onChange={(e) => onChange({ agent: e.target.value || null })}>
          <option value="">Todos os agentes</option>
          {agents.map((a) => (
            <option key={a.key} value={a.key}>
              {agentLabel(a)}
            </option>
          ))}
        </Select>
      </Label>
      <Label>
        <Muted>Épico</Muted>
        <Select style={shrink} value={filters.epic ?? ''} onChange={(e) => onChange({ epic: e.target.value || null })}>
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
        <Muted>Origem</Muted>
        <Select
          style={shrink}
          value={filters.source ?? ''}
          onChange={(e) => onChange({ source: (e.target.value || null) as UsageSource | null })}
        >
          <option value="">Todas</option>
          {(Object.keys(SOURCE_LABELS) as UsageSource[]).map((s) => (
            <option key={s} value={s}>
              {SOURCE_LABELS[s]}
            </option>
          ))}
        </Select>
      </Label>
      <Fieldset>
        <legend>
          <Muted>Status</Muted>
        </legend>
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
    </Row>
  );
}
