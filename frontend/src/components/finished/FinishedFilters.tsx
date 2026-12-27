import { useId } from 'react';
import { isInvertedRange, type FinishedFilterValues } from '../../hooks/useFinishedFilters';
import type { ArchivedCardFilters } from '../../types/api';
import { Input, Label, Muted, Row, SearchInput, Select, Text } from '../ui';

export const INVERTED_RANGE_MESSAGE = 'A data inicial é posterior à final';

interface FinishedFiltersProps {
  filters: FinishedFilterValues;
  /** Opções vindas de GET /projects/{id}/cards/archived/filters; ausentes degradam para os padrões. */
  options?: ArchivedCardFilters;
  onChange: (patch: Partial<FinishedFilterValues>) => void;
}

/**
 * Filtros da seção Finalizados (UC041, D4, D8): busca por título ou chave, período de conclusão
 * por dias locais, épico e solicitante. Cada campo tem rótulo; os campos de data limitam um ao
 * outro e, quando o período está invertido, a mensagem fica ligada a eles por `aria-describedby`.
 */
export function FinishedFilters({ filters, options, onChange }: FinishedFiltersProps) {
  const errorId = useId();
  const invalidRange = isInvertedRange(filters);
  const epics = options?.epics ?? [];
  const requesters = options?.requesters ?? [];
  const epicMissing =
    !!filters.epic && filters.epic !== 'none' && !epics.some((epic) => epic.id === filters.epic);
  const userMissing =
    !!filters.user && filters.user !== 'none' && !requesters.some((requester) => requester.id === filters.user);
  const describedBy = invalidRange ? errorId : undefined;

  return (
    <Row role="search" aria-label="Filtros de finalizados" $gap={3} $align="flex-end">
      <Label>
        <Muted>Buscar</Muted>
        <SearchInput
          value={filters.q}
          onValueChange={(q) => onChange({ q })}
          placeholder="Título ou chave"
        />
      </Label>
      <Label>
        <Muted>De</Muted>
        <Input
          type="date"
          value={filters.from}
          max={filters.to || undefined}
          aria-invalid={invalidRange || undefined}
          aria-describedby={describedBy}
          onChange={(event) => onChange({ from: event.target.value })}
        />
      </Label>
      <Label>
        <Muted>Até</Muted>
        <Input
          type="date"
          value={filters.to}
          min={filters.from || undefined}
          aria-invalid={invalidRange || undefined}
          aria-describedby={describedBy}
          onChange={(event) => onChange({ to: event.target.value })}
        />
      </Label>
      <Label>
        <Muted>Épico</Muted>
        <Select value={filters.epic ?? ''} onChange={(event) => onChange({ epic: event.target.value || null })}>
          <option value="">Todos</option>
          {epics.map((epic) => (
            <option key={epic.id} value={epic.id}>
              {epic.archived ? `${epic.title} (arquivado)` : epic.title}
            </option>
          ))}
          <option value="none">Sem épico (avulsos)</option>
          {epicMissing && <option value={filters.epic ?? ''}>Épico não encontrado</option>}
        </Select>
      </Label>
      <Label>
        <Muted>Usuário</Muted>
        <Select value={filters.user ?? ''} onChange={(event) => onChange({ user: event.target.value || null })}>
          <option value="">Todos</option>
          {requesters.map((requester) => (
            <option key={requester.id} value={requester.id}>
              {requester.name ?? 'Usuário sem nome'}
            </option>
          ))}
          {(options?.has_unrequested || filters.user === 'none') && <option value="none">Sem usuário</option>}
          {userMissing && <option value={filters.user ?? ''}>Usuário não encontrado</option>}
        </Select>
      </Label>
      {invalidRange && (
        <Text as="span" id={errorId} $size="sm" $tone="danger" role="alert">
          {INVERTED_RANGE_MESSAGE}
        </Text>
      )}
    </Row>
  );
}
