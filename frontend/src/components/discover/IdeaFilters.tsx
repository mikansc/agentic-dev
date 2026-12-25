import { IDEA_STATUS_ORDER } from '../../hooks/useIdeaFilters';
import type { IdeaStatus } from '../../types/api';
import { CheckboxField, Fieldset, Label, Muted, Row, SearchInput } from '../ui';
import { IDEA_STATUS_LABELS } from './ideaState';

interface IdeaFiltersProps {
  /** `q` is the immediate text of the field; `status` the checked situations. */
  filters: { q: string; status: readonly IdeaStatus[] };
  onSearchChange: (q: string) => void;
  onStatusChange: (status: IdeaStatus[]) => void;
}

/** Filters of the ideas list: search by title and one checkbox per situation, all reachable by keyboard. */
export function IdeaFilters({ filters, onSearchChange, onStatusChange }: IdeaFiltersProps) {
  function toggle(status: IdeaStatus, checked: boolean) {
    onStatusChange(checked ? [...filters.status, status] : filters.status.filter((item) => item !== status));
  }

  return (
    <Row role="search" aria-label="Filtros de ideias" $gap={4} $align="flex-end">
      <Label>
        <Muted>Buscar</Muted>
        <SearchInput value={filters.q} onValueChange={onSearchChange} placeholder="Título da ideia" />
      </Label>
      <Fieldset>
        <legend>Situação</legend>
        <Row $gap={3}>
          {IDEA_STATUS_ORDER.map((status) => (
            <CheckboxField
              key={status}
              label={IDEA_STATUS_LABELS[status]}
              checked={filters.status.includes(status)}
              onChange={(event) => toggle(status, event.target.checked)}
            />
          ))}
        </Row>
      </Fieldset>
    </Row>
  );
}
