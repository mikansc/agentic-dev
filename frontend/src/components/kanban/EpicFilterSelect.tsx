import type { EpicSummary } from '../../types/api';
import { SelectMenu } from '../ui';
import { groupEpicsByCompletion } from './epicFilter';

/** Fixed width (D6) so switching epics never shifts the header; the title is cut by CSS, never truncated. */
const EPIC_FILTER_WIDTH = 240;

/** Sentinela da opção fixada: o SelectMenu trabalha com string e a página com `epicId` opcional. */
const ALL_EPICS = '';

/** Título do grupo que separa visualmente os épicos concluídos. */
const COMPLETED_GROUP = 'Concluídos';

/**
 * Epic filter of the board (D5): the shared `SelectMenu` with the "Todos os épicos" option pinned (D5),
 * so it stays reachable while searching. The menu lists the epics the caller already filtered as active
 * (D2). A filtered epic that left the list keeps its title through the `title`/placeholder fallback,
 * resolved by the page. The search filters the already-loaded list in memory by title (D2), never
 * refetching the epics.
 */
export function EpicFilterSelect({
  epics,
  epicId,
  title,
  onSelect,
}: {
  epics: EpicSummary[];
  epicId?: string;
  title: string;
  onSelect: (epicId: string | undefined) => void;
}) {
  const { inProgress, completed } = groupEpicsByCompletion(epics);
  const label = epicId ? title : 'Todos os épicos';
  return (
    <SelectMenu
      ariaLabel={`Épico: ${label}`}
      value={epicId ?? ALL_EPICS}
      options={[
        { value: ALL_EPICS, label: 'Todos os épicos', pinned: true },
        ...inProgress.map((epic) => ({ value: epic.id, label: epic.title })),
        ...completed.map((epic) => ({ value: epic.id, label: epic.title, group: COMPLETED_GROUP })),
      ]}
      onChange={(next) => onSelect(next === ALL_EPICS ? undefined : next)}
      placeholder={title}
      searchable
      searchPlaceholder="Buscar épico"
      emptyMessage="Nenhum épico encontrado"
      width={EPIC_FILTER_WIDTH}
    />
  );
}
