import type { EpicSummary } from '../../types/api';

/**
 * Epics offered by the board filter (D2): only the ones still active and with at least one card, newest
 * first. Archived epics and epics without cards would only add empty options to the menu.
 */
export function activeEpics(epics: EpicSummary[]): EpicSummary[] {
  return epics
    .filter((epic) => epic.archived_at === null && epic.cards_total > 0)
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}
