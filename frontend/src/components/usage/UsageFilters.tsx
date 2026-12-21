import styled from 'styled-components';
import { CheckboxField, Fieldset, Input, Label, Muted, Row, Select } from '../../components/ui';
import type { UsageEpicOption } from '../../hooks/useUsageEpics';
import type { UsageFilters as Filters, UsagePeriod } from '../../hooks/useUsageFilters';
import type { UsageAgentOption, UsageRunStatus, UsageSource } from '../../types/api';
import { agentLabel } from './labels';

export interface UsageRepositoryOption {
  id: string;
  label: string;
  unlinked?: boolean;
  unlinked_at?: string | null;
}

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
const ShrinkSelect = styled(Select)`
  min-width: 0;
`;

const ShrinkInput = styled(Input)`
  min-width: 0;
`;

interface Props {
  filters: Filters;
  agents: UsageAgentOption[];
  epics: UsageEpicOption[];
  repositories?: UsageRepositoryOption[];
  onChange: (patch: Partial<Filters>) => void;
}

export function UsageFilters({ filters, agents, epics, repositories = [], onChange }: Props) {
  const toggleStatus = (status: UsageRunStatus) =>
    onChange({
      status: filters.status.includes(status) ? filters.status.filter((s) => s !== status) : [...filters.status, status],
    });

  return (
    <Row role="search" aria-label="Filtros de consumo" $gap={3} $align="flex-end">
      <Label>
        <Muted>Período</Muted>
        <ShrinkSelect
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
        </ShrinkSelect>
      </Label>
      {filters.period === 'custom' && (
        <>
          <Label>
            <Muted>De</Muted>
            <ShrinkInput
              type="date"
              value={filters.from}
              max={filters.to}
              onChange={(e) => e.target.value && onChange({ from: e.target.value })}
            />
          </Label>
          <Label>
            <Muted>Até</Muted>
            <ShrinkInput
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
        <ShrinkSelect value={filters.agent ?? ''} onChange={(e) => onChange({ agent: e.target.value || null })}>
          <option value="">Todos os agentes</option>
          {agents.map((a) => (
            <option key={a.key} value={a.key}>
              {agentLabel(a)}
            </option>
          ))}
        </ShrinkSelect>
      </Label>
      <Label>
        <Muted>Épico</Muted>
        <ShrinkSelect value={filters.epic ?? ''} onChange={(e) => onChange({ epic: e.target.value || null })}>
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
        </ShrinkSelect>
      </Label>
      {(repositories.length > 0 || filters.repository) && (
        <Label>
          <Muted>Repositório</Muted>
          <ShrinkSelect
            value={filters.repository ?? ''}
            onChange={(e) => onChange({ repository: e.target.value || null })}
          >
            <option value="">Todos os repositórios</option>
            <option value="none">Nível do projeto (planejamento)</option>
            {repositories.map((r) => (
              <option key={r.id} value={r.id}>
                {r.unlinked || r.unlinked_at ? `${r.label} (desvinculado)` : r.label}
              </option>
            ))}
            {filters.repository &&
              filters.repository !== 'none' &&
              !repositories.some((r) => r.id === filters.repository) && (
                <option value={filters.repository}>Repositório não encontrado</option>
              )}
          </ShrinkSelect>
        </Label>
      )}
      <Label>
        <Muted>Origem</Muted>
        <ShrinkSelect
          value={filters.source ?? ''}
          onChange={(e) => onChange({ source: (e.target.value || null) as UsageSource | null })}
        >
          <option value="">Todas</option>
          {(Object.keys(SOURCE_LABELS) as UsageSource[]).map((s) => (
            <option key={s} value={s}>
              {SOURCE_LABELS[s]}
            </option>
          ))}
        </ShrinkSelect>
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
