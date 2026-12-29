import type { EpicSummary } from '../../types/api';
import { normalize } from '../../utils/text';

/**
 * Epics offered by the board filter (D2): only the ones still active and with at least one card, newest
 * first. Archived epics and epics without cards would only add empty options to the menu.
 */
export function activeEpics(epics: EpicSummary[]): EpicSummary[] {
  return epics
    .filter((epic) => epic.archived_at === null && epic.cards_total > 0)
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

/**
 * Epics whose title contains the search term (D2), ignoring case and accents through `normalize`. The
 * term is matched anywhere in the title; a blank term keeps the whole list, so the menu is unchanged.
 */
export function searchEpics(epics: EpicSummary[], query: string): EpicSummary[] {
  const term = normalize(query.trim());
  if (!term) return epics;
  return epics.filter((epic) => normalize(epic.title).includes(term));
}

/**
 * Splits the epics offered by the filter into the ones still in progress and the completed ones
 * (`status === 'completed'`), keeping the incoming order inside each group.
 */
export function groupEpicsByCompletion(epics: EpicSummary[]): { inProgress: EpicSummary[]; completed: EpicSummary[] } {
  return {
    inProgress: epics.filter((epic) => epic.status !== 'completed'),
    completed: epics.filter((epic) => epic.status === 'completed'),
  };
}
