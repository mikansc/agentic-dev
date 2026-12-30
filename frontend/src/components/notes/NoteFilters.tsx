import { LayoutGrid } from 'lucide-react';
import type { NotesView } from '../../services/preferences';
import type { NoteListParams, NoteStatus, Project } from '../../types/api';
import { Label, Row, SegmentedControl, Select } from '../ui';

export type NoteProjectFilter = 'all' | 'unassigned' | string;

const STATUS_OPTIONS = [
  { value: 'active', label: 'Ativas' },
  { value: 'archived', label: 'Arquivadas' },
] as const;

const VIEW_OPTIONS = [
  { value: 'list', label: 'Lista' },
  {
    value: 'grid',
    label: (
      <>
        <LayoutGrid size={14} /> Grade
      </>
    ),
  },
] as const;

/** Maps UI filter state to mutually exclusive query params for GET /api/v1/notes (D12). */
export function toNoteListParams(status: NoteStatus, projectFilter: NoteProjectFilter): Omit<NoteListParams, 'offset'> {
  if (projectFilter === 'all') {
    return { status };
  }
  if (projectFilter === 'unassigned') {
    return { status, unassigned_only: true };
  }
  return { status, project_id: projectFilter };
}

interface NoteFiltersProps {
  status: NoteStatus;
  onStatusChange: (status: NoteStatus) => void;
  projectFilter: NoteProjectFilter;
  onProjectFilterChange: (projectFilter: NoteProjectFilter) => void;
  projects: Project[];
  view: NotesView;
  onViewChange: (view: NotesView) => void;
}

export function NoteFilters({
  status,
  onStatusChange,
  projectFilter,
  onProjectFilterChange,
  projects,
  view,
  onViewChange,
}: NoteFiltersProps) {
  return (
    <Row $justify="space-between" $gap={3}>
      <SegmentedControl
        aria-label="Filtrar notas por status"
        options={STATUS_OPTIONS}
        value={status}
        onChange={(value) => onStatusChange(value as NoteStatus)}
      />

      <Row $gap={3}>
        <Row $gap={2}>
          <Label htmlFor="notes-project-filter">Projeto</Label>
          <Select
            id="notes-project-filter"
            aria-label="Filtrar notas por projeto"
            value={projectFilter}
            onChange={(event) => onProjectFilterChange(event.target.value)}
          >
            <option value="all">Todos</option>
            <option value="unassigned">Sem projeto</option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </Select>
        </Row>

        <SegmentedControl
          aria-label="Visualizar notas"
          options={VIEW_OPTIONS}
          value={view}
          onChange={(value) => onViewChange(value as NotesView)}
        />
      </Row>
    </Row>
  );
}
